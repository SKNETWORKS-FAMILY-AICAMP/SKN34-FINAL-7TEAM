"""Fit a reviewed intent classifier and store the fitted artifact and its evaluation together."""
import hashlib
import io
import json
import re
import unicodedata
from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import make_pipeline

from store import ROOT


def normalize(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


from functools import lru_cache


@lru_cache(maxsize=1)
def training_inputs():
    base = ROOT / "data/intents/processed"
    def rows(split):
        return [json.loads(s) for s in (base / f"{split}.jsonl").read_text(encoding="utf-8-sig").splitlines() if s]
    train, valid, test = (rows(s) for s in ("train", "validation", "test"))
    protected = {normalize(r["text"]) for r in valid + test}
    from probe_intents import CASES as probes
    from compare_intent_models import FRESH_CASES
    diagnostics = list(probes) + [(k, t) for k, texts in FRESH_CASES.items() for t in texts]
    protected.update(normalize(t) for _, t in diagnostics)
    labels = {r["intent"] for r in train}
    return train, test, protected, diagnostics, labels


def retrain(con):
    train, test, protected, diagnostics, labels = training_inputs()
    by_text = {normalize(r["text"]): (r["text"], r["intent"]) for r in train}
    accepted = list(con.execute("SELECT text,intent FROM run_approvals WHERE intent IS NOT NULL"))
    observed = {}
    for text, intent in accepted:
        key = normalize(text)
        if key in protected or intent not in labels:
            raise ValueError("평가 전용 문장이거나 학습 범위 밖의 의도입니다.")
        observed.setdefault(key, set()).add(intent)
        by_text[key] = (text, intent)
    # Identical words with different meanings require order context; keep them in retrieval only.
    for key, intents in observed.items():
        if len(intents) > 1:
            by_text.pop(key, None)
    def fit(examples):
        texts, intents = zip(*examples)
        model = make_pipeline(TfidfVectorizer(analyzer="char", ngram_range=(2, 3), lowercase=False, dtype=np.float32),
                              LogisticRegression(C=1, max_iter=2000, random_state=42))
        return model.fit(texts, intents)
    original = fit([(r["text"], r["intent"]) for r in train])
    revised = fit(list(by_text.values()))
    def score(model, examples):
        targets, texts = zip(*examples)
        predictions = model.predict(texts)
        return {"correct": int(np.sum(predictions == np.array(targets))), "total": len(targets),
                "macro_f1": round(f1_score(targets, predictions, average="macro"), 4)}
    evaluation = {}
    for key, examples in (("synthetic", [(r["intent"], r["text"]) for r in test]), ("diagnostic", diagnostics)):
        evaluation[key] = {"before": score(original, examples), "after": score(revised, examples)}
    blob = io.BytesIO()
    joblib.dump(revised, blob, compress=3)
    report = {"samples": len(by_text), "approved": len(accepted), "evaluation": evaluation,
              "sha256": hashlib.sha256(blob.getvalue()).hexdigest()}
    con.execute("INSERT INTO run_models(report, artifact) VALUES (?,?)", (json.dumps(report), blob.getvalue()))
    return report
