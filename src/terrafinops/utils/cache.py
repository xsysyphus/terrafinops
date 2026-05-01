"""SQLite-based cache for pricing data and analysis results."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

DEFAULT_CACHE_PATH = Path.home() / ".terrafinops" / "cache.db"
DEFAULT_TTL_SECONDS = 86400  # 24 hours


class PricingCache:
    """SQLite-backed cache for cloud pricing data."""

    def __init__(
        self,
        db_path: Path = DEFAULT_CACHE_PATH,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
    ) -> None:
        self.db_path = db_path
        self.ttl_seconds = ttl_seconds
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _conn(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS cache (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    ttl_seconds INTEGER NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_cache_key ON cache(key)")

    def _make_key(self, namespace: str, params: dict[str, Any]) -> str:
        raw = f"{namespace}:{json.dumps(params, sort_keys=True)}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def get(self, namespace: str, params: dict[str, Any]) -> Any | None:
        """Retrieve cached value, returning None if missing or expired."""
        key = self._make_key(namespace, params)
        with self._conn() as conn:
            row = conn.execute(
                "SELECT value, created_at, ttl_seconds FROM cache WHERE key = ?", (key,)
            ).fetchone()

        if row is None:
            return None

        age = time.time() - row["created_at"]
        if age > row["ttl_seconds"]:
            self.delete(namespace, params)
            logger.debug(
                "cache_expired", namespace=namespace, age_hours=round(age / 3600, 1)
            )
            return None

        logger.debug("cache_hit", namespace=namespace)
        return json.loads(row["value"])

    def set(
        self,
        namespace: str,
        params: dict[str, Any],
        value: Any,
        ttl_seconds: int | None = None,
    ) -> None:
        """Store a value in the cache."""
        key = self._make_key(namespace, params)
        ttl = ttl_seconds or self.ttl_seconds
        with self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO cache (key, value, created_at, ttl_seconds) VALUES (?, ?, ?, ?)",
                (key, json.dumps(value), int(time.time()), ttl),
            )
        logger.debug("cache_set", namespace=namespace, ttl_hours=round(ttl / 3600, 1))

    def delete(self, namespace: str, params: dict[str, Any]) -> None:
        key = self._make_key(namespace, params)
        with self._conn() as conn:
            conn.execute("DELETE FROM cache WHERE key = ?", (key,))

    def clear_expired(self) -> int:
        """Remove all expired entries. Returns count deleted."""
        now = int(time.time())
        with self._conn() as conn:
            cursor = conn.execute(
                "DELETE FROM cache WHERE (? - created_at) > ttl_seconds", (now,)
            )
            deleted = cursor.rowcount
        if deleted:
            logger.info("cache_cleanup", deleted_entries=deleted)
        return deleted

    def stats(self) -> dict[str, Any]:
        with self._conn() as conn:
            total = conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
            now = int(time.time())
            expired = conn.execute(
                "SELECT COUNT(*) FROM cache WHERE (? - created_at) > ttl_seconds",
                (now,),
            ).fetchone()[0]
        return {
            "total_entries": total,
            "expired_entries": expired,
            "db_path": str(self.db_path),
        }
