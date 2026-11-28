"""Tiny SQLite key-value cache with TTL. Safe across threads (one connection per call)."""
import json
import sqlite3
import time
from contextlib import closing

from .config import DB_PATH


def _conn():
    c = sqlite3.connect(DB_PATH, timeout=15)
    c.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, ts REAL, v TEXT)")
    return c


def get(key, max_age_hours=None):
    with closing(_conn()) as c:
        row = c.execute("SELECT ts, v FROM kv WHERE k=?", (key,)).fetchone()
    if not row:
        return None
    ts, v = row
    if max_age_hours is not None and time.time() - ts > max_age_hours * 3600:
        return None
    try:
        return json.loads(v)
    except Exception:
        return None


def get_stale(key):
    """Return (value, age_hours) regardless of TTL — used as a fallback when the provider fails."""
    with closing(_conn()) as c:
        row = c.execute("SELECT ts, v FROM kv WHERE k=?", (key,)).fetchone()
    if not row:
        return None, None
    return json.loads(row[1]), (time.time() - row[0]) / 3600


def put(key, value):
    with closing(_conn()) as c:
        c.execute("INSERT OR REPLACE INTO kv (k, ts, v) VALUES (?,?,?)",
                  (key, time.time(), json.dumps(value, default=str)))
        c.commit()
