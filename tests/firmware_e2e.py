"""End-to-end: the REAL firmware/main.py (fake pins) talking over HTTP to the
REAL backend running on this laptop.   Run: python3 tests/firmware_e2e.py

Starts tools/local_server.py on port 3199 with a test device key, runs a few
firmware cycles, and checks the decisions came from the server.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

REAL_SLEEP = time.sleep   # firmware_test swaps in a fake clock; keep the real one

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import firmware_test as fw  # noqa: E402  (reuses the fake hardware)

PORT = 3199


class RealResponse:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return json.loads(self._body)

    def close(self):
        pass


def http_post(url, data=None, headers=None, timeout=None):
    req = urllib.request.Request(url, data=data.encode(), headers=headers or {}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return RealResponse(r.status, r.read().decode())
    except urllib.error.HTTPError as e:
        return RealResponse(e.code, e.read().decode())


def main():
    env = dict(os.environ, PORT=str(PORT), DEVICE_KEY="e2e-key", SUPABASE_URL="", SUPABASE_SECRET_KEY="")
    data_dir = os.path.join(ROOT, ".data")
    store = os.path.join(data_dir, "store.json")
    if os.path.exists(store):
        os.rename(store, store + ".bak")
    server = subprocess.Popen([sys.executable, "tools/local_server.py"], cwd=ROOT, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    failures = []
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen("http://localhost:%d/" % PORT, timeout=1)
                break
            except Exception:
                REAL_SLEEP(0.1)
        else:
            print('E2E FAILED: local server did not start'); sys.exit(1)
        fw.requests.post = http_post
        fw.reset(SERVER_URL="http://localhost:%d/api/reading" % PORT, DEVICE_KEY="e2e-key")
        # Plant 1 ~10% (dry), plant 2 unplugged (4095), plant 3 ~50%
        fw.ADC_VALUES.update({34: 3290, 35: 4095, 32: 2450})
        d = fw.main.Device()
        d.cycle()
        p1 = fw.relay_on_periods(16)
        if len(p1) != 1:
            failures.append("plant 1 should be watered once by the server decision, got %r" % p1)
        if fw.ever_on(17):
            failures.append("plant 2 (unplugged sensor) must not be watered")
        if fw.ever_on(18):
            failures.append("plant 3 (50%) must not be watered")
        fw.CLOCK.sleep(60)
        d.cycle()                                 # server should now say cooling down
        if len(fw.relay_on_periods(16)) != 1:
            failures.append("plant 1 watered again during cooldown")
        if d.actions:
            failures.append("actions should be cleared after a successful report")

        # wrong key -> server refuses -> firmware falls back to offline rule
        fw.config.DEVICE_KEY = "wrong"
        fw.CLOCK.sleep(700)
        d.cycle()
        if len(fw.relay_on_periods(16)) != 2:
            failures.append("with server refusing, offline backup should water dry plant 1")
    finally:
        server.terminate()
        server.wait(5)
        if os.path.exists(store + ".bak"):
            os.replace(store + ".bak", store)

    if failures:
        print("E2E FAILED:")
        for f in failures:
            print(" -", f)
        sys.exit(1)
    print("E2E OK: firmware <-> backend over real HTTP (server decision, fault, cooldown, offline fallback)")


if __name__ == "__main__":
    main()
