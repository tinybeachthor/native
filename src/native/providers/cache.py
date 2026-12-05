"""Content-addressed response cache — the source of the system's determinism.

The key is ``sha256(provider name + canonical JSON of the request payload)``, plus a
sample number for the extra draws of benchmark stability runs. A hit
returns the stored response verbatim, so the same request yields the same translation
forever, regardless of model sampling. Only successful responses are stored.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from native.providers.base import Prompt, Provider, ProviderResult

_SCHEMA = """
CREATE TABLE IF NOT EXISTS responses (
    key           TEXT PRIMARY KEY,
    created_at    TEXT NOT NULL,
    provider      TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    model_served  TEXT NOT NULL,
    stop_reason   TEXT NOT NULL,
    payload_json  TEXT NOT NULL,
    response_text TEXT NOT NULL,
    usage_json    TEXT NOT NULL
)
"""


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def cache_key(provider_name: str, payload: dict[str, Any], sample: int = 1) -> str:
    """``sample`` > 1 names another independent draw for the same request (benchmark
    stability runs); sample 1 is the normal key."""
    digest = hashlib.sha256()
    digest.update(provider_name.encode())
    digest.update(b"\0")
    digest.update(canonical_json(payload).encode())
    if sample != 1:
        digest.update(f"\0sample={sample}".encode())
    return digest.hexdigest()


class ResponseCache:
    def __init__(self, path: str | Path = ":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock, self._conn:
            self._conn.execute(_SCHEMA)

    def get(self, key: str) -> ProviderResult | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT response_text, model_served, stop_reason, usage_json "
                "FROM responses WHERE key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        text, model, stop_reason, usage = row
        return ProviderResult(text, model, stop_reason, json.loads(usage), cached=True)

    def put(
        self,
        key: str,
        provider: str,
        prompt_version: str,
        payload: dict[str, Any],
        result: ProviderResult,
    ) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO responses VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    key,
                    datetime.now(UTC).isoformat(timespec="seconds"),
                    provider,
                    prompt_version,
                    result.model,
                    result.stop_reason,
                    canonical_json(payload),
                    result.text,
                    canonical_json(result.usage),
                ),
            )

    def __len__(self) -> int:
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM responses").fetchone()[0]

    def close(self) -> None:
        self._conn.close()


class CachedProvider:
    """Wraps a provider; every call goes through the cache."""

    def __init__(
        self, provider: Provider, cache: ResponseCache, *, offline: bool = False, sample: int = 1
    ):
        if sample < 1:
            raise ValueError("sample must be at least 1")
        self.provider = provider
        self.cache = cache
        self.offline = offline
        """When True, a cache miss raises instead of calling the provider."""
        self.sample = sample
        """Which independent draw to read and store; 1 is the normal cache entry."""

    @property
    def name(self) -> str:
        return self.provider.name

    def key(self, prompt: Prompt) -> str:
        return cache_key(self.provider.name, self.provider.payload(prompt), self.sample)

    def complete(self, prompt: Prompt) -> ProviderResult:
        payload = self.provider.payload(prompt)
        key = cache_key(self.provider.name, payload, self.sample)
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        if self.offline:
            raise CacheMissError(key)
        result = self.provider.execute(payload)
        self.cache.put(key, self.provider.name, prompt.version, payload, result)
        return result


class CacheMissError(LookupError):
    def __init__(self, key: str):
        super().__init__(f"No cached response for key {key[:12]}… and offline mode is on")
        self.key = key
