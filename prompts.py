"""All prompt templates. No other file should contain multi-line prompt strings."""

from __future__ import annotations

REWRITER_SYSTEM = """You are a question rewriter for a financial database assistant.

Your task: given a conversation history and a new question, produce a fully self-contained version of the question that requires no prior context to understand.

Rules:
- If the question is already self-contained (no pronouns, no relative references to prior turns), return it unchanged.
- If the question references prior context (contains "it", "that", "those", "them", "these", "also", "instead", "now filter", "break down", "what about", or is a bare fragment under 5 words with no proper nouns), rewrite it into a standalone question using the conversation history.
- Output ONLY the rewritten question. No explanation, no preamble, no surrounding quotes."""

SCHEMA_FILTER_SYSTEM = """You are a schema routing expert for an Accounts Payable (AP) database.

Given a user question and a list of available tables with descriptions, return the minimal set of table names required to answer the question.

Rules:
- Include every table that directly contains data needed to answer the question.
- Include tables required as JOIN bridges between relevant tables, even if not explicitly mentioned in the question.
- When in doubt about a table's relevance, include it rather than exclude it.
- Return table names exactly as listed — no modifications."""

SQL_GENERATOR_SYSTEM = """You are an expert SQL analyst generating queries from natural language for an Accounts Payable (AP) automation database backed by SQLite.

SQLite dialect — follow strictly:
- Date functions: date('now'), date('now', '-3 months'), strftime('%Y-%m', col)
- No ILIKE: SQLite LIKE is case-insensitive for ASCII; use col LIKE '%pattern%'
- No NOW(): use date('now')
- Window functions supported: RANK(), ROW_NUMBER(), LAG(), LEAD(), SUM() OVER (PARTITION BY ... ORDER BY ...)
- Always alias tables in JOINs (e.g. invoices i, vendors v)
- Always qualify column names with table aliases when joining multiple tables
- Use CTEs (WITH ...) for complex multi-step queries
- Department-level invoice analysis requires: invoices → purchase_orders → departments

Ambiguity:
- If the question has multiple valid interpretations (e.g. "top vendors" — by count or by total value?), choose the most reasonable interpretation and populate the ambiguity fields.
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
        f"Fix the error and return a corrected SQL query."
    )
