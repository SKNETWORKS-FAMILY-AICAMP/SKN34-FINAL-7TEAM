"""승인 사례가 쌓일수록 RAG 검색 품질이 어떻게 변하는지 GPT 호출 없이 측정한다.

승인 사례를 시드별로 섞어 일부를 평가 질문으로 떼어 두고, 나머지에서 앞의 N건만 넣었을 때
운영 순위 로직(select_examples)이 고른 Top-3 안에 같은 의도의 사례가 있는지 확인한다.
의미 점수는 운영 Qdrant와 같은 모델·조건(코사인 상위 15건, 0.52 이상)을 메모리에서 재현한다.

실행: docker compose run --rm -v ./backend/app:/app/app vector-index python -m app.rag_eval
"""
import argparse
import json
import os
import random
import statistics
from unittest.mock import patch

import numpy as np

from . import review_feedback
from .vector_client import embedding_text

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
TOP_K, CANDIDATES, THRESHOLD = 3, 15, 0.52


def label(row):
    # case=customer는 자유 생성 사례 전체(약 75%)를 묶는 값이라 정답 기준으로 쓰면 적중률이 부풀려진다.
    # 의도 라벨이 있는 사례만 평가 질문·정답 판정에 사용한다.
    return row.get("intent")


def ranked_ids(query, pool, vectors, dense):
    """운영 select_examples를 그대로 호출하고 고른 사례 ID를 순서대로 돌려준다."""
    scores = {}
    if dense and pool:
        sims = np.array([vectors[r["id"]] for r in pool]) @ vectors[query["id"]]
        order = np.argsort(-sims)[:CANDIDATES]
        scores = {pool[i]["id"]: float(sims[i]) for i in order if sims[i] >= THRESHOLD}
    ids = []
    token = review_feedback._trace.set(ids)
    try:
        with patch.object(review_feedback, "read_approved", return_value=pool), \
                patch.object(review_feedback, "feedback_scores", return_value=scores):
            review_feedback.select_examples(query["text"], query.get("before") or {"cart": [], "phase": None}, [])
    finally:
        review_feedback._trace.reset(token)
    return ids


def wilson(p, n, z=1.96):
    """이항 비율 p(표본 n)의 Wilson 점수 구간."""
    if n <= 0:
        return 0.0, 1.0
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * (p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5 / denom
    return max(0.0, center - half), min(1.0, center + half)


def metrics(queries, pool, vectors, dense):
    """질문별 순위 결과로 Hit@1·Hit@2·Hit@3, MRR, Precision@3과 의도별 Hit@3을 계산한다."""
    by_id = {r["id"]: r for r in pool}
    hits, rr, precision = {1: [], 2: [], 3: []}, [], []
    by_intent = {}
    for q in queries:
        own = review_feedback.normalized(q["text"])
        # 같은 문장을 다른 장바구니 상태로 승인한 사례는 정답 유출이므로 제외한다.
        candidates = [r for r in pool if review_feedback.normalized(r["text"]) != own]
        ids = ranked_ids(q, candidates, vectors, dense)
        good = [label(by_id[i]) == label(q) for i in ids[:TOP_K]]
        for k in hits:
            hits[k].append(any(good[:k]))
        rr.append(next((1 / (n + 1) for n, ok in enumerate(good) if ok), 0))
        precision.append(sum(good) / TOP_K)
        by_intent.setdefault(label(q), []).append(any(good))
    return {"hit_at_1": statistics.mean(hits[1]), "hit_at_2": statistics.mean(hits[2]),
            "hit_at_3": statistics.mean(hits[3]), "mrr": statistics.mean(rr),
            "precision_at_3": statistics.mean(precision),
            "intents": {k: (sum(v), len(v)) for k, v in by_intent.items()}}


def evaluate(rows, encoder, sizes="every100", test_ratio=0.2, seeds=5, center=False):
    """sizes는 쉼표로 나눈 건수와 all, 또는 every100(0부터 100건 간격과 전체)이다."""
    labeled = [r for r in rows if label(r)]
    if not labeled:
        raise ValueError("의도가 기록된 승인 사례가 없습니다.")
    embedded = encoder.embed([embedding_text(r["text"]) for r in rows], batch_size=16)
    vectors = {r["id"]: v / np.linalg.norm(v) for r, v in zip(rows, embedded, strict=True)}
    if center:
        # 모든 문장이 비슷한 방향을 공유하면 일부 사례가 어떤 질문에도 가깝게 나온다(허브 현상). 평균을 빼서 완화한다.
        mean = np.mean(list(vectors.values()), axis=0)
        vectors = {k: (v - mean) / np.linalg.norm(v - mean) for k, v in vectors.items()}

    results = {}
    test_size = max(1, round(len(labeled) * test_ratio))
    for seed in range(seeds):
        rng = random.Random(seed)
        test = rng.sample(labeled, test_size)
        test_ids = {r["id"] for r in test}
        train = [r for r in rows if r["id"] not in test_ids]
        rng.shuffle(train)  # 승인 시각이 없어 무작위 순서로 데이터가 쌓이는 과정을 모사한다.
        steps = [*range(0, len(train), 100), "all"] if sizes == "every100" else sizes.split(",")
        for size in steps:
            n = len(train) if size == "all" else min(int(size), len(train))
            for dense in (False, True):
                key = (n, dense)
                if len(results.get(key, [])) <= seed:
                    results.setdefault(key, []).append(metrics(test, train[:n], vectors, dense))

    table = []
    for (n, dense), runs in sorted(results.items()):
        row = {"approved": n, "retrieval": "벡터+문자" if dense else "문자만"}
        for key in ("hit_at_1", "hit_at_2", "hit_at_3", "mrr", "precision_at_3"):
            values = [r[key] for r in runs]
            row[key] = round(statistics.mean(values), 3)
        hit3 = [r["hit_at_3"] for r in runs]
        p = statistics.mean(hit3)
        # 시드마다 평가 질문 test_size건: 이항 비율의 95% Wilson 구간을 계산하고, 시드 간 최소·최대도 함께 둔다.
        lo, hi = wilson(p, test_size)
        row.update({"hit_at_3_ci": [round(lo, 3), round(hi, 3)],
                    "hit_at_3_seed_range": [round(min(hit3), 3), round(max(hit3), 3)]})
        intents = {}
        for r in runs:
            for name, (hit, count) in r["intents"].items():
                cell = intents.setdefault(name, [0, 0])
                cell[0] += hit
                cell[1] += count
        row["intents"] = {k: {"hit_at_3": round(h / c, 3), "count": c} for k, (h, c) in sorted(intents.items())}
        table.append(row)
    meta = {"approved_total": len(rows), "labeled": len(labeled), "test_per_seed": test_size,
            "seeds": seeds, "model": MODEL, "center": center}
    return {"meta": meta, "table": table}


def show(rows, encoder, queries):
    """질문마다 운영 순위 로직이 고르는 상위 3건을 출력한다(승인 사례 전체 대상)."""
    texts = [embedding_text(r["text"]) for r in rows] + [embedding_text(q) for q in queries]
    embedded = list(encoder.embed(texts, batch_size=16))
    vectors = {r["id"]: v / np.linalg.norm(v) for r, v in zip(rows, embedded, strict=False)}
    for i, q in enumerate(queries):
        v = embedded[len(rows) + i]
        vectors["__query__"] = v / np.linalg.norm(v)
        ids = ranked_ids({"id": "__query__", "text": q}, rows, vectors, True)
        by_id = {r["id"]: r for r in rows}
        print(f"### {q} :: " + " | ".join(f"[{label(by_id[x]) or '-'}] {by_id[x]['text'][:30]}" for x in ids[:TOP_K]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", default="every100")
    parser.add_argument("--test-ratio", type=float, default=0.2)
    parser.add_argument("--seeds", type=int, default=5)
    parser.add_argument("--out", default="")
    parser.add_argument("--center", action="store_true")
    parser.add_argument("--gate", type=float, default=None,
                        help="의미 점수 차단 기준(글자 유사도). 음수면 차단하지 않음. 생략하면 운영값")
    parser.add_argument("--weight", type=float, default=None, help="근거 없는 의미 점수에 곱할 값. 생략하면 운영값")
    parser.add_argument("--show", nargs="*", default=[], help="이 질문들의 상위 3건을 함께 출력")
    args = parser.parse_args()

    from fastembed import TextEmbedding
    if args.gate is not None:
        review_feedback.DENSE_MIN_LEXICAL = None if args.gate < 0 else args.gate
    if args.weight is not None:
        review_feedback.UNSUPPORTED_DENSE_WEIGHT = args.weight
    encoder = TextEmbedding(MODEL, cache_dir=os.getenv("CAIFE_EMBEDDING_CACHE", "/models"), threads=2)
    try:
        report = evaluate(review_feedback.read_approved(), encoder, args.sizes, args.test_ratio, args.seeds, args.center)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    meta, table = report["meta"], report["table"]
    if args.show:
        show(review_feedback.read_approved(), encoder, args.show)
    print(f"승인 사례 {meta['approved_total']}건 · 평가 질문 {meta['test_per_seed']}건 × 시드 {args.seeds}회 평균")
    print("| 승인 사례 수 | 검색 | Hit@3 | MRR | Precision@3 |\n|---:|---|---:|---:|---:|")
    for t in table:
        print(f"| {t['approved']} | {t['retrieval']} | {t['hit_at_3']:.1%} | {t['mrr']:.3f} | {t['precision_at_3']:.1%} |")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
