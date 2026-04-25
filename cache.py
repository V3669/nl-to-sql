import hashlib
import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone

_DDL = """
CREATE TABLE IF NOT EXISTS query_cache (
    key          TEXT PRIMARY KEY,
    question     TEXT,
    sql          TEXT,
    explanation  TEXT,
    hit_count    INTEGER DEFAULT 0,
    created_at   TEXT,
    last_hit     TEXT
)
"""


@dataclass
class CacheEntry:
    sql: str
    explanation: str
    hit_count: int


class QueryCache:
    def __init__(self, cache_db_path: str):
        self.disabled = False
        try:
            self.conn = sqlite3.connect(cache_db_path, check_same_thread=False)
            self.conn.execute(_DDL)
            self.conn.commit()
        except sqlite3.Error as e:
            logging.warning(f"Cache unavailable: {e}. Continuing without cache.")
            self.disabled = True

    def make_key(self, rewritten_question: str, tables: list, schema_version: str) -> str:
        payload = json.dumps(
            {
                "q": rewritten_question.lower().strip(),
                "tables": sorted(tables),
                "schema_version": schema_version,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()

    def get(self, key: str) -> CacheEntry | None:
        if self.disabled:
            return None
        row = self.conn.execute(
            "SELECT sql, explanation, hit_count FROM query_cache WHERE key = ?", (key,)
        ).fetchone()
        if not row:
            return None
        self.conn.execute(
            "UPDATE query_cache SET hit_count = hit_count + 1, last_hit = ? WHERE key = ?",
            (datetime.now(timezone.utc).isoformat(), key),
        )
        self.conn.commit()
        return CacheEntry(sql=row[0], explanation=row[1], hit_count=row[2])

    def set(self, key: str, question: str, sql: str, explanation: str) -> None:
        if self.disabled:
            return
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            "INSERT OR REPLACE INTO query_cache VALUES (?, ?, ?, ?, 0, ?, ?)",
            (key, question, sql, explanation, now, now),
        )
        self.conn.commit()
