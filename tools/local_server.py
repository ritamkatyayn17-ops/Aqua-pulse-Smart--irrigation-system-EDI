"""Runs the website + API on your laptop, no Vercel account needed.

    python3 tools/local_server.py          then open http://localhost:3000
    PORT=3100 python3 tools/local_server.py

It behaves like Vercel for this project: static files from the project folder,
and /api/<name> handled by the same Python code Vercel runs.
"""
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from backend.envfile import load_env  # noqa: E402

# Settings must be loaded BEFORE the backend reads them.
ENV_LOADED = load_env(os.path.join(ROOT, ".env"))

from backend.endpoints import ENDPOINTS  # noqa: E402
from backend.web import run_endpoint  # noqa: E402

PORT = int(os.environ.get("PORT") or 3000)
STATIC_OK = {".html", ".csv", ".css", ".png", ".jpg", ".svg", ".ico", ".webmanifest", ".json"}
BROWSER_JS = {"app.js", "chat.js", "sw.js"}           # browser scripts only
BLOCKED_DIRS = ("backend/", "api/", "tools/", "tests/", "firmware/", "supabase/")
TYPES = {".webmanifest": "application/manifest+json", ".js": "text/javascript; charset=utf-8",
         ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}


class Handler(BaseHTTPRequestHandler):
    def handle_any(self):
        path = urlsplit(self.path).path
        if path.startswith("/api/"):
            endpoint = ENDPOINTS.get(path[5:].strip("/"))
            if endpoint is None:
                return self.send_text(404, "No such endpoint")
            res = run_endpoint(self, endpoint)
            print("%s %s -> %s" % (self.command, path, res.status), flush=True)
            return
        if self.command not in ("GET", "HEAD"):
            return self.send_text(405, "Method not allowed")
        rel = "index.html" if path == "/" else unquote(path[1:])
        full = os.path.realpath(os.path.join(ROOT, rel))
        ext = os.path.splitext(rel)[1].lower()
        blocked = (rel.startswith(".") or "/." in rel or rel.startswith(BLOCKED_DIRS)
                   or rel == "vercel.json" or not full.startswith(ROOT + os.sep))
        allowed = ext in STATIC_OK or (ext == ".js" and rel in BROWSER_JS)
        if blocked or not allowed or not os.path.isfile(full):
            return self.send_text(404, "Not found")
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(ext) or mimetypes.guess_type(rel)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if rel == "sw.js":
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    do_GET = do_POST = do_HEAD = do_PUT = do_PATCH = do_DELETE = handle_any

    def send_text(self, code, text):
        data = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def log_message(self, *args):
        pass


def main():
    print("Loaded settings from .env" if ENV_LOADED else "No .env file: using defaults (no Supabase, no Gemini, no device key)")
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print("AquaPulse running at http://localhost:%d" % PORT)
    print("Endpoint: http://localhost:%d/api/reading" % PORT)
    print("Stop with Ctrl+C", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
