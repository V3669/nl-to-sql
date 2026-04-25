"""
One-time script: introspects cashflo_sample.db and writes base_schema.yaml.
Run: python schema_discovery.py --db cashflo_sample.db --out base_schema.yaml
"""

import argparse
import sqlite3
import yaml
from pathlib import Path


def discover(db_path: str) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    tables_info = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()

    schema = {"tables": {}}

    for row in tables_info:
        table = row["name"]
        columns = {}

        # Column info
        col_rows = conn.execute(f"PRAGMA table_info('{table}')").fetchall()
        for c in col_rows:
            col_meta = {
                "type": c["type"] or "TEXT",
                "nullable": not c["notnull"],
                "pk": bool(c["pk"]),
                "description": "",
            }
            # Sample values for enum detection
            try:
                sample_rows = conn.execute(
                    f"SELECT DISTINCT \"{c['name']}\" FROM \"{table}\" "
                    f"WHERE \"{c['name']}\" IS NOT NULL LIMIT 5"
                ).fetchall()
                samples = [r[0] for r in sample_rows]
                if samples:
                    col_meta["sample_values"] = samples
            except Exception:
                pass
            columns[c["name"]] = col_meta

        # FK references
        fk_rows = conn.execute(f"PRAGMA foreign_key_list('{table}')").fetchall()
        relationships = []
        for fk in fk_rows:
            relationships.append({
                "from_col": fk["from"],
                "to": fk["table"],
                "to_col": fk["to"],
            })

        # Row count
        count = conn.execute(f"SELECT COUNT(*) FROM \"{table}\"").fetchone()[0]

        schema["tables"][table] = {
            "description": "",
            "synonyms": [],
            "row_count": count,
            "columns": columns,
            "relationships": relationships,
            "metrics": {},
        }

    conn.close()
    return schema


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="cashflo_sample.db")
    parser.add_argument("--out", default="base_schema.yaml")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    schema = discover(str(db_path))

    with open(args.out, "w") as f:
        yaml.dump(schema, f, default_flow_style=False, allow_unicode=True, sort_keys=True)

    print(f"Written {args.out} — {len(schema['tables'])} tables discovered.")


if __name__ == "__main__":
    main()
