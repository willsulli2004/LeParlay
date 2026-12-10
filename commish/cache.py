"""A tiny file cache so reruns are cheap and the demo works offline.

Every entry is one JSON file: cache/<namespace>/<hash of key>.json
"""
import hashlib
import json
import time

from . import config


def _path(namespace, key):
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]
    return config.CACHE_DIR / namespace / f"{digest}.json"


def load(namespace, key, max_age_hours=None):
    """Return the cached data, or None if missing or older than max_age_hours."""
    path = _path(namespace, key)
    if not path.exists():
        return None
    entry = json.loads(path.read_text(encoding="utf-8"))
    if max_age_hours is not None and time.time() - entry["saved_at"] > max_age_hours * 3600:
        return None
    return entry["data"]


def save(namespace, key, data):
    path = _path(namespace, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {"key": key, "saved_at": time.time(), "data": data}
    path.write_text(json.dumps(entry), encoding="utf-8")
