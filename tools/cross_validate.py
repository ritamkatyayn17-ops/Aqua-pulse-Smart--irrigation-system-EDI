"""Honest test of OUR model (7-nearest-neighbours in backend/predict.py) with
stratified 5-fold cross-validation. The 99.8% in evaluation_metrics.csv came
from a different model; this measures the one the website actually uses.

    python3 tools/cross_validate.py      -> prints results and writes data/knn_cv.json

Each fold: the model is built ONLY from the other 4 folds (ranges included),
then predicts the held-out fold. Fixed random seed, so results are repeatable.
"""
import json
import os
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from backend.predict import create_model, parse_records  # noqa: E402

LABELS = ["Low", "Medium", "High"]
FOLDS = 5
SEED = 42


def mulberry32(seed):
    """Small fixed random generator (same numbers on every computer)."""
    state = [seed & 0xFFFFFFFF]

    def imul(a, b):
        return (a * b) & 0xFFFFFFFF

    def rand():
        state[0] = (state[0] + 0x6D2B79F5) & 0xFFFFFFFF
        a = state[0]
        t = imul(a ^ (a >> 15), 1 | a)
        t = ((t + imul(t ^ (t >> 7), 61 | t)) & 0xFFFFFFFF) ^ t
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296
    return rand


def metrics(pairs):
    per = {}
    for L in LABELS:
        tp = sum(1 for a, p in pairs if a == L and p == L)
        fn = sum(1 for a, p in pairs if a == L and p != L)
        fp = sum(1 for a, p in pairs if a != L and p == L)
        recall = tp / (tp + fn) if tp + fn else 0
        precision = tp / (tp + fp) if tp + fp else 0
        f1 = 2 * recall * precision / (recall + precision) if recall + precision else 0
        per[L] = {"recall": recall, "precision": precision, "f1": f1, "support": tp + fn}
    return {
        "accuracy": sum(1 for a, p in pairs if a == p) / len(pairs),
        "balancedAccuracy": sum(per[L]["recall"] for L in LABELS) / len(LABELS),
        "macroF1": sum(per[L]["f1"] for L in LABELS) / len(LABELS),
        "highRecall": per["High"]["recall"], "highPrecision": per["High"]["precision"],
        "perClass": per,
    }


def pct(v):
    return "%.1f%%" % (v * 100)


def main():
    started = time.time()
    with open(os.path.join(ROOT, "irrigation_dataset.csv"), encoding="utf-8") as f:
        records = parse_records(f.read())
    rand = mulberry32(SEED)
    fold_of = [0] * len(records)
    for label in LABELS:                       # stratified: each fold gets the same class mix
        idx = [i for i, r in enumerate(records) if r["Irrigation_Need"] == label]
        for i in range(len(idx) - 1, 0, -1):
            j = int(rand() * (i + 1))
            idx[i], idx[j] = idx[j], idx[i]
        for k, rec_index in enumerate(idx):
            fold_of[rec_index] = k % FOLDS

    folds, everything = [], []
    for f in range(FOLDS):
        model = create_model([r for i, r in enumerate(records) if fold_of[i] != f])
        test = [r for i, r in enumerate(records) if fold_of[i] == f]
        pairs = [(r["Irrigation_Need"], model.predict(r)["label"]) for r in test]
        everything += pairs
        m = metrics(pairs)
        folds.append(dict(m, fold=f + 1, n=len(test)))
        print("Fold %d: accuracy %s  balanced %s  macro F1 %s  High recall %s  High precision %s"
              % (f + 1, pct(m["accuracy"]), pct(m["balancedAccuracy"]), pct(m["macroF1"]),
                 pct(m["highRecall"]), pct(m["highPrecision"])), flush=True)

    mean = lambda k: sum(x[k] for x in folds) / FOLDS
    confusion = [[sum(1 for x in everything if x == (a, p)) for p in LABELS] for a in LABELS]
    keys = ["accuracy", "balancedAccuracy", "macroF1", "highRecall", "highPrecision"]
    out = {
        "model": "7-nearest-neighbours (backend/predict.py)",
        "method": "Stratified %d-fold cross-validation, seed %d, %d rows" % (FOLDS, SEED, len(records)),
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mean": {k: mean(k) for k in keys},
        "classCounts": {L: sum(1 for r in records if r["Irrigation_Need"] == L) for L in LABELS},
        "confusion": {"labels": LABELS, "rows": "actual", "cols": "predicted", "matrix": confusion},
        "folds": [dict({"fold": x["fold"], "n": x["n"]}, **{k: x[k] for k in keys}) for x in folds],
    }
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    with open(os.path.join(ROOT, "data", "knn_cv.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
        f.write("\n")
    m = out["mean"]
    print("\nMEAN  accuracy %s  balanced %s  macro F1 %s  High recall %s  High precision %s"
          % (pct(m["accuracy"]), pct(m["balancedAccuracy"]), pct(m["macroF1"]), pct(m["highRecall"]), pct(m["highPrecision"])))
    print("Confusion (rows = actual Low/Medium/High, cols = predicted):", json.dumps(confusion))
    print("Saved data/knn_cv.json (%.1f s)" % (time.time() - started))


if __name__ == "__main__":
    main()
