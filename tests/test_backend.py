"""Sensor checks, watering rules, the AI model, the ESP32 endpoint and storage.
Run all tests: python3 -m unittest discover -s tests"""
import os
import unittest
from datetime import datetime, timezone

from helpers import WEATHER_DRY, WEATHER_RAIN, read, req

from backend import endpoints, engine, storage
from backend.config import RULES, ZONES
from backend.decide import decide_zone
from backend.predict import FEATURES, NUMERIC, create_model, parse_records
from backend.sensors import check_air, check_soil
from backend.storage import LocalStore, SupabaseStore
from backend.net import HttpResult

ZONE = ZONES[0]


def pred(label):
    return {"label": label, "confidence": 80}


def good(p):
    return check_soil(2000, p)


class SensorAndRuleTests(unittest.TestCase):
    def test_raw_extremes_are_check_sensor_never_zero_percent(self):
        for raw in (4095, 4092, 0, 5):
            s = check_soil(raw, 0)
            self.assertFalse(s["ok"], "raw %s should be a fault" % raw)
            self.assertIsNone(s["percent"])
        self.assertTrue(check_soil(2000, 40)["ok"])
        self.assertFalse(check_soil(2000, None)["ok"])
        self.assertFalse(check_soil(None, 140)["ok"])
        self.assertFalse(check_soil("abc", "xyz")["ok"])
        self.assertFalse(check_soil(2000, True)["ok"], "true/false is not a number")

    def test_faulty_sensor_never_waters(self):
        d = decide_zone(ZONE, check_soil(4095, 0), pred("High"), WEATHER_DRY)
        self.assertEqual((d["water"], d["rule"], d["status"]), (False, "R1", "check_sensor"))

    def test_critically_dry_waters_even_if_rain(self):
        d = decide_zone(ZONE, good(8), pred("High"), WEATHER_RAIN)
        self.assertTrue(d["water"])
        self.assertEqual(d["rule"], "R3")
        self.assertLessEqual(d["seconds"], 20)

    def test_rain_coming_skips(self):
        d = decide_zone(ZONE, good(25), pred("High"), WEATHER_RAIN)
        self.assertEqual((d["water"], d["rule"]), (False, "R4"))

    def test_cooldown(self):
        now = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
        d = decide_zone(ZONE, good(10), pred("High"), WEATHER_DRY, "2026-12-28T09:55:00Z", now)
        self.assertEqual((d["water"], d["rule"]), (False, "R2"))
        later = decide_zone(ZONE, good(10), pred("High"), WEATHER_DRY, "2026-12-28T09:45:00Z", now)
        self.assertTrue(later["water"])
        # Supabase-style time stamps work too
        d2 = decide_zone(ZONE, good(10), pred("High"), WEATHER_DRY, "2026-12-28T09:55:00.123456+00:00", now)
        self.assertEqual(d2["rule"], "R2")

    def test_every_decision_capped_at_20_seconds(self):
        self.assertEqual(RULES["maxSeconds"], 20)
        for p in (5, 12, 20, 29, 35, 50):
            for label in ("Low", "Medium", "High"):
                d = decide_zone(ZONE, good(p), pred(label), WEATHER_DRY)
                self.assertTrue(0 <= d["seconds"] <= 20)
                if not d["water"]:
                    self.assertEqual(d["seconds"], 0)

    def test_reason_text_has_no_dot_zero(self):
        d = decide_zone(ZONE, good(22), pred("Medium"), WEATHER_DRY)
        self.assertEqual(d["reason"], "Soil dry (22% < 30%), AI need Medium")

    def test_dht11_bad_humidity_replaced_by_weather(self):
        a = check_air(30, 16, WEATHER_DRY)
        self.assertEqual((a["humidity"], a["humiditySource"], len(a["notes"])), (55, "weather", 1))
        b = check_air(30, 60, WEATHER_DRY)
        self.assertEqual((b["humidity"], b["humiditySource"]), (60, "sensor"))


class ModelTests(unittest.TestCase):
    def test_one_bad_sensor_does_not_stop_the_others(self):
        r = engine.evaluate({"soil": [10, None, 50], "raw": [3200, 4095, 2000], "temperature": 30, "humidity": 55},
                            weather=WEATHER_DRY)
        self.assertTrue(r["zones"][0]["water"])
        self.assertEqual(r["zones"][1]["status"], "check_sensor")
        self.assertEqual(r["zones"][2]["rule"], "R7")

    def test_model_gets_seasonal_rainfall_not_forecast(self):
        model = engine.get_model()
        r = engine.evaluate({"soil": [40, 40, 40], "raw": [2000, 2000, 2000], "temperature": 30, "humidity": 55},
                            weather=dict(WEATHER_RAIN, rainNext6hMm=3))
        self.assertEqual(r["used"]["seasonalRainfallMm"], int(model.median_rainfall + 0.5))
        self.assertGreater(r["used"]["seasonalRainfallMm"], 500)

    def test_fast_predict_matches_full_sort(self):
        records = parse_records(read("irrigation_dataset.csv"))
        self.assertEqual(len(records), 8018)
        model = create_model(records)
        ranges = {k: (max(r[k] for r in records) - min(r[k] for r in records)) or 1 for k in NUMERIC}

        def naive(x):
            scored = []
            for r in records:
                d = 0
                for k in FEATURES:
                    d += abs(x[k] - r[k]) / ranges[k] if k in NUMERIC else (1 if x[k] != r[k] else 0)
                scored.append((d, r["Irrigation_Need"]))
            scored.sort(key=lambda t: t[0])
            votes = {}
            for d, label in scored[:7]:
                votes[label] = votes.get(label, 0) + 1 / (d + 0.05)
            return max(votes, key=votes.get)

        for r in records[::400]:
            self.assertEqual(model.predict(r)["label"], naive(r))

    def test_cross_validation_file_is_honest(self):
        import json
        cv = json.loads(read("data/knn_cv.json"))
        self.assertTrue(0.5 < cv["mean"]["accuracy"] < 0.99, "must not be the 99.8% from another model")
        self.assertEqual(len(cv["folds"]), 5)
        self.assertIn("backend/predict.py", cv["model"])


class ReadingEndpointTests(unittest.TestCase):
    def setUp(self):
        engine.prime_weather_for_tests(WEATHER_DRY)
        self.store = LocalStore()
        storage.set_store_for_tests(self.store)

    def tearDown(self):
        os.environ.pop("DEVICE_KEY", None)
        os.environ.pop("VERCEL", None)

    def test_decisions_storage_and_device_key(self):
        os.environ["DEVICE_KEY"] = "test-key"
        self.assertEqual(endpoints.reading(req(body={"soil": [10, 10, 10]})).status, 401)
        self.assertEqual(endpoints.reading(req(body={"soil": [10, 10, 10]}, headers={"x-device-key": "nope"})).status, 401)

        key = {"x-device-key": "test-key"}
        res = endpoints.reading(req(headers=key, body={"soil": [10, None, 60], "raw": [3200, 4095, 1700],
                                                       "temperature": 30, "humidity": 16, "test_mode": True}))
        self.assertEqual(res.status, 200)
        z = res.body["zones"]
        self.assertEqual(len(z), 3)
        self.assertTrue(z[0]["water"])
        self.assertEqual(z[1]["status"], "check_sensor")
        self.assertEqual(res.body["used"]["humiditySource"], "weather")
        self.assertEqual(len(self.store.get_latest()["decisions"]), 3)

        res2 = endpoints.reading(req(headers=key, body={"soil": [10, None, 60], "raw": [3200, 4095, 1700],
                                                        "temperature": 30, "humidity": 50,
                                                        "actions": [{"zone": 1, "seconds": 20, "source": "auto"}]}))
        self.assertEqual(res2.body["zones"][0]["rule"], "R2", "plant 1 must now be cooling down")

        del os.environ["DEVICE_KEY"]
        os.environ["VERCEL"] = "1"
        self.assertEqual(endpoints.reading(req(body={"soil": [10, 10, 10]})).status, 503,
                         "online, a missing DEVICE_KEY must block readings")

    def test_bad_bodies_are_refused_politely(self):
        self.assertEqual(endpoints.reading(req(body=b"not json")).status, 400)
        self.assertEqual(endpoints.reading(req(body=[1, 2, 3])).status, 400)
        self.assertEqual(endpoints.reading(req(body={"temperature": 30})).status, 400)
        self.assertEqual(endpoints.reading(req(method="GET")).status, 405)
        # junk inside the arrays is treated as "missing", never crashes
        res = endpoints.reading(req(body={"soil": ["x", {}, None], "raw": "oops", "actions": ["bad", {"zone": 9}]}))
        self.assertEqual(res.status, 200)
        self.assertTrue(all(z["status"] == "check_sensor" for z in res.body["zones"]))

    def test_json_output_never_contains_nan(self):
        engine.prime_weather_for_tests(None, "offline")
        res = endpoints.reading(req(body={"soil": [40, 40, 40], "raw": [2000, 2000, 2000]}))
        text = res.encoded().decode()
        self.assertNotIn("NaN", text)
        self.assertEqual(res.body["zones"][0]["rule"], "R7")


class WeatherTests(unittest.TestCase):
    def tearDown(self):
        engine.reset_weather_cache_for_tests()

    def test_slow_weather_never_blocks_a_reading(self):
        import time
        engine.reset_weather_cache_for_tests()
        old = engine.WEATHER_DEADLINE
        engine.WEATHER_DEADLINE = 0.3
        try:
            start = time.time()
            w = engine.get_cached_weather(lambda lat, lon: time.sleep(3))
            self.assertLess(time.time() - start, 1.5)
            self.assertIsNone(w["value"])
            self.assertIn("too slow", w["error"])
        finally:
            engine.WEATHER_DEADLINE = old

    def test_weather_errors_are_reported_and_cached(self):
        engine.reset_weather_cache_for_tests()
        calls = []

        def broken(lat, lon):
            calls.append(1)
            raise RuntimeError("no internet")

        self.assertEqual(engine.get_cached_weather(broken)["error"], "no internet")
        engine.get_cached_weather(broken)
        self.assertEqual(len(calls), 1, "a failure is not retried on every request")

    def test_open_meteo_answer_is_read_correctly(self):
        from backend.weather import get_weather
        import json
        sample = {"current": {"temperature_2m": 29.4, "relative_humidity_2m": 61, "wind_speed_10m": 7.2,
                              "precipitation": 0.0},
                  "hourly": {"precipitation": [0, 0.4, 1.25, None, 0, 0], "precipitation_probability": [10, 40, 75, None, 20, 5]}}
        w = get_weather(18.5, 73.8, http=lambda url, timeout=5: HttpResult(200, json.dumps(sample)))
        self.assertEqual(w, {"temperatureC": 29.4, "humidity": 61, "windKmh": 7.2, "rainNowMm": 0.0,
                             "rainNext6hMm": 1.7, "rainChanceNext6h": 75})


class StorageTests(unittest.TestCase):
    def test_supabase_secret_key_only_in_apikey_header(self):
        calls = []

        def fake_http(url, method="GET", headers=None, body=None, timeout=10):
            calls.append((url, method, headers, body))
            return HttpResult(201, '[{"id": 7}]')

        s = SupabaseStore("https://x.supabase.co/", "sb_secret_abc", fake_http)
        s.save_reading({"temperature": 30}, None,
                       [{"id": 1, "soil": 20, "raw": 2000, "status": "water", "rule": "R5", "water": True,
                         "seconds": 15, "need": "Medium", "reason": "x"}], [])
        self.assertEqual(calls[0][0], "https://x.supabase.co/rest/v1/readings")
        self.assertEqual(calls[0][2]["apikey"], "sb_secret_abc")
        self.assertNotIn("Authorization", calls[0][2])
        self.assertNotIn("sb_secret", calls[0][0], "key must never be in the URL")
        legacy = SupabaseStore("https://x.supabase.co", "eyJhbGciOi.legacy", fake_http)
        self.assertEqual(legacy.headers["Authorization"], "Bearer eyJhbGciOi.legacy")

    def test_supabase_errors_are_reported(self):
        s = SupabaseStore("https://x.supabase.co", "sb_secret_abc", lambda *a, **k: HttpResult(401, "bad key"))
        with self.assertRaises(RuntimeError):
            s.get_latest()

    def test_file_store_survives_restart_and_damage(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "store.json")
            a = LocalStore(path)
            a.add_command(2, 12, "2999-01-01T00:00:00.000Z")
            b = LocalStore(path)                       # "restart"
            self.assertEqual([c["zone"] for c in b.take_commands()], [2])
            with open(path, "w") as f:
                f.write("{broken")
            self.assertIsNone(LocalStore(path).get_latest(), "a damaged file starts fresh, no crash")


if __name__ == "__main__":
    unittest.main()
