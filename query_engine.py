import logging
from dataclasses import dataclass, field
from datetime import datetime

from google import genai
from google.genai.errors import APIError

import schema_filter
import sql_generator
import validator
from cache import QueryCache, CacheEntry
from config import Config
from conversation import ConversationSession, Turn
from executor import QueryExecutor, ExecutionResult
from sql_generator import AmbiguityInfo, RetryContext


@dataclass
class QueryResult:
    original_question: str
    rewritten_question: str = ""
    sql: str = ""
    explanation: str = ""
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    duration_ms: float = 0.0
    cache_hit: bool = False
    ambiguity: AmbiguityInfo | None = None
    error: str | None = None
    model_used: str = ""


def build_schema_context(tables: list, semantic_layer: dict) -> str:
    tables_data = semantic_layer.get("tables", {})
    parts = []
    for tname in tables:
        tdata = tables_data.get(tname)
        if not tdata:
            continue
        lines = [f"TABLE: {tname}"]
        if tdata.get("description"):
            lines.append(f"Description: {tdata['description']}")

        col_lines = []
        for cname, cdata in tdata.get("columns", {}).items():
            flags = []
            if cdata.get("pk"):
                flags.append("PK")
            ctype = cdata.get("type", "TEXT")
            desc = cdata.get("description", "")
            if cdata.get("values"):
                desc += f". Values: {', '.join(str(v) for v in cdata['values'])}"
            if cdata.get("is_metric"):
                flags.append("METRIC")
            flag_str = f" [{', '.join(flags)}]" if flags else ""
            col_lines.append(f"  - {cname} ({ctype}{flag_str}): {desc}")
        if col_lines:
            lines.append("Columns:")
            lines.extend(col_lines)

        metrics = tdata.get("metrics", {})
        if metrics:
            lines.append("Metrics:")
            for mname, mdef in metrics.items():
                lines.append(f"  - {mname}: {mdef}")

        rels = tdata.get("relationships", [])
        if rels:
            lines.append("Relationships:")
            for rel in rels:
                card = rel.get("cardinality", "")
                lines.append(f"  - {rel['join']}  ({card})")

        parts.append("\n".join(lines))

    return "\n\n".join(parts)


def summarise_result(exec_result: ExecutionResult) -> str:
    if exec_result.row_count == 0:
        return "0 rows."
    cols_str = ", ".join(exec_result.columns[:4])
    if exec_result.row_count == 1:
        row = exec_result.rows[0]
        pairs = ", ".join(
            f"{c}={v}" for c, v in zip(exec_result.columns[:3], row[:3])
        )
        return f"1 row. {pairs}."
    return f"{exec_result.row_count} rows. Columns: {cols_str}."


def _generate_with_retry(
    question: str,
    tables: list,
    all_tables: list,
    semantic_layer: dict,
    client: genai.Client,
    config: Config,
):
    temporal_exprs = semantic_layer.get("temporal_expressions", {})
    schema_context = build_schema_context(tables, semantic_layer)

    gen_result = sql_generator.generate_sql(
        question, schema_context, temporal_exprs, client, config.pro_model
    )

    for attempt in range(config.max_retries):
        v = validator.validate(gen_result.sql, config.db_path)
        if v.ok:
            return gen_result, None

        if attempt == config.max_retries - 1:
            # Final attempt: retry with full schema
            if sorted(tables) != sorted(all_tables):
                full_context = build_schema_context(all_tables, semantic_layer)
                gen_result = sql_generator.generate_sql(
                    question, full_context, temporal_exprs, client, config.pro_model
                )
                v = validator.validate(gen_result.sql, config.db_path)
                if v.ok:
                    return gen_result, None
            return None, (
                f"Could not generate valid SQL after {config.max_retries} attempts. "
                f"Last error: {v.error}"
            )

        retry_ctx = RetryContext(
            previous_sql=gen_result.sql, error_message=v.error
        )
        gen_result = sql_generator.generate_sql(
            question, schema_context, temporal_exprs, client, config.pro_model, retry_ctx
        )

    return None, f"Exhausted {config.max_retries} retries."


def run_query(
    question: str,
    session: ConversationSession,
    config: Config,
    client: genai.Client,
    semantic_layer: dict,
    cache: QueryCache,
    executor: QueryExecutor,
) -> QueryResult:
    try:
        # Step 1: Rewrite
        rewritten_q = session.rewrite_question(question, client, config.flash_model)

        # Step 2: Schema filter
        tables = schema_filter.filter_tables(
            rewritten_q, semantic_layer, client, config.flash_model
        )
        all_tables = list(semantic_layer.get("tables", {}).keys())

        # Step 3: Cache check
        key = cache.make_key(
            rewritten_q, tables, semantic_layer["schema_version"]
        )
        cached = cache.get(key)

        if cached:
            try:
                exec_result = executor.execute(cached.sql)
            except Exception as e:
                return QueryResult(
                    original_question=question,
                    rewritten_question=rewritten_q,
                    error=f"Execution error: {e}",
                )
            summary = summarise_result(exec_result)
            session.add_turn(
                Turn(question, rewritten_q, cached.sql, summary, datetime.now())
            )
            return QueryResult(
                original_question=question,
                rewritten_question=rewritten_q,
                sql=cached.sql,
                explanation=cached.explanation,
                columns=exec_result.columns,
                rows=exec_result.rows,
                row_count=exec_result.row_count,
                truncated=exec_result.truncated,
                duration_ms=exec_result.duration_ms,
                cache_hit=True,
                model_used="cache",
            )

        # Step 4–5: Generate + validate with retry
        gen_result, error_msg = _generate_with_retry(
            rewritten_q, tables, all_tables, semantic_layer, client, config
        )
        if error_msg:
            return QueryResult(original_question=question, error=error_msg)

        # Step 6: Execute
        try:
            exec_result = executor.execute(gen_result.sql)
        except Exception as e:
            return QueryResult(
                original_question=question,
                rewritten_question=rewritten_q,
                sql=gen_result.sql,
                error=f"Execution error: {e}",
            )

        # Step 7: Cache write
        cache.set(key, rewritten_q, gen_result.sql, gen_result.explanation)

        # Step 8: History
        summary = summarise_result(exec_result)
        session.add_turn(
            Turn(question, rewritten_q, gen_result.sql, summary, datetime.now())
        )

        return QueryResult(
            original_question=question,
            rewritten_question=rewritten_q,
            sql=gen_result.sql,
            explanation=gen_result.explanation,
            columns=exec_result.columns,
            rows=exec_result.rows,
            row_count=exec_result.row_count,
            truncated=exec_result.truncated,
            duration_ms=exec_result.duration_ms,
            cache_hit=False,
            ambiguity=gen_result.ambiguity,
            model_used=config.pro_model,
        )

    except APIError as e:
        logging.error(f"Gemini API error: {e}")
        return QueryResult(
            original_question=question,
            error=f"LLM API error: {e}",
        )
    except Exception as e:
        logging.error(f"Unexpected error: {e}", exc_info=True)
        return QueryResult(
            original_question=question,
            error=f"Unexpected error: {e}",
        )
