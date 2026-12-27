"""Dashboard data (live + demo), "Water now" with the server-side PIN, and the website files."""
import os
import re
import unittest
from datetime import datetime, timezone

from helpers import WEATHER_DRY, read, req

from backend import endpoints, engine, storage
from backend.storage import LocalStore
from backend.util import iso_ago, iso_in


def ms(*args):
    return datetime(*args, tzinfo=timezone.utc).timestamp() * 1000


class StatusTests(unittest.TestCase):
    def setUp(self):
        engine.prime_weather_for_tests(WEATHER_DRY)
        self.store = LocalStore()
        storage.set_store_for_tests(self.store)

    def test_live_with_no_data_says_offline_no_fake_numbers(self):
        res = endpoints.status(req("GET"))
        self.assertTrue(res.body["ok"])
        self.assertFalse(res.body["demo"])
        self.assertFalse(res.body["device"]["online"])
        self.assertTrue(all(z.get("noData") for z in res.body["zones"]))

    def test_live_shows_latest_reading_and_online(self):
        endpoints.reading(req(body={"soil": [10, None, 50], "raw": [3200, 4095, 2400], "temperature": 30,
                                    "humidity": 16, "test_mode": True}))
        b = endpoints.status(req("GET")).body
        self.assertTrue(b["device"]["online"])
        self.assertTrue(b["device"]["testMode"])
        self.assertTrue(b["zones"][0]["water"])
        self.assertEqual(b["zones"][1]["status"], "check_sensor")
        self.assertEqual(b["air"]["humiditySource"], "weather")
        self.assertTrue(b["air"]["notes"])

    def test_demo_labelled_real_rules_never_stored(self):
        b = endpoints.status(req("GET", query={"demo": "1"})).body
        self.assertTrue(b["demo"])
        self.assertEqual(b["mode"], "demo")
        self.assertFalse(b["manualEnabled"], "no Water now in demo")
        self.assertEqual(len(b["zones"]), 3)
        self.assertTrue(all(z["rule"] for z in b["zones"]))
        self.assertIsNone(self.store.get_latest(), "demo must not save anything")
        self.assertEqual(endpoints.demo_reading(ms(2026, 12, 28, 10, 7))["raw"][2], 4095)
        self.assertNotEqual(endpoints.demo_reading(ms(2026, 12, 28, 10, 2))["raw"][2], 4095)

    def test_status_only_answers_get(self):
        self.assertEqual(endpoints.status(req("POST")).status, 405)


class WaterNowTests(unittest.TestCase):
    def setUp(self):
        engine.prime_weather_for_tests(WEATHER_DRY)
        self.store = LocalStore()
        storage.set_store_for_tests(self.store)

    def tearDown(self):
        os.environ.pop("WATER_PIN", None)

    def test_pin_checked_on_server_attempts_limited_command_queued(self):
        self.assertEqual(endpoints.water(req(body={"zone": 1, "pin": "1"})).status, 503, "disabled without a PIN")
        os.environ["WATER_PIN"] = "4821"
        self.assertEqual(endpoints.water(req(body={"zone": 9, "pin": "4821"})).status, 400)
        self.assertEqual(endpoints.water(req(body={"zone": 1, "seconds": 60, "pin": "4821"})).status, 400,
                         "more than 20 s refused")
        self.assertEqual(endpoints.water(req(body={"zone": 1, "seconds": "lots", "pin": "4821"})).status, 400)
        self.assertEqual(endpoints.water(req(body={"zone": 2, "seconds": 12, "pin": "4821"})).status, 200)
        self.assertEqual([(c["zone"], c["seconds"]) for c in self.store.take_commands()], [(2, 12)])

        for _ in range(5):
            self.assertEqual(endpoints.water(req(body={"zone": 1, "pin": "0000"}, ip="9.9.9.9")).status, 401)
        self.assertEqual(endpoints.water(req(body={"zone": 1, "pin": "4821"}, ip="9.9.9.9")).status, 429,
                         "locked out after 5 wrong PINs, even with the right one")
        self.assertEqual(endpoints.water(req(body={"zone": 1, "pin": "4821"}, ip="5.5.5.5")).status, 200,
                         "other visitors are not locked out")

    def test_manual_command_reaches_esp32_once_capped(self):
        self.store.add_command(3, 20, iso_in(60))
        self.store.add_command(1, 5, iso_ago(1))
        body = {"soil": [50, 50, 50], "raw": [2400, 2400, 2400], "temperature": 30, "humidity": 50}
        self.assertEqual(endpoints.reading(req(body=body)).body["manual"], [{"zone": 3, "seconds": 20}],
                         "expired commands are dropped")
        self.assertEqual(endpoints.reading(req(body=body)).body["manual"], [], "delivered only once")


class WebsiteFileTests(unittest.TestCase):
    def test_dashboard_escapes_server_text_and_has_no_secrets(self):
        app = read("app.js")
        self.assertIn("const esc = ", app)
        self.assertRegex(app, r"esc\(z\.reason\)", "reason must be escaped")
        for f in ("index.html", "app.js", "chat.js", "styles.css", "planner.html"):
            self.assertIsNone(re.search(r"sb_secret_|SUPABASE_SECRET_KEY|GEMINI_API_KEY=|AIza[0-9A-Za-z_-]{20}", read(f)),
                              "%s must not contain keys" % f)


if __name__ == "__main__":
    unittest.main()
