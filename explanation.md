# Cashflo NLP-to-SQL Engine — Full Explanation

## What Was Built

This is a submission for **Problem B: Semantic Layer for NLP-to-SQL Conversion** from the CashFlo AI Engineer Hiring Challenge.

The system lets a business user type a plain-English question like _"Which vendors are overdue and on the watchlist?"_ and get back:
- The generated SQL query
- Live results from the database
- A plain-English explanation of how the query was interpreted
- Ambiguity warnings when the question has multiple valid interpretations

---

## About the Database

`cashflo_sample.db` was **generated at setup time** from `cashflo_sample.sql`, which was provided by CashFlo as part of the challenge. The SQL file contains the full `CREATE TABLE` + `INSERT` statements for all 12 tables. To regenerate the database:

```bash
sqlite3 cashflo_sample.db < cashflo_sample.sql
```

The 12 tables represent a full AP (Accounts Payable) automation workflow:

```
companies ──< departments ──< purchase_orders >── vendors
                                    │
                               po_line_items >── products
                                    │
                                  grns ──< grn_line_items
                                    │
                               invoices ──< invoice_line_items
                                    │
                                payments
                                    │
                           approval_matrix  (standalone lookup)
```

---

## Requirements Coverage

### Core Requirements (TASK.md)

| Requirement | How it's met |
|-------------|-------------|
| Semantic layer configuration (YAML) | `semantic_layer.yaml` — all 12 tables, descriptions, synonyms, column metadata, enum values, metric definitions, relationships, temporal expressions, business rules |
| NLP-to-SQL engine | `query_engine.py` orchestrating all pipeline stages |
| Generated SQL queries | `sql_generator.py` using `gemini-2.5-pro` with enforced structured output |
| Query results | `executor.py` — always live SQLite execution, 500-row cap |
| Explanation of interpretation | `sql_generator.py` returns `explanation` field; shown in every response |

### Bonus Requirements

| Bonus | How it's met |
|-------|-------------|
| Multi-turn conversation | `conversation.py` — `ConversationSession` tracks history; `rewrite_question()` resolves pronouns/references using `gemini-2.5-flash` |
| SQL caching | `cache.py` — SQLite-backed; caches SQL + explanation, never rows; schema-version auto-invalidation |
| Ambiguity detection | `sql_generator.py` `response_schema` includes `ambiguity` field; displayed before results |
| Retry on SQL error | `query_engine.py` `_generate_with_retry()` — up to 3 attempts; re-prompts with failed SQL + error; final attempt uses full schema |
| Safety validation | `validator.py` — blocks DROP/DELETE/UPDATE/INSERT/ALTER/CREATE/ATTACH via regex before any DB access |
| Credential management | `config.py` — builds `google.oauth2.service_account.Credentials` in-memory from `GCP_SA_*` env vars; no JSON file required at runtime |

---

## System Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           STARTUP (main.py)                                 │
│                                                                             │
│  load_config() ──► _resolve_credentials()                                  │
│      │                  │                                                   │
│      │         ┌────────┴───────────────────┐                              │
│      │         │ Priority:                  │                              │
│      │         │  1. GCP_SA_* env vars      │ ◄── .env / secrets manager  │
│      │         │  2. GOOGLE_APPLICATION_    │                              │
│      │         │     CREDENTIALS file       │                              │
│      │         │  3. service-account.json   │                              │
│      │         │  4. ADC (gcloud/GKE)       │                              │
│      │         └────────────────────────────┘                              │
│      │                                                                      │
│      ▼                                                                      │
│  make_client() ──► genai.Client(vertexai, project, credentials)            │
│  load_semantic_layer() ──► parse YAML ──► inject schema_version hash       │
│  QueryCache() ──► open/create cache.db                                     │
│  QueryExecutor() ──► open cashflo_sample.db (connection reused)            │
│  ConversationSession() ──► empty turn history                               │
└─────────────────────────────────────────────────────────────────────────────┘
                              │
                              │  REPL loop
                              ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                    PER-QUESTION PIPELINE (query_engine.py)                  │
│                                                                             │
│                                                                             │
│  User question                                                              │
│       │                                                                     │
│       ▼                                                                     │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ [1] QUESTION REWRITER  (conversation.py)                            │   │
│  │                                                                     │   │
│  │  Turn 1 OR self-contained?  ──YES──► return unchanged  (0 LLM calls)│   │
│  │       │                                                             │   │
│  │       NO (context signals: "that", "those", "break down", etc.)    │   │
│  │       │                                                             │   │
│  │       ▼                                                             │   │
│  │  gemini-2.5-flash + last N turns ──► standalone rewritten question  │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│       │                                                                     │
│       ▼  rewritten_question                                                 │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ [2] SCHEMA FILTER  (schema_filter.py)                               │   │
│  │                                                                     │   │
│  │  Tokenise question                                                  │   │
│  │       │                                                             │   │
│  │       ▼                                                             │   │
│  │  Keyword match against:                                             │   │
│  │    · table names + synonyms   (e.g. "bill" → invoices)              │   │
│  │    · column names             (e.g. "due_date" → invoices)          │   │
│  │    · metric names             (e.g. "outstanding" → invoices)       │   │
│  │    · column descriptions                                            │   │
│  │       │                                                             │   │
│  │  Matched? ──YES──► expand to FK-neighbour tables ──► return list    │   │
│  │       │                                                             │   │
│  │       NO                                                            │   │
│  │       ▼                                                             │   │
│  │  gemini-2.5-flash fallback ──► return list                         │   │
│  │  Still empty? ──► return ALL 12 tables                              │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│       │                                                                     │
│       ▼  tables: ["invoices", "vendors", ...]                               │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ [3] CACHE CHECK  (cache.py)                                         │   │
│  │                                                                     │   │
│  │  key = sha256(rewritten_q + sorted(tables) + schema_version)        │   │
│  │       │                                                             │   │
│  │  HIT? ──YES──► return cached {sql, explanation}                     │   │
│  │                         │                                           │   │
│  │                         ▼                                           │   │
│  │                   re-execute SQL live ──► fresh rows                │   │
│  │                   (rows never cached — financial data changes)      │   │
│  │       │                                                             │   │
│  │       MISS ──► continue to [4]                                      │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│       │                                                                     │
│       ▼                                                                     │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ [4] SQL GENERATOR  (sql_generator.py)                               │   │
│  │                                                                     │   │
│  │  Build schema_context from semantic_layer for selected tables only  │   │
│  │       │                                                             │   │
│  │       ▼                                                             │   │
│  │  gemini-2.5-pro                                                     │   │
│  │    · system prompt: SQLite dialect rules, join patterns             │   │
│  │    · user prompt:   schema_context + temporal_expressions +         │   │
│  │                     question (+ failed SQL on retry)                │   │
│  │    · response_schema enforces: {sql, explanation, ambiguity}        │   │
│  │    · response_mime_type="application/json" locks output shape       │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│       │                                                                     │
│       ▼  {sql, explanation, ambiguity}                                      │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ [5] VALIDATOR + RETRY LOOP  (validator.py + query_engine.py)        │   │
│  │                                                                     │   │
│  │  for attempt in range(max_retries=3):                               │   │
│  │       │                                                             │   │
│  │       ├─ Strip SQL comments                                         │   │
│  │       ├─ Regex: DROP/DELETE/UPDATE/INSERT/ALTER/CREATE → reject     │   │
│  │       ├─ Must start with SELECT or WITH                             │   │
│  │       └─ EXPLAIN QUERY PLAN <sql> → SQLite syntax check            │   │
│  │                                                                     │   │
│  │  Valid? ──YES──► continue to [6]                                    │   │
│  │       │                                                             │   │
│  │       NO ──► re-prompt pro with {failed_sql, error_message}         │   │
│  │                                                                     │   │
│  │  attempt == max_retries-1 AND still failing?                        │   │
│  │       ──► final retry with FULL schema (all 12 tables)              │   │
│  │       ──► still failing? return QueryResult(error=...)              │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│       │                                                                     │
│       ▼  validated sql                                                      │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ [6] EXECUTOR  (executor.py)                                         │   │
│  │                                                                     │   │
│  │  sqlite3.connect (reused connection, opened once at startup)        │   │
│  │  cursor.fetchmany(501) → truncated = len > 500                      │   │
│  │  Returns: {columns, rows[:500], row_count, truncated, duration_ms}  │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│       │                                                                     │
│       ▼                                                                     │
│  [7] CACHE WRITE  →  store {sql, explanation} keyed by hash                │
│  [8] HISTORY UPDATE  →  compact summary appended to ConversationSession    │
│  [9] RESPONSE  →  print_result() draws boxed terminal output               │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## LLM Calls Per Turn

| Scenario | Flash calls | Pro calls |
|----------|------------|-----------|
| Turn 1, self-contained, cache miss | 0 | 1 |
| Follow-up, cache miss | 1 (rewriter) | 1 (generator) |
| Any turn, cache hit | 0–1 (rewriter only if needed) | 0 |
| Retry needed | 0–1 | +1 per retry |

---

## File-by-File Explanation

### `main.py` — CLI entrypoint
Wires everything together. Initialises all singletons (config, client, semantic layer, cache, executor, session) once at startup. Runs the REPL loop. `print_result()` draws the boxed terminal output: SQL (pretty-printed at clause boundaries), results table, explanation, ambiguity block, footer with cache status + model + duration.

### `config.py` — Configuration + credentials
The only file that reads `os.environ`. Two key jobs:
1. Loads `.env` and builds the `Config` dataclass
2. `_resolve_credentials()` builds a `google.oauth2.service_account.Credentials` object — in-memory from `GCP_SA_*` env vars (preferred) or from a JSON file (fallback). The credentials object is passed directly into `genai.Client`, so no `GOOGLE_APPLICATION_CREDENTIALS` env var side-effect is needed.

### `semantic_layer.yaml` — Institutional knowledge
The most important non-code file. A raw SQL schema (column names + types) gives the model almost no context. The semantic layer adds:
- `description` on every table and column in plain English
- `synonyms` so "bill", "payable", "AP document" all resolve to `invoices`
- `metrics` with pre-written SQL fragments (e.g. `total_outstanding: "SUM(grand_total) WHERE status IN ('approved', 'validated', 'received')"`) so the model doesn't guess status filters
- `relationships` with explicit join paths (critical for multi-table queries)
- `temporal_expressions` with correct SQLite `strftime()` patterns for "last month", "YTD", etc.
- `business_rules` encoding domain knowledge like `"is_watchlist = 1 = high risk vendor"`

The schema_version (sha256 of this file's content) is injected at load time and is part of every cache key — edit the YAML, all cached SQL is automatically invalidated.

### `query_engine.py` — Pipeline orchestrator
Calls every other module in sequence. Nothing else calls modules out of order. Also contains `build_schema_context()` which formats the semantic layer into a prompt-ready string for only the relevant tables, and `summarise_result()` which produces a compact summary for the conversation history.

### `conversation.py` — Multi-turn memory
`ConversationSession` holds a list of `Turn` objects (original question, rewritten question, SQL, result summary, timestamp). `rewrite_question()` uses a regex to detect context-dependency signals — if the question contains "that", "those", "break down", "what about", etc., it calls flash with the last N turns to produce a fully standalone question. Turn 1 always skips this (no history). Self-contained questions (e.g. "Show vendors from Delhi") also skip it regardless of turn number.

### `schema_filter.py` — Table selection
Prevents sending all 12 tables to the SQL generator on every query (which wastes tokens and reduces accuracy). Stage 1: tokenise the question and keyword-match against the semantic layer's table names, synonyms, column names, descriptions, and metric names. If matched, expand the set to include FK-neighbour tables (so a question about invoices automatically pulls vendors, purchase_orders). Stage 2 (fallback): if nothing matched, ask flash to pick tables. Stage 3 (last resort): return all 12 tables.

### `sql_generator.py` — SQL generation
Single `gemini-2.5-pro` call per query. Uses `response_schema` + `response_mime_type="application/json"` to enforce a strict output shape `{sql, explanation, ambiguity}` — the model cannot deviate. On retry, adds the failed SQL and error message to the prompt so the model can self-correct.

### `validator.py` — Safety + syntax check
Two-stage validation. Stage 1: regex blocks any SQL containing destructive keywords (DROP, DELETE, UPDATE, INSERT, ALTER, CREATE, ATTACH, DETACH, PRAGMA) and rejects queries that don't start with SELECT/WITH. Stage 2: runs `EXPLAIN QUERY PLAN` against the real database — SQLite validates the full syntax and checks that all referenced tables/columns exist, without executing a single row read.

### `executor.py` — Query execution
Thin wrapper around `sqlite3`. One persistent connection opened at startup (not per-query). Fetches at most 501 rows; if 501 come back, it knows there are more and sets `truncated=True`, only returning 500. Times the query.

### `cache.py` — SQL + explanation cache
SQLite database (`cache.db`) storing `{key, question, sql, explanation, hit_count, created_at, last_hit}`. Result rows are **intentionally never cached** — financial data changes continuously and stale numbers in an AP tool destroy trust. Only the generated SQL and its explanation are cached. Cache key includes the schema_version so any semantic layer edit silently invalidates old entries.

### `prompts.py` — All prompt strings
Every system prompt and prompt-formatting function lives here. No multi-line prompt strings in any other file. This makes it easy to tune prompts without touching logic code.

### `schema_discovery.py` — One-time bootstrap tool
Run once against `cashflo_sample.db` to generate `base_schema.yaml` (column types, PKs, FKs, row counts, sample values for enum detection). The output was used as the starting point for hand-enriching `semantic_layer.yaml`. Not used at runtime.

---

## Credential Flow (Detailed)

```
.env file (gitignored)
  GCP_SA_PRIVATE_KEY=-----BEGIN PRIVATE KEY-----\nMIIEv...\n-----END PRIVATE KEY-----\n
  GCP_SA_CLIENT_EMAIL=sa@project.iam.gserviceaccount.com
  ...

       │  python-dotenv reads .env at startup
       ▼

config.py  _credentials_from_env()
  private_key = os.environ["GCP_SA_PRIVATE_KEY"].replace("\\n", "\n")
  sa_info = { "type": "service_account", "private_key": private_key, ... }
  creds = service_account.Credentials.from_service_account_info(sa_info)
                                                          │
                                                          │  in-memory object
                                                          ▼
  genai.Client(vertexai=True, project=..., credentials=creds)
                                                          │
                                                          ▼
                                              Vertex AI API calls
```

The `GCP_SA_PRIVATE_KEY` stores newlines as literal `\n` (two chars: `\` + `n`) in the `.env` file because env files are single-line per variable. `config.py` unescapes them with `.replace("\\n", "\n")` before passing to the google-auth SDK.

---

## What to Include in the Shared Repository

### Include ✅

| File/Folder | Why |
|-------------|-----|
| `main.py` | CLI entrypoint |
| `config.py` | Core config + credential handling |
| `query_engine.py` | Pipeline orchestrator |
| `conversation.py` | Multi-turn conversation |
| `schema_filter.py` | Table selection |
| `sql_generator.py` | SQL generation |
| `validator.py` | Safety + syntax validation |
| `executor.py` | Query execution |
| `cache.py` | SQL caching |
| `prompts.py` | All prompt templates |
| `schema_discovery.py` | Bootstrap tool (shows methodology) |
| `semantic_layer.yaml` | **Core deliverable** — the semantic layer |
| `base_schema.yaml` | Shows the raw discovery output before enrichment |
| `cashflo_sample.sql` | Provided by CashFlo — source of truth for the DB schema |
| `cashflo_sample.db` | Generated from the SQL — included for convenience so evaluator can run immediately |
| `requirements.txt` | Python dependencies |
| `.env.example` | Shows required env var structure without secrets |
| `README.md` | Setup + usage instructions |
| `explanation.md` | This file |
| `PLAN.md` | Architecture decisions — shows thinking process |

### Exclude / Gitignore ❌

| File/Folder | Why |
|-------------|-----|
| `.env` | Contains real credentials (private key) |
| `service-account.json` | Contains private key — use env vars instead |
| `cache.db` | Auto-generated at runtime, different per machine |
| `.venv/` | Python virtual environment |
| `__pycache__/` | Python bytecode cache |
| `*.pyc` | Compiled Python files |
| `TASK.md` / `GIVEN_TASK.md` | Task descriptions — not part of submission |
| `*.docx` | Original challenge document |

---

## Quick Start (for Evaluator)

```bash
# 1. Clone / unzip
cd cashflo-query-engine

# 2. Create virtual environment
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Create .env from the example (fill in your GCP project + SA credentials)
cp .env.example .env
# Edit .env — set GOOGLE_CLOUD_PROJECT and GCP_SA_* fields

# 4. Create the database (one time)
sqlite3 cashflo_sample.db < cashflo_sample.sql

# 5. Run
python main.py
```

---

## Sample Queries to Try

```
# Single-turn
What is the total outstanding invoice amount?
Show me the top 5 vendors by total invoice value
List all overdue invoices
Which vendors are on the watchlist?
What is the total payment amount by payment mode?
What is the total PO value by department?
Which vendors have an A rating?
List invoices that have deviations from their purchase orders
What are the approval thresholds?
Show me partial GRNs with vendor names

# Multi-turn (try these in sequence)
What is the total outstanding amount?
→ Break that down by department
→ Now only show Engineering
→ Which of those are overdue?
```
