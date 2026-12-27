"""AquaPulse AI model: k-nearest neighbours over irrigation_dataset.csv.

Find the 7 rows in the dataset most similar to the current situation and let
them vote (closer rows count more) on Low / Medium / High irrigation need.
Written in plain Python (no libraries), so it runs anywhere, including Vercel.
"""
import csv
import io

FEATURES = [
    "Soil_Moisture", "Crop_Growth_Stage", "Mulching_Used", "Wind_Speed_kmh",
    "Temperature_C", "Rainfall_mm", "Humidity", "Crop_Type",
]
NUMERIC = ["Soil_Moisture", "Wind_Speed_kmh", "Temperature_C", "Rainfall_mm", "Humidity"]
TEXT = [k for k in FEATURES if k not in NUMERIC]   # Crop_Growth_Stage, Mulching_Used, Crop_Type
CROPS = ["Wheat", "Maize", "Rice", "Cotton", "Potato", "Sugarcane"]
STAGES = ["Sowing", "Vegetative", "Flowering", "Harvest"]
LABEL = "Irrigation_Need"
K = 7


def _number(text):
    try:
        n = float(text)
    except (TypeError, ValueError):
        return None
    return n if n == n and n not in (float("inf"), float("-inf")) else None


def parse_records(text):
    """CSV text -> list of dicts with the 8 features + Irrigation_Need."""
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    rows = [r for r in rows if any(v.strip() for v in r)]
    head = [v.strip() for v in rows[0]]
    index = {name: i for i, name in enumerate(head)}
    for k in FEATURES + [LABEL]:
        if k not in index:
            raise ValueError("Dataset is missing column %s" % k)
    records = []
    for r in rows[1:]:
        cell = lambda k: r[index[k]] if index[k] < len(r) else ""
        rec = {}
        ok = True
        for k in FEATURES + [LABEL]:
            if k in NUMERIC:
                rec[k] = _number(cell(k))
                ok = ok and rec[k] is not None
            else:
                rec[k] = cell(k).strip()
        if ok and rec[LABEL]:
            records.append(rec)
    return records


def _median(values):
    s = sorted(values)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


class Model:
    """Built once from the records; predict() is then called per plant."""

    def __init__(self, records):
        if not records:
            raise ValueError("No usable rows in the dataset")
        self.size = len(records)
        self.min = {k: min(r[k] for r in records) for k in NUMERIC}
        self.max = {k: max(r[k] for r in records) for k in NUMERIC}
        self.ranges = {k: (self.max[k] - self.min[k]) or 1 for k in NUMERIC}
        self.median_rainfall = _median([r["Rainfall_mm"] for r in records])
        # Pre-pack every row as (numbers, text-group number, label) for speed.
        groups = {}
        self._rows = []
        for r in records:
            g = groups.setdefault(tuple(r[k] for k in TEXT), len(groups))
            self._rows.append((tuple(r[k] for k in NUMERIC), g, r[LABEL]))
        self._groups = list(groups)

    def predict(self, x):
        """x: dict with the 8 features. Returns label, confidence %, out-of-range list."""
        xs = [float(x[k]) for k in NUMERIC]
        rg = [self.ranges[k] for k in NUMERIC]
        x0, x1, x2, x3, x4 = xs
        r0, r1, r2, r3, r4 = rg
        # Text mismatches only depend on the group, so count them once per group.
        text_in = tuple(x[k] for k in TEXT)
        mismatches = [sum(1 for a, b in zip(text_in, g) if a != b) for g in self._groups]

        nearest = []            # sorted list of [distance, label], at most K long
        worst = float("inf")
        for (n0, n1, n2, n3, n4), g, label in self._rows:
            d = abs(x0 - n0) / r0
            if d >= worst:      # distance only grows from here: cannot get into the top 7
                continue
            d += abs(x1 - n1) / r1
            d += abs(x2 - n2) / r2
            d += abs(x3 - n3) / r3
            d += abs(x4 - n4) / r4
            for _ in range(mismatches[g]):
                d += 1
            if d >= worst:
                continue
            # Insert keeping order; on equal distance the earlier row stays first.
            i = len(nearest) if len(nearest) < K else K - 1
            if len(nearest) < K:
                nearest.append([d, label])
            else:
                nearest[i] = [d, label]
            while i > 0 and nearest[i - 1][0] > nearest[i][0]:
                nearest[i - 1], nearest[i] = nearest[i], nearest[i - 1]
                i -= 1
            if len(nearest) == K:
                worst = nearest[-1][0]

        votes = {}
        for d, label in nearest:
            votes[label] = votes.get(label, 0) + 1 / (d + 0.05)
        best = sorted(votes, key=lambda k: -votes[k])[0]
        total = sum(votes.values())
        confidence = int(1000 * votes[best] / total + 0.5) / 10
        out_of_range = [k for k in NUMERIC if float(x[k]) < self.min[k] or float(x[k]) > self.max[k]]
        return {"label": best, "confidence": confidence, "outOfRange": out_of_range}


def create_model(records):
    return Model(records)
