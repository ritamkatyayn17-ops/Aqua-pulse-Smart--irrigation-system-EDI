"""The plain request/response objects our endpoints use, plus helpers.
The same endpoint code runs on Vercel (api/*.py), on the laptop server
(tools/local_server.py) and in the tests."""
import hashlib
import hmac
import json
import math
import os
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

MAX_BODY_BYTES = 32 * 1024     # readings and chat messages are tiny


class Request:
    def __init__(self, method="GET", path="/", headers=None, body=b"", ip="unknown", query=None):
        self.method = method.upper()
        self.path = path
        self.headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.ip = ip
        self.query = query or {}

    def json(self):
        """Parsed JSON body: {} when empty, None when it isn't valid JSON."""
        if not self.body.strip():
            return {}
        try:
            return json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None

    def json_object(self):
        data = self.json()
        return data if isinstance(data, dict) else None


class Response:
    def __init__(self, status, body, headers=None):
        self.status = status
        self.body = body
        self.headers = {"Cache-Control": "no-store"}
        self.headers.update(headers or {})

    def encoded(self):
        return json.dumps(_finite(self.body), ensure_ascii=False, indent=2).encode("utf-8")


def _finite(v):
    """JSON has no NaN/Infinity: send null instead."""
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, dict):
        return {k: _finite(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_finite(x) for x in v]
    return v


def reply(status, body, headers=None):
    return Response(status, body, headers)


def method_not_allowed(allow):
    return Response(405, {"ok": False, "error": "Use %s" % allow}, {"Allow": allow})


def visitor_key(req):
    """Visitors are identified only by a salted hash of their IP (never stored raw)."""
    forwarded = req.headers.get("x-forwarded-for", "").split(",")[0].strip()
    ip = forwarded or req.ip or "unknown"
    salt = os.environ.get("IP_HASH_SALT") or "aquapulse"
    return hashlib.sha256((salt + ip).encode("utf-8")).hexdigest()[:32]


def safe_equal(a, b):
    """Compares secrets in constant time (no timing hints for attackers)."""
    return hmac.compare_digest(str(a if a is not None else "").encode("utf-8"),
                               str(b if b is not None else "").encode("utf-8"))


# ---------- adapter for Vercel and the laptop server ----------
def request_from_handler(h):
    parts = urlsplit(h.path)
    length = int(h.headers.get("Content-Length") or 0)
    body = h.rfile.read(min(length, MAX_BODY_BYTES + 1)) if length > 0 else b""
    query = {k: v[-1] for k, v in parse_qs(parts.query).items()}
    return Request(h.command, parts.path, dict(h.headers.items()), body,
                   h.client_address[0] if h.client_address else "unknown", query)


def send_response(h, res):
    data = res.encoded()
    h.send_response(res.status)
    h.send_header("Content-Type", "application/json; charset=utf-8")
    h.send_header("Content-Length", str(len(data)))
    for k, v in res.headers.items():
        h.send_header(k, v)
    h.end_headers()
    if h.command != "HEAD":
        h.wfile.write(data)


def run_endpoint(h, endpoint):
    try:
        req = request_from_handler(h)
        if len(req.body) > MAX_BODY_BYTES:
            res = Response(413, {"ok": False, "error": "Request too large"})
        else:
            res = endpoint(req)
    except Exception as err:   # never show a Python traceback to visitors
        res = Response(500, {"ok": False, "error": "Server error: %s" % type(err).__name__})
    send_response(h, res)
    return res


class EndpointHandler(BaseHTTPRequestHandler):
    """Base for the classes in api/*.py. Set `endpoint` to a function(Request) -> Response."""
    endpoint = None

    def _run(self):
        run_endpoint(self, type(self).endpoint)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _run

    def log_message(self, *args):
        pass
