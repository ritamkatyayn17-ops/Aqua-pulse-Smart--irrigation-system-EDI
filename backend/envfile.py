"""Reads the .env file on the laptop (Vercel uses its own settings instead)."""
import os


def load_env(path, override=False):
    """KEY=value lines; # comments and blank lines are ignored. Returns True if the file exists."""
    if not os.path.exists(path):
        return False
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if override or key not in os.environ:
                os.environ[key] = value
    return True
