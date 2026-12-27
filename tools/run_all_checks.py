"""Runs every AquaPulse check in one go:

    python3 tools/run_all_checks.py

1. Backend, dashboard, chat, app and safety tests (tests/test_*.py)
2. ESP32 program tests with fake hardware (tests/firmware_test.py)
3. End-to-end: ESP32 program <-> real local server over HTTP (tests/firmware_e2e.py)
4. Secret scan (tools/check_secrets.py)
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS = [
    ("Backend + website tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"]),
    ("ESP32 program tests", [sys.executable, "-I", "tests/firmware_test.py"]),
    ("End-to-end test", [sys.executable, "-I", "tests/firmware_e2e.py"]),
    ("Secret scan", [sys.executable, "tools/check_secrets.py"]),
]


def main():
    failed = []
    for name, cmd in STEPS:
        print("\n=== %s ===" % name, flush=True)
        try:
            ok = subprocess.run(cmd, cwd=ROOT, timeout=300).returncode == 0
        except subprocess.TimeoutExpired:
            print("TIMED OUT after 5 minutes")
            ok = False
        if not ok:
            failed.append(name)
    print("\n" + ("ALL CHECKS PASSED" if not failed else "FAILED: " + ", ".join(failed)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
