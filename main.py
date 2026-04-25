import re
import sys

from cache import QueryCache
from config import load_config, make_client, load_semantic_layer
from conversation import ConversationSession
from executor import QueryExecutor
from query_engine import run_query, QueryResult


_SQL_BREAK = re.compile(
    r' (?=\b(?:FROM|(?:LEFT|RIGHT|INNER|OUTER|CROSS)\s+JOIN|JOIN|WHERE|'
    r'GROUP\s+BY|ORDER\s+BY|HAVING|LIMIT|OFFSET|UNION\s+ALL|UNION)\b)',
    re.IGNORECASE,
)


def _pretty_sql(sql: str) -> list:
    """Break single-line SQL at major clause keywords for readable display."""
    if "\n" in sql.strip():
        return [l.rstrip() for l in sql.splitlines() if l.strip()]
    broken = _SQL_BREAK.sub("\n", sql.strip())
    return [l.strip() for l in broken.splitlines() if l.strip()]


def _box_width() -> int:
    try:
        import shutil
        return min(shutil.get_terminal_size().columns - 2, 100)
    except Exception:
        return 80


def _fmt_row(items: list, widths: list) -> str:
    parts = []
    for i, (item, w) in enumerate(zip(items, widths)):
        s = str(item) if item is not None else "NULL"
        parts.append(s[:w].ljust(w))
    return " │ ".join(parts)


def print_result(result: QueryResult) -> None:
    w = _box_width()
    bar = "─" * w
    top = "┌" + bar + "┐"
    mid = "├" + bar + "┤"
    bot = "└" + bar + "┘"

    inner = w - 1  # usable chars between "│ " prefix and "│" suffix

    def line(text: str = "") -> str:
        if len(text) <= inner:
            return "│ " + text.ljust(inner) + "│"
        out = []
        while text:
            chunk, text = text[:inner], text[inner:]
            out.append("│ " + chunk.ljust(inner) + "│")
        return "\n".join(out)

    print(top)
    print(line(f"Question  : {result.original_question}"))
    if result.rewritten_question and result.rewritten_question != result.original_question:
        print(line(f"Rewritten : {result.rewritten_question}"))

    if result.error:
        print(mid)
        print(line(f"✗ {result.error}"))
        print(bot)
        return

    print(mid)
    print(line("SQL"))
    for sql_line in _pretty_sql(result.sql):
        print(line(f"  {sql_line}"))

    # Ambiguity block
    if result.ambiguity:
        print(mid)
        print(line(f"⚠ Assumption: {result.ambiguity.assumption}"))
        if result.ambiguity.alternatives:
            alts = " · ".join(result.ambiguity.alternatives)
            print(line(f"  Alternatives: {alts}"))

    print(mid)
    label = f"Results ({result.row_count} row{'s' if result.row_count != 1 else ''})"
    print(line(label))

    if result.columns:
        # Calculate column widths
        col_widths = [max(len(str(c)), 8) for c in result.columns]
        for row in result.rows:
            for i, val in enumerate(row):
                col_widths[i] = min(max(col_widths[i], len(str(val) if val is not None else "NULL")), 25)

        header = _fmt_row(result.columns, col_widths)
        print(line(header))
        print(line("─" * len(header)))
        for row in result.rows[:20]:
            print(line(_fmt_row(list(row), col_widths)))
        if result.row_count > 20:
            print(line(f"  ... and {result.row_count - 20} more rows"))

    if result.truncated:
        print(mid)
        print(line("⚠ Results truncated to 500 rows. Refine your question to narrow results."))

    print(mid)
    print(line("Explanation"))
    for exp_line in result.explanation.splitlines():
        print(line(f"  {exp_line}"))

    print(mid)
    cache_label = "HIT" if result.cache_hit else "MISS"
    model_label = result.model_used or "unknown"
    footer = f"[cache: {cache_label} | {model_label} | {result.duration_ms:.0f}ms]"
    print(line(footer))
    print(bot)


def main():
    config = load_config()
    client = make_client(config)
    semantic_layer = load_semantic_layer(config.semantic_layer_path)
    cache = QueryCache(config.cache_db_path)
    executor = QueryExecutor(config.db_path)
    session = ConversationSession(config.max_history_turns)

    print("Cashflo Query Engine — ask questions in plain English.")
    print("Type 'exit' or Ctrl+C to quit.\n")

    try:
        while True:
            try:
                question = input("You: ").strip()
            except EOFError:
                break
            if not question:
                continue
            if question.lower() in ("exit", "quit", "bye"):
                break

            result = run_query(
                question, session, config, client, semantic_layer, cache, executor
            )
            print_result(result)
            print()
    except KeyboardInterrupt:
        pass
    finally:
        executor.close()
        print("\nBye.")


if __name__ == "__main__":
    main()
