import re
import sqlite3
from dataclasses import dataclass

_UNSAFE_PATTERN = re.compile(
    r'\b(DROP|DELETE|UPDATE|INSERT|ALTER|CREATE|ATTACH|DETACH|PRAGMA)\b',
    re.IGNORECASE,
)

_COMMENT_INLINE = re.compile(r'--[^\n]*')
_COMMENT_BLOCK = re.compile(r'/\*.*?\*/', re.DOTALL)


@dataclass
class ValidationResult:
    ok: bool
    error: str | None


def _strip_comments(sql: str) -> str:
    sql = _COMMENT_BLOCK.sub('', sql)
    sql = _COMMENT_INLINE.sub('', sql)
    return sql


def validate(sql: str, db_path: str) -> ValidationResult:
    stripped = _strip_comments(sql).strip()

    if _UNSAFE_PATTERN.search(stripped):
        return ValidationResult(ok=False, error="Only SELECT queries are permitted.")

    if not re.match(r'^(SELECT|WITH)\b', stripped, re.IGNORECASE):
        return ValidationResult(ok=False, error="Query must be a SELECT statement.")

    try:
        conn = sqlite3.connect(db_path)
        conn.execute("EXPLAIN QUERY PLAN " + sql)
        conn.close()
        return ValidationResult(ok=True, error=None)
    except sqlite3.OperationalError as e:
        return ValidationResult(ok=False, error=str(e))
