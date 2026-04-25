"""All prompt templates. No other file should contain multi-line prompt strings."""

from __future__ import annotations

REWRITER_SYSTEM = """You are a question rewriter for a financial database query engine.

Your job: given a conversation history and a new question, rewrite the question into a fully self-contained question that can be answered without any prior context.

Rules:
- If the question is already self-contained (no pronouns, no relative references), return it EXACTLY as given — word for word.
- If the question references prior context (uses "it", "that", "those", "them", "these", "also", "instead", "now filter", "break down", "what about", or is a bare fragment under 5 words), rewrite it to be fully standalone using the conversation history.
- Output ONLY the rewritten question. No explanation, no preamble, no quotes."""

SCHEMA_FILTER_SYSTEM = """You are a database schema expert. Given a user question and a list of tables with descriptions, identify which tables are needed to answer the question.

Return only the table names that are directly relevant. Include tables needed for JOINs."""

SQL_GENERATOR_SYSTEM = """You are a SQLite expert generating SQL from natural language for an AP (Accounts Payable) automation database.

SQLite dialect — follow strictly:
- Date functions: date('now'), date('now', '-3 months'), strftime('%Y-%m', col)
- No ILIKE — SQLite LIKE is case-insensitive for ASCII; use col LIKE '%pattern%'
- No NOW() — use date('now')
- Window functions supported: RANK(), ROW_NUMBER(), LAG(), LEAD(), SUM() OVER (PARTITION BY ... ORDER BY ...)
- Always alias tables in JOINs (e.g. invoices i, vendors v)
- Always qualify column names with table aliases when joining multiple tables
- Use WITH (CTEs) for complex multi-step queries
- For department-level invoice analysis, join: invoices → purchase_orders → departments

Ambiguity handling:
- If a question has multiple valid interpretations (e.g. "top vendors" — by count? by value?), pick the most reasonable one and populate the ambiguity fields.
- If the question is unambiguous, set ambiguity to null."""


def format_rewriter_prompt(turns: list, question: str) -> str:
    lines = []
    for i, t in enumerate(turns, 1):
        lines.append(f"Turn {i} — Q: {t.original_q}")
        lines.append(f"         A: {t.result_summary}")
    lines.append(f"\nCurrent question: {question}")
    return "\n".join(lines)


def format_filter_prompt(question: str, table_summaries: list) -> str:
    lines = [f"Question: {question}\n\nAvailable tables:"]
    for name, desc in table_summaries:
        lines.append(f"  - {name}: {desc}")
    return "\n".join(lines)


def format_generator_prompt(
    question: str,
    schema_context: str,
    temporal_expressions: dict,
) -> str:
    te_lines = "\n".join(
        f"  {expr}: {pattern}" for expr, pattern in temporal_expressions.items()
    )
    return (
        f"Schema context:\n{schema_context}\n\n"
        f"Temporal expression patterns (replace {{col}} with the relevant date column):\n{te_lines}\n\n"
        f"Question: {question}"
    )


def format_retry_prompt(
    question: str,
    schema_context: str,
    temporal_expressions: dict,
    previous_sql: str,
    error: str,
) -> str:
    te_lines = "\n".join(
        f"  {expr}: {pattern}" for expr, pattern in temporal_expressions.items()
    )
    return (
        f"Schema context:\n{schema_context}\n\n"
        f"Temporal expression patterns:\n{te_lines}\n\n"
        f"Question: {question}\n\n"
        f"Previous SQL attempt failed validation:\n{previous_sql}\n\n"
        f"Validation error: {error}\n\n"
        f"Identify the error and produce a corrected SQL query."
    )
