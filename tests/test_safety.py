"""Exhaustive sweep of the server rules: thousands of combinations, looking for
any unsafe watering decision."""
import unittest
from datetime import datetime, timezone

import helpers  # noqa: F401  (sets up the import path)

from backend.config import ZONES
from backend.decide import decide_zone
from backend.sensors import check_soil
from backend.util import parse_iso

RAWS = [0, 5, 20, 21, 500, 1400, 2000, 3000, 3500, 4089, 4090, 4095, None, "junk"]
PERCENTS = [None, -5, 0, 5, 14.9, 15, 25, 29.9, 30, 35, 39.9, 40, 70, 100, 101, float("nan"), "x"]
LABELS = [None, "Low", "Medium", "High"]
WEATHERS = [None, {"rainChanceNext6h": 0, "rainNext6hMm": 0}, {"rainChanceNext6h": 90, "rainNext6hMm": 10},
            {"rainChanceNext6h": 59, "rainNext6hMm": 50}, {"rainChanceNext6h": 100, "rainNext6hMm": 1.9}]
NOW = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
LAST = [None, "2026-12-28T09:59:30Z", "2026-12-28T09:50:01Z", "2026-12-28T09:49:59Z", "2026-12-28T11:00:00Z"]


class SafetySweep(unittest.TestCase):
    def test_no_unsafe_watering_in_any_combination(self):
        count = waters = 0
        for zone in ZONES:
            for raw in RAWS:
                for p in PERCENTS:
                    soil = check_soil(raw, p)
                    for label in LABELS:
                        for weather in WEATHERS:
                            for last in LAST:
                                d = decide_zone(zone, soil, {"label": label, "confidence": 70} if label else None,
                                                weather, last, NOW)
                                count += 1
                                self.assertTrue(0 <= d["seconds"] <= 20)
                                if not d["water"]:
                                    self.assertEqual(d["seconds"], 0)
                                    continue
                                waters += 1
                                self.assertTrue(soil["ok"], "watered on a bad sensor: raw %r pct %r" % (raw, p))
                                self.assertTrue(raw in (None, "junk") or 20 < raw < 4090)
                                self.assertLess(soil["percent"], zone["dryBelow"] + 10)
                                if last:
                                    mins = (NOW - parse_iso(last)).total_seconds() / 60
                                    self.assertTrue(mins >= 10 or mins < 0, "watered during cooldown")
                                if weather and weather["rainChanceNext6h"] >= 60 and weather["rainNext6hMm"] >= 2:
                                    self.assertLess(soil["percent"], 15)
        self.assertGreater(count, 10000)
        self.assertGreater(waters, 0)


if __name__ == "__main__":
    unittest.main()
