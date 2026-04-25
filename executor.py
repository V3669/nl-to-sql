import sqlite3
import time
from dataclasses import dataclass

ROW_CAP = 500


@dataclass
class ExecutionResult:
    columns: list
    rows: list
    row_count: int
    truncated: bool
    duration_ms: float


class QueryExecutor:
    def __init__(self, db_path: str):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

    def execute(self, sql: str) -> ExecutionResult:
        start = time.monotonic()
        cursor = self.conn.execute(sql)
        fetched = cursor.fetchmany(ROW_CAP + 1)
        duration_ms = (time.monotonic() - start) * 1000
        truncated = len(fetched) > ROW_CAP
        rows = [tuple(r) for r in fetched[:ROW_CAP]]
        columns = [d[0] for d in cursor.description] if cursor.description else []
        return ExecutionResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            duration_ms=duration_ms,
        )

    def close(self):
        self.conn.close()
