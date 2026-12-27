"""The installable phone app (PWA) files and the Vercel setup."""
import json
import re
import unittest

from helpers import exists, read


class PwaTests(unittest.TestCase):
    def test_manifest_valid_and_icons_exist(self):
        m = json.loads(read("manifest.webmanifest"))
        self.assertEqual(m["display"], "standalone")
        self.assertTrue(any(i["sizes"] == "192x192" for i in m["icons"]))
        self.assertTrue(any(i["sizes"] == "512x512" and i.get("purpose") == "maskable" for i in m["icons"]))
        for i in m["icons"]:
            self.assertTrue(exists(i["src"]), "%s missing" % i["src"])

    def test_service_worker_caches_shell_never_live_data(self):
        sw = read("sw.js")
        shell = re.search(r"const SHELL = \[([\s\S]*?)\];", sw).group(1)
        self.assertNotIn("api/", shell)
        for f in re.findall(r"'([^']+)'", shell):
            if f != "./":
                self.assertTrue(exists(f), "%s listed in SHELL but missing" % f)
        self.assertRegex(sw, r"url\.pathname\.includes\('/api/'\)[\s\S]*?offline: true")

    def test_index_links_manifest_and_registers_worker(self):
        self.assertIn('rel="manifest" href="manifest.webmanifest"', read("index.html"))
        self.assertIn("serviceWorker.register('sw.js')", read("app.js"))


class VercelSetupTests(unittest.TestCase):
    def test_every_api_file_is_a_python_handler(self):
        for name in ("reading", "status", "water", "chat"):
            src = read("api/%s.py" % name)
            self.assertIn("class handler(EndpointHandler)", src, "Vercel needs a class called handler")
            self.assertFalse(exists("api/%s.js" % name), "old JavaScript endpoint still there")

    def test_vercel_config_includes_dataset_and_excludes_dev_files(self):
        cfg = json.loads(read("vercel.json"))
        fn = cfg["functions"]["api/*.py"]
        self.assertIn("irrigation_dataset.csv", fn["includeFiles"])
        for folder in ("tests", "tools", "firmware"):
            self.assertIn(folder, fn["excludeFiles"])


if __name__ == "__main__":
    unittest.main()
