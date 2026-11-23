"""Compare the CAIFE six-intent baseline and a two-hidden-layer neural network."""
import argparse
import json
import platform
import random
import sys
import unicodedata
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from threadpoolctl import threadpool_limits

# Independently drafted single-intent examples, frozen before prediction.
FRESH_CASES = {
    "메뉴_문의": [
        "달지 않은 음료도 있남?", "흑당라테는 무슨 맛이여?",
        "유자차에 카페인이 들었나예?", "이 음료가 얼마나 커요?",
        "우유 대신 넣는 게 있습니까", "저 초콜릿 음료에 견과 들어가?",
        "어르신이 마실 만한 따신 차 뭐가 좋겠어유?", "이 빵 한 개 얼마여?",
        "크림 들어간 커피 이름이 뭐였지?", "그 작은 커피는 몇 밀리예요?",
    ],
    "수량_변경": [
        "방금 고른 라테는 총 넉 잔으로 맞춰주이소", "담긴 두 개를 한 개로 줄여 줘유",
        "쿠키 개수만 다섯으로 바꿔 주세요", "저거 네 잔 말고 셋으로 해",
        "그 커피에 한 잔 보태서 전부 세 잔 되게 혀", "세 잔으로 잡힌 거 반만 말고 두 잔 해 주오",
        "내 거 두 봉지로 정정해 주실래요", "같은 차를 모두 세 컵으로 고쳐줘",
        "담겨 있는 빵을 하나 더 늘려 봐요", "라테 수량만 두 배로 해볼까",
    ],
    "주문_삭제": [
        "내 장바구니에서 그 빵만 지워주이소", "커피는 두고 샌드위치는 빼는 걸로 해유",
        "좀 전에 넣은 그 음료는 취소하겠소", "휘낭시에는 생각 바뀌었어. 그거만 없애",
        "방금 담은 과자는 안 먹겠어", "초콜릿 음료만 주문에서 빼부러",
        "이 차는 도로 물려줘요", "선택한 거 중에서 주스는 담지 말게",
        "에이드 들어간 줄만 없애 줄래요", "쿠키는 빼고 나머지는 두소",
    ],
    "주문_추가": [
        "아이스 아메 두 잔 할게예", "따신 보리차 한 컵 주이소",
        "아이스티 하나 주쇼", "초코 음료로 한 잔 부탁드려유",
        "라떼 말고 아이스 녹차라테 한 잔 주문할게요", "차가운 유자차 한 잔 넣어주게",
        "여기에 치즈케이크도 하나 할랍니다", "아메 한 잔 담아 봐유",
        "생크림 와플 두 개 다오", "저 그림에 있는 딸기 주스 하나 살게",
    ],
    "주문_확인": [
        "내가 고른 게 뭐뭐여?", "담긴 음료랑 빵 전부 불러주이소",
        "여기까지 내가 산 거가 뭡니꺼", "아까 고른 차도 들어갔는지 봐줘유",
        "모두 합쳐 지금 얼마 나왔어?", "내가 와플 골랐는지 알려줘",
        "결제 전에 담아 둔 거 하나씩 읽어볼래?", "내 주문 이름들이랑 개수 좀 불러줘",
        "전체 장바구니에 몇 개 들었수", "총 몇 잔 시켰는지만 알려 주게",
    ],
    "화면_조작": [
        "안 보인다 글자 좀 큼직하게 혀", "이 화면 닫고 저번 화면으로 가유",
        "디저트 탭으로 넘겨주이소", "아래쪽 메뉴도 보이게 내려 봐",
        "지금 사진들 크게 띄워주세요", "처음 페이지로 가 주게",
        "차 목록 뜨는 화면으로 바꿔 달라구요", "새로 나온 메뉴 탭 열어 줘유",
        "화면 확대 좀 해주쇼", "다음 쪽 넘겨 볼 수 있나?",
    ],
}


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text) if c.isalnum()).casefold()


def classifier_report(expected, predicted, labels, scores):
    pairs = list(zip(expected, predicted, strict=True))
    return {
        **scores(expected, predicted),
        "correct": sum(actual == guess for actual, guess in pairs),
        "total": len(pairs),
        "correct_by_intent": {
            label: sum(actual == guess == label for actual, guess in pairs) for label in labels
        },
    }


def time_requests(models, requests):
    names = list(models)
    for model in models.values():
        for request in requests:
            model.predict(request)
    timings = {name: [] for name in names}
    for repetition in range(30):
        order = list(requests)
        random.Random(repetition).shuffle(order)
        for index, request in enumerate(order):
            # Alternate models to balance machine load and execution order.
            for name in (names if (repetition + index) % 2 == 0 else reversed(names)):
                start = perf_counter_ns()
                models[name].predict(request)
                timings[name].append((perf_counter_ns() - start) / 1e6)
    return {
        name: {
            "calls": len(values),
            "median_ms": float(np.median(values)),
            "p95_ms": float(np.quantile(values, 0.95)),
        }
        for name, values in timings.items()
    }


def run(project, output):
    sys.path.insert(0, str(project / "scripts" / "preprocessing"))
    from probe_intents import CASES
    from train_intents import read_splits, scores

    splits, hashes = read_splits(project / "data" / "intents" / "processed")
    fit_texts = [row["text"] for row in splits["train"]]
    fit_labels = [row["intent"] for row in splits["train"]]
    labels = sorted(set(fit_labels))
    fresh = [(label, text) for label, texts in FRESH_CASES.items() for text in texts]
    labeled = {
        "validation": [(row["intent"], row["text"]) for row in splits["validation"]],
        "synthetic_test": [(row["intent"], row["text"]) for row in splits["test"]],
        "previous_diagnostic": CASES,
        "new_diagnostic": fresh,
    }
    known = {normalized(row["text"]) for rows in splits.values() for row in rows}
    known.update(normalized(text) for _, text in CASES)
    fresh_texts = [normalized(text) for _, text in fresh]
    if set(fresh_texts) & known or len(set(fresh_texts)) != len(fresh):
        raise ValueError("New benchmark duplicates existing or new sentences")
    if set(FRESH_CASES) != set(labels):
        raise ValueError("Benchmark and training labels differ")

    vectorizer = TfidfVectorizer(
        analyzer="char", ngram_range=(2, 3), lowercase=False, dtype=np.float32
    )
    inputs = vectorizer.fit_transform(fit_texts)
    baseline = LogisticRegression(C=1, solver="lbfgs", max_iter=2000, random_state=42)
    seed_results = {}
    with threadpool_limits(limits=1):
        start = perf_counter_ns()
        baseline.fit(inputs, fit_labels)
        baseline_time = (perf_counter_ns() - start) / 1e9
        models = {"logistic": Pipeline([("tfidf", vectorizer), ("classifier", baseline)])}
        # Defaults are held fixed. Seed 42 is the primary comparison.
        for seed in (42, 7, 17):
            neural = MLPClassifier(
                hidden_layer_sizes=(64, 32), activation="relu", solver="adam",
                alpha=0.0001, max_iter=600, random_state=seed
            )
            start = perf_counter_ns()
            neural.fit(inputs, fit_labels)
            train_seconds = (perf_counter_ns() - start) / 1e9
            model = Pipeline([("tfidf", vectorizer), ("classifier", neural)])
            if seed == 42:
                models["mlp"] = model
            seed_results[str(seed)] = {
                "fit_seconds": train_seconds,
                "iterations": neural.n_iter_,
                "new_diagnostic": classifier_report(
                    [label for label, _ in fresh],
                    model.predict([text for _, text in fresh]),
                    labels, scores
                ),
            }

        evaluation = {}
        for split, cases in labeled.items():
            expected, sentences = zip(*cases)
            predictions = {name: model.predict(sentences).tolist() for name, model in models.items()}
            evaluation[split] = {
                name: classifier_report(expected, predicted, labels, scores)
                for name, predicted in predictions.items()
            }
            evaluation[split]["examples"] = [
                {"text": text, "expected": label, "logistic": logistic, "mlp": mlp}
                for (label, text), logistic, mlp in zip(cases, predictions["logistic"], predictions["mlp"], strict=True)
            ]
        latency = time_requests(models, [[text] for _, text in fresh])

    new = evaluation["new_diagnostic"]["examples"]
    wins = Counter(
        "both_correct" if row["logistic"] == row["mlp"] == row["expected"]
        else "logistic_only" if row["logistic"] == row["expected"]
        else "mlp_only" if row["mlp"] == row["expected"] else "both_wrong"
        for row in new
    )
    result = {
        "task": "CAIFE six-class utterance intent classification",
        "training_count": len(fit_texts),
        "split_sha256": hashes,
        "environment": {"platform": platform.platform(), "processor": platform.processor(),
                        "python": platform.python_version(),
                        **{package: version(package) for package in ("numpy", "scipy", "scikit-learn")}},
        "latency": latency,
        "logistic_fit_seconds": baseline_time,
        "mlp_seeds": seed_results,
        "new_diagnostic_paired": dict(wins),
        "evaluation": evaluation,
    }
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name, values in evaluation.items():
        print(name, {model: stats["correct"] for model, stats in values.items() if model != "examples"})
    print("latency_ms", latency)
    print("new_diagnostic_paired", dict(wins))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.project, args.output)
