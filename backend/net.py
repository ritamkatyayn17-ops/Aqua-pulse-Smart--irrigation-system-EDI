"""One tiny HTTP client (standard library only). Tests swap it for a fake."""
import json
import os
import ssl
import urllib.error
import urllib.request


def _ssl_context():
    """Verified HTTPS. Python from python.org on a Mac has no certificates of its
    own, so fall back to the Mac's built-in list (still fully verified)."""
    ctx = ssl.create_default_context()
    if not ctx.cert_store_stats().get("x509_ca") and os.path.exists("/etc/ssl/cert.pem"):
        ctx.load_verify_locations("/etc/ssl/cert.pem")
    return ctx


_SSL = _ssl_context()


class HttpResult:
    def __init__(self, status, text):
        self.status = status
        self.text = text
        self.ok = 200 <= status < 300

    def json(self):
        return json.loads(self.text) if self.text else None


def request(url, method="GET", headers=None, body=None, timeout=10):
    """body: dict/list (sent as JSON) or None. Never raises for HTTP errors,
    only for network problems (no internet, timeout)."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}))
    if data is not None:
        req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "AquaPulse/1.0")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
            return HttpResult(r.status, r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return HttpResult(e.code, e.read().decode("utf-8", "replace"))
