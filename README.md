# Cashflo NLP-to-SQL Query Engine

A conversational natural-language-to-SQL engine built for the **Cashflo AP Automation** database. Type a plain-English question — get back live SQL results, a plain-English explanation of how the query was interpreted, and ambiguity warnings when the question has multiple valid readings.

Built as a submission for **Problem B: Semantic Layer for NLP-to-SQL Conversion** from the Cashflo AI Engineer Hiring Challenge.

---

## What It Does

```
You: Which vendors are overdue and on the watchlist?

┌──────────────────────────────────────────────────────────────────────┐
│ Question  : Which vendors are overdue and on the watchlist?          │
├──────────────────────────────────────────────────────────────────────┤
│ SQL                                                                   │
│   SELECT DISTINCT v.vendor_name, v.vendor_code, v.is_watchlist       │
│   FROM invoices i                                                     │
│   JOIN vendors v ON i.vendor_id = v.vendor_id                        │
│   WHERE i.due_date < date('now')                                      │
│     AND i.status NOT IN ('paid', 'cancelled')                        │
│     AND v.is_watchlist = 1                                            │
├──────────────────────────────────────────────────────────────────────┤
│ Results (3 rows)                                                      │
│  vendor_name          │ vendor_code │ is_watchlist                   │
│  ─────────────────── ...                                             │
├──────────────────────────────────────────────────────────────────────┤
│ Explanation                                                           │
│   Filters invoices past their due date that are not yet paid or      │
│   cancelled, then joins to vendors flagged as watchlist (high-risk). │
├──────────────────────────────────────────────────────────────────────┤
│ [cache: MISS | gemini-2.5-pro | 1843ms]                              │
└──────────────────────────────────────────────────────────────────────┘
```

Multi-turn context is resolved automatically:

```
You: What is the total outstanding amount by department?
You: Break that down by vendor          ← auto-expanded using prior context
You: Now only show Engineering          ← resolved to "Now only show Engineering department"
```

---

## Requirements Coverage

### Core

| Requirement | Implementation |
|---|---|
| Semantic layer (YAML) | `semantic_layer.yaml` — 12 tables, each with descriptions, synonyms, column metadata, enum values, metric definitions, join paths, temporal patterns, business rules |
| NLP-to-SQL engine | `query_engine.py` orchestrating an 8-stage pipeline |
| SQL generation | `sql_generator.py` — `gemini-2.5-pro` with `response_schema` enforcing `{sql, explanation, ambiguity}` |
| Plain-English explanation | Returned alongside every query; displayed in the terminal output |
| Live query execution | `executor.py` — always executes against `cashflo_sample.db`; rows are never cached |

### Bonus

| Bonus Feature | Implementation |
|---|---|
| Multi-turn conversation | `conversation.py` — `ConversationSession` tracks history; `rewrite_question()` uses `gemini-2.5-flash` to resolve pronouns and references. Skipped on Turn 1 and for self-contained questions (zero extra LLM calls in the common case) |
| SQL caching | `cache.py` — SQLite-backed; cache key = `sha256(rewritten_q + sorted_tables + schema_version)`. SQL and explanation cached; result rows never cached. Editing `semantic_layer.yaml` auto-invalidates all cached entries via the schema version hash |
| Ambiguity detection | `sql_generator.py` `response_schema` includes an `ambiguity` field — the model surfaces its assumption and alternatives for interpretable questions |
| Retry on validation failure | `_generate_with_retry()` in `query_engine.py` — up to 3 attempts; re-prompts with the failed SQL and the exact error. Final attempt expands to full 12-table schema before giving up |
| Safety validation | `validator.py` — blocks `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `CREATE`, `ATTACH`, `DETACH`, `PRAGMA` via regex before any DB access. Requires `SELECT` or `WITH` |
| Temporal expressions | 9 SQLite-correct patterns in the semantic layer (`last month`, `YTD`, `last 30 days`, `this quarter`, etc.) injected into every generation prompt |

---

## Pipeline Architecture

Every question passes through 8 stages:

```
User question
    │
    ▼
┌─────────────────────────────────────────────────────────────────────┐
│ [1] QUESTION REWRITER  (conversation.py)                            │
│                                                                     │
│  Turn 1 or self-contained?  ──YES──►  return unchanged  (0 LLM)    │
│       │                                                             │
│       NO  (context signals: "that", "those", "break down", etc.)   │
│       ▼                                                             │
│  gemini-2.5-flash + last N turns  ──►  standalone question         │
└──────────────────────────────────────┬──────────────────────────────┘
                                       │  rewritten_question
                                       ▼
┌─────────────────────────────────────────────────────────────────────┐
│ [2] SCHEMA FILTER  (schema_filter.py)                               │
│                                                                     │
│  Tokenise question                                                  │
│       ▼                                                             │
│  Keyword match: table names, synonyms, columns, metrics             │
│       │                                                             │
│  Match found?  ──YES──►  expand to FK-neighbour tables  ──►  list  │
│       │                                                             │
│       NO  ──►  gemini-2.5-flash fallback  ──►  list                │
│       Still empty?  ──►  all 12 tables (safe fallback)             │
└──────────────────────────────────────┬──────────────────────────────┘
                                       │  ["invoices", "vendors", ...]
                                       ▼
┌─────────────────────────────────────────────────────────────────────┐
│ [3] CACHE CHECK  (cache.py)                                         │
│                                                                     │
│  key = sha256(rewritten_q + sorted(tables) + schema_version)        │
│       │                                                             │
│  HIT?  ──YES──►  return cached {sql, explanation}                  │
│                       ▼                                             │
│                 re-execute SQL live  ──►  fresh rows                │
│       │                                                             │
│       MISS  ──►  continue                                           │
└──────────────────────────────────────┬──────────────────────────────┘
                                       │
                                       ▼
┌─────────────────────────────────────────────────────────────────────┐
│ [4] SQL GENERATOR  (sql_generator.py)                               │
│                                                                     │
│  Build schema_context for selected tables only                      │
│       ▼                                                             │
│  gemini-2.5-pro                                                     │
│    · system:  SQL dialect rules, join patterns                      │
│    · user:    schema_context + temporal_expressions + question      │
│               (+ failed SQL + error on retry)                       │
│    · response_schema enforces  {sql, explanation, ambiguity}        │
└──────────────────────────────────────┬──────────────────────────────┘
                                       │  {sql, explanation, ambiguity}
                                       ▼
┌─────────────────────────────────────────────────────────────────────┐
│ [5] VALIDATOR + RETRY  (validator.py + query_engine.py)             │
│                                                                     │
│  for attempt in range(max_retries=3):                               │
│    ├─ strip SQL comments                                            │
│    ├─ regex: block DROP / DELETE / UPDATE / INSERT / ALTER ...      │
│    ├─ require SELECT or WITH                                         │
│    └─ EXPLAIN QUERY PLAN  →  SQLite syntax + schema check           │
│                                                                     │
│  Valid?  ──YES──►  continue                                         │
│       NO  ──►  re-prompt pro with {failed_sql, error_message}       │
│  Still failing on final attempt?  ──►  retry with full schema       │
└──────────────────────────────────────┬──────────────────────────────┘
                                       │  validated SQL
                                       ▼
┌─────────────────────────────────────────────────────────────────────┐
│ [6] EXECUTOR  (executor.py)                                         │
│                                                                     │
│  Persistent sqlite3 connection (opened once at startup)             │
│  fetchmany(501)  →  truncated = len > 500                           │
│  Returns: {columns, rows[:500], row_count, truncated, duration_ms}  │
└──────────────────────────────────────┬──────────────────────────────┘
                                       │
                                       ▼
[7] CACHE WRITE   →  store {sql, explanation} keyed by hash
[8] HISTORY UPDATE  →  compact summary appended to ConversationSession
```

### LLM Calls Per Turn

| Scenario | Flash | Pro |
|---|---|---|
| Turn 1, self-contained, cache miss | 0 | 1 |
| Follow-up with context reference, cache miss | 1 (rewriter) | 1 (generator) |
| Any turn, cache hit | 0–1 (rewriter only if needed) | 0 |
| Each retry needed | 0 | +1 |

---

## Setup

### Prerequisites

- Python 3.11+
- A GCP project with Vertex AI API enabled
- A service account with `Vertex AI User` role

### Install

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Configure credentials

Copy the example env file and fill in your values:

```bash
cp .env.example .env
```

The `.env` file should contain:

```bash
# GCP project
GOOGLE_CLOUD_PROJECT=your-project-id
GOOGLE_CLOUD_LOCATION=us-central1   # optional, defaults to us-central1

# Service account fields (from your service-account.json)
# Store GCP_SA_PRIVATE_KEY with literal \n sequences — config.py unescapes them
GCP_SA_PROJECT_ID=your-project-id
GCP_SA_PRIVATE_KEY_ID=your-key-id
GCP_SA_PRIVATE_KEY=-----BEGIN PRIVATE KEY-----\nYOUR_KEY\n-----END PRIVATE KEY-----\n
GCP_SA_CLIENT_EMAIL=your-sa@your-project.iam.gserviceaccount.com
GCP_SA_CLIENT_ID=your-client-id
GCP_SA_CLIENT_X509_CERT_URL=https://www.googleapis.com/robot/v1/metadata/x509/...
```

Credentials are built in-memory at runtime from these env vars — no JSON file needed on disk. If `GCP_SA_*` vars are absent, `config.py` falls back to `GOOGLE_APPLICATION_CREDENTIALS` or ADC.

### Build the database

The SQLite database is generated from `cashflo_sample.sql` (provided by Cashflo):

```bash
sqlite3 cashflo_sample.db < cashflo_sample.sql
```

This creates 12 tables representing the full AP workflow: companies, departments, vendors, products, purchase orders, GRNs, invoices, payments, and approval matrix.

---

## Run

```bash
python main.py
```

Type questions in plain English. `exit` or Ctrl+C to quit.

---

## File Reference

| File | Purpose |
|---|---|
| `main.py` | CLI REPL, terminal output formatting |
| `config.py` | Env loading, in-memory credential builder, Gemini client init |
| `query_engine.py` | 8-stage pipeline orchestrator |
| `conversation.py` | Multi-turn session, context-signal detection, question rewriter |
| `schema_filter.py` | Keyword-match + LLM fallback table selector |
| `sql_generator.py` | `gemini-2.5-pro` SQL generation with structured output |
| `validator.py` | Safety regex + `EXPLAIN QUERY PLAN` syntax check |
| `executor.py` | SQLite query execution, 500-row cap |
| `cache.py` | SQLite-backed SQL + explanation cache |
| `prompts.py` | All system prompts and prompt-formatting functions |
| `semantic_layer.yaml` | Hand-enriched schema: descriptions, synonyms, metrics, join paths, temporal patterns, business rules |
| `schema_discovery.py` | One-time bootstrap: introspects DB → `base_schema.yaml` (not used at runtime) |
| `base_schema.yaml` | Raw discovery output — starting point before hand-enrichment of semantic layer |
| `cashflo_sample.sql` | Source SQL provided by Cashflo |
| `cashflo_sample.db` | SQLite database generated from the SQL above |
| `requirements.txt` | Python dependencies |
| `.env.example` | Env var template (no secrets) |

---

## Sample Queries

```
# Vendor queries
Which vendors are on the watchlist?
Show me vendors with an A credit rating
Which vendors have overdue invoices?

# Invoice queries
What is the total outstanding invoice amount?
List all invoices that have deviations from their purchase orders
Show me invoices approved in the last 30 days

# Financial analysis
What is the total PO value by department?
Show me the top 5 vendors by total invoice value
What is the total payment amount by payment mode?

# Multi-table / approval
What are the approval thresholds by department?
Show me partial GRNs with vendor names and PO details
```

**Multi-turn example** (try in sequence):

```
You: What is the total outstanding amount?
You: Break that down by department
You: Now only show Engineering
You: Which of those are overdue?
```

Each follow-up is automatically resolved into a self-contained question using the conversation history.

---

## Design Notes

**Semantic layer as institutional knowledge** — A raw SQL schema gives the model column names and types, nothing more. The semantic layer adds synonyms (`"bill"`, `"payable"` → `invoices`), pre-written metric SQL fragments so the model doesn't guess status filters, explicit join paths, and SQLite-correct temporal patterns. The schema version (SHA-256 of the YAML) is part of every cache key — edit the YAML, all cached SQL is silently invalidated.

**Credential management** — Service account fields are stored as individual env vars (`GCP_SA_*`), assembled into a `google.oauth2.service_account.Credentials` object in-memory, and passed directly into `genai.Client`. No JSON file touches disk in production; no `GOOGLE_APPLICATION_CREDENTIALS` env var side-effects.

**Rows are never cached** — Only the SQL and its explanation are stored. Financial data changes continuously; caching rows in an AP tool destroys trust.

**Schema filter before generation** — Sending all 12 tables to the SQL generator on every query inflates the context window and reduces accuracy. The schema filter narrows to relevant tables first (keyword match → LLM fallback), reducing token usage and giving the model a cleaner context.
