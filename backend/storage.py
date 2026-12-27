"""Where readings, decisions, watering commands and rate-limit attempts are kept.
  - Supabase  (when SUPABASE_URL + SUPABASE_SECRET_KEY are set)  <- use this online
  - File      (.data/store.json, laptop only, when Supabase isn't set)
  - Memory    (Vercel without Supabase: works, but forgets on every cold start)
The secret key is only ever used here, on the server."""
import json
import os
import threading
from urllib.parse import quote

from . import net
from .util import iso, iso_ago

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEEP = {"readings": 300, "decisions": 900, "waterings": 300, "commands": 100, "attempts": 500}
TABLES = list(KEEP)


# ---------- shared logic ----------
def _last_water_times(decisions, waterings):
    out = {}
    for row in [d for d in decisions if d.get("water")] + list(waterings):
        zone = int(row["zone"])
        if zone not in out or row["created_at"] > out[zone]:
            out[zone] = row["created_at"]
    return out


def to_decision_row(reading_id, z):
    return {"reading_id": reading_id, "zone": z["id"], "soil": z["soil"], "raw": z["raw"],
            "status": z["status"], "rule": z["rule"], "water": z["water"], "seconds": z["seconds"],
            "need": z["need"], "reason": z["reason"]}


def to_watering_row(a):
    try:
        seconds = int(float(a.get("seconds") or 0))
    except (TypeError, ValueError):
        seconds = 0
    return {"zone": int(a["zone"]), "seconds": seconds, "source": str(a.get("source") or "auto")[:20],
            "test_mode": bool(a.get("test_mode"))}


# ---------- in-memory / file store ----------
class LocalStore:
    def __init__(self, path=None):
        self.kind = "file" if path else "memory"
        self.path = path
        self.data = None
        self.next_id = 1
        self.lock = threading.Lock()

    def _load(self):
        if self.data is None:
            self.data = {t: [] for t in TABLES}
            if self.path and os.path.exists(self.path):
                try:
                    with open(self.path, encoding="utf-8") as f:
                        saved = json.load(f)
                    for t in TABLES:
                        self.data[t] = list(saved.get(t) or [])
                except (OSError, ValueError):
                    pass   # damaged file: start fresh
            ids = [r.get("id") or 0 for t in TABLES for r in self.data[t]]
            self.next_id = max([0] + ids) + 1
        return self.data

    def _save(self):
        for t, keep in KEEP.items():
            self.data[t] = self.data[t][-keep:]
        if not self.path:
            return
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f)
        os.replace(tmp, self.path)       # never leaves a half-written file

    def _insert(self, table, rows):
        d = self._load()
        stamped = []
        for r in rows:
            row = {"id": self.next_id, "created_at": iso()}
            row.update(r)
            self.next_id += 1
            stamped.append(row)
        d[table].extend(stamped)
        self._save()
        return stamped

    def save_reading(self, reading, weather, decisions, actions):
        with self.lock:
            row = self._insert("readings", [{"temperature": reading.get("temperature"),
                                             "humidity": reading.get("humidity"),
                                             "test_mode": bool(reading.get("test_mode")),
                                             "payload": reading, "weather": weather}])[0]
            self._insert("decisions", [to_decision_row(row["id"], z) for z in decisions])
            if actions:
                self._insert("waterings", [to_watering_row(a) for a in actions])
            return row

    def get_latest(self):
        with self.lock:
            d = self._load()
            if not d["readings"]:
                return None
            reading = max(d["readings"], key=lambda r: r["created_at"])
            decisions = sorted((x for x in d["decisions"] if x["reading_id"] == reading["id"]),
                               key=lambda x: x["zone"])
            return {"reading": reading, "decisions": decisions}

    def get_last_water_times(self):
        with self.lock:
            d = self._load()
            return _last_water_times(d["decisions"], d["waterings"])

    def add_command(self, zone, seconds, expires_at):
        with self.lock:
            return self._insert("commands", [{"zone": zone, "seconds": seconds, "status": "pending",
                                              "expires_at": expires_at}])[0]

    def take_commands(self):
        """Pending commands, each handed out once; old ones expire."""
        with self.lock:
            d = self._load()
            now = iso()
            out = []
            for c in d["commands"]:
                if c["status"] != "pending":
                    continue
                if c["expires_at"] < now:
                    c["status"] = "expired"
                    continue
                c["status"], c["sent_at"] = "sent", now
                out.append(dict(c))
            self._save()
            return out

    def add_attempt(self, kind, key, ok):
        with self.lock:
            self._insert("attempts", [{"kind": kind, "key": key, "ok": ok}])

    def count_attempts(self, kind, key, since_iso, ok=None):
        with self.lock:
            return sum(1 for a in self._load()["attempts"]
                       if a["kind"] == kind and a["key"] == key and a["created_at"] >= since_iso
                       and (ok is None or a["ok"] == ok))


# ---------- Supabase store (REST API) ----------
class SupabaseStore:
    def __init__(self, url, key, http=None):
        self.kind = "supabase"
        self.base = url.rstrip("/") + "/rest/v1/"
        self.headers = {"apikey": key}
        # Legacy service_role keys are JWTs and also need the Authorization header.
        if key.startswith("eyJ"):
            self.headers["Authorization"] = "Bearer " + key
        self.http = http or net.request

    def _req(self, path_and_query, method="GET", body=None, prefer=None):
        headers = dict(self.headers)
        if prefer:
            headers["Prefer"] = prefer
        r = self.http(self.base + path_and_query, method=method, headers=headers, body=body, timeout=8)
        if not r.ok:
            raise RuntimeError("Supabase %s %s failed (%s): %s"
                               % (method, path_and_query.split("?")[0], r.status, (r.text or "")[:200]))
        return None if r.status == 204 or not r.text else r.json()

    def save_reading(self, reading, weather, decisions, actions):
        row = self._req("readings", "POST", prefer="return=representation", body=[{
            "temperature": reading.get("temperature"), "humidity": reading.get("humidity"),
            "test_mode": bool(reading.get("test_mode")), "payload": reading, "weather": weather}])[0]
        self._req("decisions", "POST", body=[to_decision_row(row["id"], z) for z in decisions])
        if actions:
            self._req("waterings", "POST", body=[to_watering_row(a) for a in actions])
        return row

    def get_latest(self):
        rows = self._req("readings?select=*&order=created_at.desc&limit=1") or []
        if not rows:
            return None
        reading = rows[0]
        decisions = self._req("decisions?select=*&reading_id=eq.%s&order=zone.asc" % int(reading["id"])) or []
        return {"reading": reading, "decisions": decisions}

    def get_last_water_times(self):
        since = quote(iso_ago(24 * 3600))
        decisions = self._req("decisions?select=zone,created_at,water&water=eq.true&created_at=gte.%s"
                              "&order=created_at.desc&limit=50" % since) or []
        waterings = self._req("waterings?select=zone,created_at&created_at=gte.%s"
                              "&order=created_at.desc&limit=50" % since) or []
        return _last_water_times(decisions, waterings)

    def add_command(self, zone, seconds, expires_at):
        return self._req("commands", "POST", prefer="return=representation",
                         body=[{"zone": zone, "seconds": seconds, "status": "pending", "expires_at": expires_at}])[0]

    def take_commands(self):
        now = quote(iso())
        self._req("commands?status=eq.pending&expires_at=lt.%s" % now, "PATCH", body={"status": "expired"})
        return self._req("commands?status=eq.pending&select=*", "PATCH", prefer="return=representation",
                         body={"status": "sent", "sent_at": iso()}) or []

    def add_attempt(self, kind, key, ok):
        self._req("attempts", "POST", body=[{"kind": kind, "key": key, "ok": ok}])

    def count_attempts(self, kind, key, since_iso, ok=None):
        q = "attempts?select=id&kind=eq.%s&key=eq.%s&created_at=gte.%s" % (quote(kind), quote(key), quote(since_iso))
        if ok is not None:
            q += "&ok=eq.%s" % ("true" if ok else "false")
        return len(self._req(q + "&limit=1000") or [])


# ---------- pick a store ----------
_store = None


def get_store():
    global _store
    if _store is None:
        url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SECRET_KEY")
        if url and key:
            _store = SupabaseStore(url, key)
        elif os.environ.get("VERCEL"):
            _store = LocalStore()
        else:
            _store = LocalStore(os.path.join(ROOT, ".data", "store.json"))
    return _store


def set_store_for_tests(store):
    global _store
    _store = store
