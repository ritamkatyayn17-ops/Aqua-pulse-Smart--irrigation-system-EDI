"""Scans every file git would publish (tracked + new, not ignored) AND the
commit history for things that look like real keys or passwords.

    python3 tools/check_secrets.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

PATTERNS = [
    (r"sb_secret_[A-Za-z0-9_-]{10,}", "Supabase secret key"),
    (r"sb_publishable_[A-Za-z0-9_-]{10,}", "Supabase publishable key"),
    (r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}", "JWT (e.g. legacy Supabase key)"),
    (r"AIza[0-9A-Za-z_-]{30,}", "Google/Gemini API key"),
    (r"(?m)^(SUPABASE_SECRET_KEY|GEMINI_API_KEY|WATER_PIN)=(?!\s*$).+", "secret value in an env-style file"),
    (r"(?m)^DEVICE_KEY=(?!change-me|\s*$).+", "device key value in an env-style file"),
]
# Only checked in firmware/ (tests use obviously fake values like "k123").
FIRMWARE_PATTERNS = [
    (r'WIFI_PASSWORD\s*=\s*"(?!your-hotspot-password"|")[^"]+"', "WiFi password"),
    (r'DEVICE_KEY\s*=\s*"(?!same-value-as-DEVICE_KEY-in-Vercel"|")[^"]+"', "device key in firmware config"),
]
SELF = {"tools/check_secrets.py", "tools/check_secrets.js"}
MUST_IGNORE = [".env", "firmware/config.py", ".data/store.json"]


def git(*args):
    return subprocess.run(["git"] + list(args), capture_output=True, text=True, errors="replace").stdout


def main():
    files = [f for f in git("ls-files", "--cached", "--others", "--exclude-standard").splitlines()
             if f and f not in SELF and os.path.isfile(f)]
    problems = []
    for f in files:
        if f.endswith((".png", ".jpg", ".ico")):
            continue
        with open(f, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        pats = PATTERNS + (FIRMWARE_PATTERNS if f.startswith("firmware/") else [])
        problems += ["%s: %s" % (f, what) for pattern, what in pats if re.search(pattern, text)]

    history = git("log", "-p", "--all", "--", ".", ":(exclude)tools/check_secrets.js",
                  ":(exclude)tools/check_secrets.py", ":(exclude)irrigation_dataset.csv")
    problems += ["git history: %s" % what for pattern, what in PATTERNS[:4] if re.search(pattern, history)]

    tracked = set(git("ls-files").splitlines())
    for f in MUST_IGNORE:
        if subprocess.run(["git", "check-ignore", "-q", f]).returncode != 0:
            problems.append("%s is NOT git-ignored" % f)
        if f in tracked:
            problems.append("%s is tracked by git!" % f)

    if problems:
        print("POSSIBLE SECRETS FOUND:\n - " + "\n - ".join(problems))
        sys.exit(1)
    print("No secrets found in %d publishable files or git history. "
          ".env, firmware/config.py and .data/ are git-ignored." % len(files))


if __name__ == "__main__":
    main()
