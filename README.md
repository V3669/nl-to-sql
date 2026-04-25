# Cashflo NLP-to-SQL Query Engine

A conversational NLP-to-SQL engine for the Cashflo AP automation database. Ask questions in plain English, get live SQL results with explanations.

---

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file (only one required var — service account is auto-discovered):

```bash
GOOGLE_CLOUD_PROJECT=gl-predictor
```

> **Service account**: `service-account.json` must be present in the project root. `config.py` auto-discovers it — no `GOOGLE_APPLICATION_CREDENTIALS` var needed unless you want to override the path.

Create the SQLite database (one time):

```bash
sqlite3 cashflo_sample.db < cashflo_sample.sql
```

---

## Run

```bash
.venv/bin/python main.py
```

Type questions in plain English. `exit` or Ctrl+C to quit.

---

## Architecture

```
User question
    ↓
[1] Question Rewriter    gemini-2.5-flash  (skipped turn 1 / self-contained)
    ↓ standalone rewritten question
[2] Schema Filter        keyword match → flash LLM fallback if no match
    ↓ list of relevant table names
[3] Cache Check          hash(rewritten_q + sorted_tables + schema_version)
    ↓ HIT: return cached {sql, explanation}, re-execute SQL for live data
[4] SQL Generator        gemini-2.5-pro → {sql, explanation, ambiguity}
    ↓
[5] Validator + Retry    EXPLAIN QUERY PLAN + safety checks. Up to 3 retries.
                         Final retry uses full schema before giving up.
    ↓ validated sql
[6] Executor             sqlite3 — always live. Result rows never cached.
    ↓ {columns, rows, row_count, truncated, duration_ms}
[7] Cache Write          store {sql, explanation} keyed by hash
[8] Response Composer    boxed terminal output
[9] History Update       compact turn summary added to ConversationSession
```

---

## Files

| File | Purpose |
|------|---------|
| `main.py` | CLI REPL entrypoint, output formatting |
| `config.py` | Env loading, client init, semantic layer loader |
| `query_engine.py` | Orchestrates all pipeline stages |
| `conversation.py` | Multi-turn history + question rewriter |
| `schema_filter.py` | Picks relevant tables (keyword match → LLM fallback) |
| `sql_generator.py` | SQL generation via gemini-2.5-pro, structured output |
| `validator.py` | Safety checks + EXPLAIN QUERY PLAN |
| `executor.py` | SQLite query execution, ROW_CAP=500 |
| `cache.py` | SQLite-backed SQL+explanation cache |
| `prompts.py` | All prompt templates |
| `schema_discovery.py` | One-time script: introspects DB → base_schema.yaml |
| `semantic_layer.yaml` | Hand-enriched schema: descriptions, synonyms, metrics, relationships |

---

## Task Requirements Checklist

### Core
- [x] Semantic layer YAML for all 12 tables with descriptions, synonyms, column metadata, metric definitions, business rules, temporal expressions
- [x] NLP-to-SQL engine using `google-genai` SDK + Vertex AI
- [x] SQL generation with `gemini-2.5-pro` (structured output via `response_schema`)
- [x] Plain-English explanation of every query
- [x] Live SQL execution against `cashflo_sample.db`

### Bonus
- [x] **Multi-turn conversation**: Question rewriter resolves pronouns/references using prior turns. Flash model (cheap), skipped when question is self-contained.
- [x] **SQL caching**: Cache keyed by `hash(rewritten_q + sorted_tables + schema_version)`. SQL cached, result rows never cached (always live data). Schema version auto-invalidates on YAML edit.
- [x] **Ambiguity detection**: `gemini-2.5-pro` populates `ambiguity.assumption` + `ambiguity.alternatives` for interpretable questions. Displayed before results.
- [x] **Retry on error**: Up to 3 attempts. Re-prompts with failed SQL + error. Final attempt expands to full schema.
- [x] **Safety validation**: Blocks DROP, DELETE, UPDATE, INSERT, ALTER, CREATE, ATTACH, DETACH, PRAGMA. Requires SELECT/WITH.
- [x] **Truncation warning**: Results capped at 500 rows with visual warning.
- [x] **Temporal expressions**: Natural language date patterns in semantic layer (`last month`, `YTD`, `last 30 days`, etc.).

---

## Example Queries

```
What is the total outstanding invoice amount?
Show me the top 5 vendors by total invoice value
Which vendors are on the watchlist?
List all overdue invoices
What is the total payment amount by payment mode?
What is the total PO value by department?
Which vendors have an A rating?
List invoices with deviations from their POs
What are the approval thresholds?
Show me partial GRNs with vendor names
```

Multi-turn:
```
You: What is the total outstanding amount by department?
You: Break that down by vendor                          ← auto-resolved to context
You: Now only show those with status approved           ← auto-resolved again
```
