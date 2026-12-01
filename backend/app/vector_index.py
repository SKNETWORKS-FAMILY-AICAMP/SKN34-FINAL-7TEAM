"""Reconcile a Qdrant index from PostgreSQL and serve private feedback search."""

import logging
import os
from contextlib import asynccontextmanager
from threading import Event, Thread
from urllib.error import HTTPError
from uuid import NAMESPACE_URL, uuid5

from fastapi import FastAPI, HTTPException
from fastembed import TextEmbedding
from pydantic import BaseModel, Field

from .review_feedback import read_approved
from .review_postgres import postgres_url
from .vector_client import embedding_text, feedback_revision, request_json

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
COLLECTION = "caife_approved_v1"
DIMENSIONS = 384
BATCH_SIZE = 64
SYNC_INTERVAL = 15
logger = logging.getLogger(__name__)


def point_id(source_id):
    return str(uuid5(NAMESPACE_URL, "caife:approved-feedback:" + source_id))


class FeedbackIndex:
    def __init__(self):
        self.url = os.environ.get("CAIFE_QDRANT_URL", "http://qdrant:6333").rstrip("/")
        self.encoder = None
        self.indexed = None

    def qdrant(self, suffix="", **kwargs):
        return request_json(f"{self.url}/collections/{COLLECTION}{suffix}", **kwargs)["result"]

    def create_collection(self):
        try:
            self.qdrant()
        except HTTPError as error:
            if error.code != 404:
                raise
            self.qdrant(method="PUT", body={"vectors": {"size": DIMENSIONS, "distance": "Cosine"}})

    def existing_points(self):
        cursor = None
        points = {}
        while True:
            body = {"limit": BATCH_SIZE, "with_payload": True, "with_vector": False}
            if cursor is not None:
                body["offset"] = cursor
            page = self.qdrant("/points/scroll", body=body)
            points.update((point["id"], point["payload"]["revision"]) for point in page["points"])
            cursor = page.get("next_page_offset")
            if cursor is None:
                return points

    def reconcile(self, rows):
        self.create_collection()
        existing = self.existing_points()
        source = {point_id(row["id"]): (row, feedback_revision(row)) for row in rows}
        changed = [(key, row, revision) for key, (row, revision) in source.items()
                   if existing.get(key) != revision]
        for start in range(0, len(changed), BATCH_SIZE):
            batch = changed[start:start + BATCH_SIZE]
            vectors = self.encoder.embed([embedding_text(row["text"]) for _, row, _ in batch], batch_size=16)
            points = [
                {"id": key, "vector": vector.tolist(), "payload": {"id": row["id"], "revision": revision}}
                for (key, row, revision), vector in zip(batch, vectors, strict=True)
            ]
            self.qdrant("/points?wait=true", method="PUT", body={"points": points})
        removed = sorted(set(existing) - set(source))
        for start in range(0, len(removed), BATCH_SIZE):
            self.qdrant("/points/delete?wait=true", body={"points": removed[start:start + BATCH_SIZE]})
        self.indexed = len(source)

    def maintain(self, stop):
        while not stop.is_set():
            try:
                if not postgres_url():
                    raise RuntimeError("PostgreSQL is required for the feedback index")
                if self.encoder is None:
                    self.encoder = TextEmbedding(MODEL, cache_dir=os.getenv("CAIFE_EMBEDDING_CACHE", "/models"), threads=2)
                self.reconcile(read_approved())
            except Exception as error:
                # Database errors and remote responses can contain sensitive context.
                logger.warning("Feedback index sync failed (%s)", type(error).__name__)
            stop.wait(SYNC_INTERVAL)

    def search(self, text):
        vector = next(self.encoder.embed([embedding_text(text)])).tolist()
        points = self.qdrant("/points/query", body={
            "query": vector, "limit": 15, "with_payload": True, "score_threshold": 0.52,
        })["points"]
        return [{**hit["payload"], "score": hit["score"]} for hit in points]


@asynccontextmanager
async def lifespan(app):
    app.state.index = index = FeedbackIndex()
    stop = Event()
    worker = Thread(target=index.maintain, args=(stop,), daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


class FeedbackSearch(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@app.get("/health")
def health():
    count = app.state.index.indexed
    if count is None:
        raise HTTPException(503, "Feedback index is initializing")
    return {"indexed": count, "model": MODEL, "dimensions": DIMENSIONS}


class RetrievalEvaluation(BaseModel):
    sizes: str = Field(default="every100", max_length=200)
    seeds: int = Field(default=3, ge=1, le=10)


@app.post("/evaluate")
def evaluate(body: RetrievalEvaluation):
    """승인 사례 수별 검색 품질(Hit@3·MRR)을 GPT 없이 계산한다. 리뷰 페이지의 RAG 곡선이 호출한다."""
    from .rag_eval import evaluate as retrieval_curve
    index = app.state.index
    if index.encoder is None:
        raise HTTPException(503, "Feedback index is initializing")
    try:
        return retrieval_curve(read_approved(), index.encoder, body.sizes, seeds=body.seeds)
    except ValueError as error:
        raise HTTPException(409, str(error)) from None


@app.post("/search")
def search(query: FeedbackSearch):
    index = app.state.index
    if index.indexed is None:
        raise HTTPException(503, "Feedback index is initializing")
    try:
        return {"hits": index.search(query.text)}
    except Exception:
        raise HTTPException(503, "Feedback search is unavailable") from None
