"""Small helpers used everywhere: numbers, rounding and UTC time stamps."""
import math
from datetime import datetime, timedelta, timezone


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def to_num(v):
    """Number or None (None, '', text, NaN, True/False -> None)."""
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(n):
        return None
    return clean_num(n)


def round1(v):
    """Round to 1 decimal, halves up (like JavaScript's Math.round)."""
    return clean_num(math.floor(v * 10 + 0.5) / 10)


def round_half_up(v):
    return math.floor(v + 0.5)


def clean_num(v):
    """Show 30.0 as 30 in messages and JSON."""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def now_utc():
    return datetime.now(timezone.utc)


def iso(dt=None):
    """2026-12-28T10:00:00.000Z (same format everywhere, so text comparison works)."""
    dt = (dt or now_utc()).astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (dt.microsecond // 1000)


def iso_ago(seconds):
    return iso(now_utc() - timedelta(seconds=seconds))


def iso_in(seconds):
    return iso(now_utc() + timedelta(seconds=seconds))


def parse_iso(text):
    """Reads our own stamps and Supabase's (2026-12-28T10:00:00.123456+00:00)."""
    if isinstance(text, datetime):
        return text if text.tzinfo else text.replace(tzinfo=timezone.utc)
    s = str(text).strip().replace(" ", "T")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    # Python 3.10 and older only accept 3 or 6 fraction digits: normalise to 6.
    if "." in s:
        head, rest = s.split(".", 1)
        frac = ""
        while rest and rest[0].isdigit():
            frac, rest = frac + rest[0], rest[1:]
        s = head + "." + (frac + "000000")[:6] + rest
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
