"""Shared ingestion plumbing: on-disk HTTP cache and simple rate limiting."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import requests


class CachedHttp:
    """GET JSON with an on-disk cache (TTL) and a minimum interval between live calls."""

    def __init__(self, cache_dir: Path, ttl_seconds: int = 6 * 3600, min_interval: float = 0.6):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ttl = ttl_seconds
        self.min_interval = min_interval
        self._last = 0.0
        self.session = requests.Session()

    def get_json(self, url: str, params: dict, redact: tuple[str, ...] = ("api_key",)) -> dict:
        public = {k: v for k, v in sorted(params.items()) if k not in redact}
        key = hashlib.sha256((url + json.dumps(public)).encode()).hexdigest()[:32]
        path = self.cache_dir / f"{key}.json"
        if path.exists() and time.time() - path.stat().st_mtime < self.ttl:
            return json.loads(path.read_text())
        wait = self.min_interval - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        for attempt in range(4):
            r = self.session.get(url, params=params, timeout=30)
            self._last = time.time()
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 ** attempt * 2)
                continue
            r.raise_for_status()
            data = r.json()
            path.write_text(json.dumps(data))
            return data
        r.raise_for_status()
        return {}
