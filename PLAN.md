# Cashflo Hiring Challenge — Problem B
## NLP-to-SQL Query Engine: Implementation Plan

**Stack:** Python 3.11 · SQLite · `google-genai` SDK · YAML  
**Models:** `gemini-2.5-flash` (light calls) · `gemini-2.5-pro` (SQL generation)  
**Auth:** Vertex AI service account JSON in project root  
**No frameworks:** Pure Python + `google-genai` + `sqlite3`. No LangChain, no LlamaIndex.

---

## What We're Building

A conversational NLP-to-SQL engine for an AP automation database. Users ask questions in plain English and get back SQL, live results, and a plain-English explanation. Supports multi-turn follow-up questions, caches generated SQL and explanations (never result rows), retries on SQL errors, and handles ambiguous questions explicitly.

---

## Repository Layout

```
cashflo-query-engine/
├── main.py                       # CLI REPL entrypoint
├── config.py                     # Env loading, genai client init, yaml loader
├── query_engine.py               # Orchestrates all pipeline stages
├── conversation.py               # ConversationSession — history + question rewriter
├── schema_filter.py              # Picks relevant tables for a question
├── sql_generator.py              # SQL gen + explanation — single pro LLM call
├── validator.py                  # EXPLAIN QUERY PLAN + safety checks
├── executor.py                   # sqlite3 query execution
├── cache.py                      # SQLite-backed query cache
├── prompts.py                    # All prompt templates — no inline prompts elsewhere
├── schema_discovery.py           # One-time script: introspects DB → base_schema.yaml
├── semantic_layer.yaml           # Hand-enriched schema with business context
├── service-account.json          # Vertex AI service account — present in project root
├── cashflo_sample.db             # Provided database — present in project root
├── cache.db                      # Auto-created on first run
├── .env                          # Local env overrides (gitignored)
├── .env.example                  # Committed template showing required vars
├── requirements.txt
└── README.md
```

---

## Pipeline (Per Turn)

Every stage after the question rewriter is **stateless** — it receives only its inputs and returns its outputs. The rewriter is the only stage that touches conversation history.

```
User question (turn N)
        ↓
[1] Question Rewriter        gemini-2.5-flash  (skipped on turn 1, or if question is self-contained)
        ↓ self-contained rewritten question
[2] Schema Filter            keyword match → flash LLM fallback only if no keyword match found
        ↓ list[str] of relevant table names
[3] Cache Check              hash(rewritten_q + sorted_tables + schema_version)
        ↓ HIT: return cached {sql, explanation}, skip to [6]
[4] SQL Generator            gemini-2.5-pro — single call → {sql, explanation, ambiguity}
        ↓
[5] Validator + Retry        EXPLAIN QUERY PLAN check. Re-prompt with error on failure (max 3 attempts).
                             On final failure: retry once with full schema before giving up.
        ↓ validated sql
[6] Executor                 sqlite3 — always live. Result rows are NEVER cached.
        ↓ {columns, rows, row_count, truncated, duration_ms}
[7] Cache Write              On miss: store {sql, explanation} keyed by hash
[8] Response Composer        Format and print result to terminal
[9] History Update           Append compact turn summary to ConversationSession
```

**LLM calls per turn:**
- Turn 1, self-contained + cache miss: 1× pro
- Follow-up + cache miss: 1× flash (rewriter) + 1× pro
- Cache hit: 1× flash (rewriter if follow-up), 0× pro

---

## Authentication — Vertex AI Service Account

The service account JSON file (`service-account.json`) lives in the **project root** alongside the DB. No manual credential setup is required for the agent — the file is already there.

`config.py` resolves the path automatically:

```python
import os, pathlib

PROJECT_ROOT = pathlib.Path(__file__).parent.resolve()

def _resolve_sa_path() -> str:
    # 1. Honour explicit env override if set
    if val := os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
        return val
    # 2. Default: service-account.json in project root
    default = PROJECT_ROOT / "service-account.json"
    if not default.exists():
        sys.exit(f"ERROR: service-account.json not found at {default}. "
                 "Set GOOGLE_APPLICATION_CREDENTIALS to override.")
    return str(default)
```

`GOOGLE_APPLICATION_CREDENTIALS` is then set programmatically before creating the client:

```python
os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = _resolve_sa_path()

def make_client(config: Config) -> genai.Client:
    return genai.Client(
        vertexai=True,
        project=config.project,
        location=config.location,
    )
```

The client is created **once at startup** and passed into every module. Never instantiate per request.

---

## Structured Output — `response_schema`

All LLM calls that return structured data use `response_schema` in `GenerateContentConfig`. This enforces output shape at the API level — the model cannot return malformed JSON or deviate from the schema.

**Rules:**
- Never use `response_mime_type="application/json"` without `response_schema` — it doesn't enforce structure.
- Never include "output JSON only" or formatting instructions in prompts for structured calls — `response_schema` makes them redundant and noisy.
- The rewriter is the only call returning plain text — no `response_schema` there.

### `SQL_RESPONSE_SCHEMA` — define in `sql_generator.py`

```python
from google.genai import types

SQL_RESPONSE_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    properties={
        "sql": types.Schema(type=types.Type.STRING),
        "explanation": types.Schema(type=types.Type.STRING),
        "ambiguity": types.Schema(
            type=types.Type.OBJECT,
            nullable=True,
            properties={
                "assumption": types.Schema(type=types.Type.STRING),
                "alternatives": types.Schema(
                    type=types.Type.ARRAY,
                    items=types.Schema(type=types.Type.STRING)
                ),
            },
            required=["assumption", "alternatives"]
        ),
    },
    required=["sql", "explanation", "ambiguity"]
)
```

### `FILTER_RESPONSE_SCHEMA` — define in `schema_filter.py`

```python
FILTER_RESPONSE_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    properties={
        "tables": types.Schema(
            type=types.Type.ARRAY,
            items=types.Schema(type=types.Type.STRING)
        )
    },
    required=["tables"]
)
```

### Usage pattern (same for all structured calls):

```python
from google import genai
from google.genai import types
import json

response = client.models.generate_content(
    model="gemini-2.5-pro",                  # or flash
    contents=user_prompt,
    config=types.GenerateContentConfig(
        system_instruction=system_prompt,
        response_schema=SQL_RESPONSE_SCHEMA,  # or FILTER_RESPONSE_SCHEMA
        max_output_tokens=1500,
    )
)
result = json.loads(response.text)
```

---

## Semantic Layer (`semantic_layer.yaml`)

The semantic layer is the engine's institutional knowledge. It gives the SQL generator business context — synonyms, metric definitions, join paths — that raw schema alone cannot provide.

### How to build it

**Step 1:** Run `schema_discovery.py` against `cashflo_sample.db`. It introspects all tables, columns, types, PKs, FKs, row counts, and sample values and writes `base_schema.yaml`.

**Step 2:** The agent uses `base_schema.yaml` as input and produces a fully enriched `semantic_layer.yaml` by:
- Adding a plain-English `description` for every table and column
- Adding `synonyms` arrays for tables (e.g. `invoices` → `["bills", "payables"]`)
- Defining `metrics` for tables that have aggregatable numeric columns
- Writing `relationships` join paths from FK information in the discovery output
- Filling `temporal_expressions` using the date columns discovered
- Filling `business_rules` based on status column values discovered

**`schema_version` is NOT stored in the YAML.** It is computed automatically at load time from the file's content hash. See `load_semantic_layer()` in `config.py`.

### Structure

```yaml
# schema_version is computed at load time — do NOT put it here

tables:
  invoices:
    description: "AP invoices raised against purchase orders. Central fact table."
    synonyms: ["bills", "payables", "AP documents"]
    columns:
      id:
        description: "Primary key"
      vendor_id:
        description: "FK to vendors table"
      po_id:
        description: "FK to purchase_orders table"
      grand_total:
        description: "Total invoice amount including taxes"
        is_metric: true
      status:
        description: "Invoice lifecycle status"
        values: ["draft", "validated", "approved", "paid", "cancelled"]
      invoice_date:
        description: "Date invoice was raised"
      due_date:
        description: "Payment due date"
    metrics:
      total_outstanding: "SUM(grand_total) WHERE status IN ('approved', 'validated')"
      revenue: "SUM(grand_total) WHERE status = 'paid'"
      overdue_count: "COUNT(*) WHERE status IN ('approved','validated') AND due_date < date('now')"
    relationships:
      - to: vendors
        join: "invoices.vendor_id = vendors.id"
        cardinality: "many-to-one"
      - to: purchase_orders
        join: "invoices.po_id = purchase_orders.id"
        cardinality: "many-to-one"

  vendors:
    description: "Supplier/vendor master. Contains watchlist flag for high-risk vendors."
    synonyms: ["suppliers", "parties", "counterparties"]
    columns:
      id:
        description: "Primary key"
      name:
        description: "Vendor name"
      city:
        description: "City where vendor is located"
      is_watchlist:
        description: "1 = high-risk/watchlisted vendor, 0 = normal"
        values: [0, 1]
    metrics:
      watchlist_count: "COUNT(*) WHERE is_watchlist = 1"
    relationships:
      - to: invoices
        join: "vendors.id = invoices.vendor_id"
        cardinality: "one-to-many"

  # ... repeat for all remaining tables discovered by schema_discovery.py

temporal_expressions:
  "last month":   "strftime('%Y-%m', {col}) = strftime('%Y-%m', date('now', '-1 month'))"
  "this month":   "strftime('%Y-%m', {col}) = strftime('%Y-%m', 'now')"
  "last quarter": "{col} >= date('now', '-3 months')"
  "last year":    "strftime('%Y', {col}) = strftime('%Y', date('now', '-1 year'))"
  "this year":    "strftime('%Y', {col}) = strftime('%Y', 'now')"
  "YTD":          "{col} >= date('now', 'start of year')"

business_rules:
  - "status = 'paid' means revenue has been realised"
  - "status IN ('approved', 'validated') means the invoice is outstanding/unpaid"
  - "is_watchlist = 1 on vendors flags high-risk vendors requiring closer scrutiny"
```

### `schema_discovery.py`

Run **once** to bootstrap `base_schema.yaml`. Does **not** run at app startup.

```bash
python schema_discovery.py --db cashflo_sample.db --out base_schema.yaml
```

What it introspects per table:
- Column names, SQLite types, nullable, PK flag
- FK references (`PRAGMA foreign_key_list(table)`)
- Row count (`SELECT COUNT(*)`)
- Up to 5 distinct non-null sample values per column (for enum detection)

Output format (`base_schema.yaml`) mirrors `semantic_layer.yaml` structure but with `description`, `synonyms`, and `metrics` left empty — ready for the agent to fill in.

---

## Module Specifications

### `config.py`

Central configuration module. All other modules import `Config`, `make_client()`, and `load_semantic_layer()` from here. **No other module reads `os.environ` directly.**

```python
import os, sys, hashlib, pathlib
import yaml
from dataclasses import dataclass
from google import genai

PROJECT_ROOT = pathlib.Path(__file__).parent.resolve()

@dataclass
class Config:
    db_path: str           # default: PROJECT_ROOT / "cashflo_sample.db"
    cache_db_path: str     # default: PROJECT_ROOT / "cache.db"
    semantic_layer_path: str  # default: PROJECT_ROOT / "semantic_layer.yaml"
    max_history_turns: int # default: 10
    max_retries: int       # default: 3
    flash_model: str       # default: "gemini-2.5-flash"
    pro_model: str         # default: "gemini-2.5-pro"
    project: str           # GOOGLE_CLOUD_PROJECT — required
    location: str          # GOOGLE_CLOUD_LOCATION — default: "us-central1"

def load_config() -> Config:
    # Load .env if present (python-dotenv)
    # Resolve service account path and set GOOGLE_APPLICATION_CREDENTIALS
    # Validate GOOGLE_CLOUD_PROJECT is set — sys.exit if missing
    # Validate db_path file exists — sys.exit if missing
    # Return Config(...)

def make_client(config: Config) -> genai.Client:
    return genai.Client(
        vertexai=True,
        project=config.project,
        location=config.location,
    )

def load_semantic_layer(path: str) -> dict:
    with open(path, "rb") as f:
        raw = f.read()
    data = yaml.safe_load(raw)
    # Compute and inject schema_version at load time — NOT stored in the YAML
    data["schema_version"] = hashlib.sha256(raw).hexdigest()
    return data
```

---

### `conversation.py` — `ConversationSession`

```python
from dataclasses import dataclass
from datetime import datetime
from google import genai

@dataclass
class Turn:
    original_q: str
    rewritten_q: str
    sql: str
    result_summary: str   # compact string for rewriter context — NOT raw rows
    timestamp: datetime

class ConversationSession:
    def __init__(self, max_rewriter_turns: int = 10):
        self.turns: list[Turn] = []
        self.max_rewriter_turns = max_rewriter_turns

    def rewrite_question(self, question: str, client: genai.Client, model: str) -> str:
        # If no prior turns → return question unchanged. Zero LLM calls.
        # If question has no context-dependency signals → return unchanged. Zero LLM calls.
        #   Signals: pronouns ("that", "it", "those"), relative references ("now filter",
        #   "break down", "what about", "also", "instead"), bare follow-up fragments
        #   (< 5 words with no subject noun)
        # Otherwise: call flash with format_rewriter_prompt(last N turns, question)
        # Return plain text. No response_schema on this call.

    def add_turn(self, turn: Turn) -> None:
        self.turns.append(turn)
```

**Rewriter contract:**
- If question is self-contained: return it word-for-word, no changes.
- If it has context references: rewrite into a fully standalone question using prior turn context.
- Output: the question string only. No preamble, no quotes, no extra punctuation.
- Never invent information not present in the history.

**History format sent to rewriter:**
```
Turn 1 — Q: What is the total outstanding amount?
         A: 4 rows. Total outstanding ₹45,23,000.
Turn 2 — Q: Break that down by department.
         A: 3 rows. Top: Engineering ₹18,40,000.

Current question: Now only for Engineering.
```

**Rewrite examples:**

| Turn | Input | Rewritten |
|------|-------|-----------|
| 1 | "What is the total outstanding amount?" | unchanged — no prior turns |
| 2 | "Break that down by department." | "What is the total outstanding invoice amount broken down by department?" |
| 3 | "Now only Engineering." | "What is the total outstanding invoice amount for the Engineering department?" |
| 4 | "Show overdue invoices from Mumbai vendors." | unchanged — fully self-contained |

---

### `schema_filter.py` — `filter_tables`

```python
def filter_tables(
    question: str,
    semantic_layer: dict,
    client: genai.Client,
    model: str
) -> list[str]:
    # Step 1: Keyword match — no LLM call
    #   Tokenise question: lowercase, strip punctuation, split on whitespace
    #   Build match index from semantic_layer["tables"]:
    #     - table name and its synonyms
    #     - column names and their descriptions
    #     - metric names
    #   Match tokens against index → collect matched table names
    #   If matched: also include their FK-neighbour tables (from relationships)
    #   Return if non-empty
    #
    # Step 2: Flash LLM fallback — only if Step 1 returned empty
    #   Build table_summaries: list of (name, description) for all tables
    #   Call flash with FILTER_RESPONSE_SCHEMA
    #   Return result["tables"]
    #
    # If still empty: return list of all table names (full schema fallback)
    # query_engine.py will also retry with full schema on final validation failure
```

---

### `sql_generator.py` — `generate_sql`

Single `gemini-2.5-pro` call. Returns SQL, explanation, and ambiguity signal. Enforced via `response_schema`.

```python
from dataclasses import dataclass
from google import genai
from google.genai import types
import json

@dataclass
class RetryContext:
    previous_sql: str
    error_message: str

@dataclass
class AmbiguityInfo:
    assumption: str
    alternatives: list[str]

@dataclass
class GeneratorResult:
    sql: str
    explanation: str       # 2-3 plain-English sentences. "This query looks at..."
    ambiguity: AmbiguityInfo | None

def generate_sql(
    question: str,
    schema_context: str,         # output of build_schema_context()
    temporal_expressions: dict,
    client: genai.Client,
    model: str,
    retry_context: RetryContext | None = None,
) -> GeneratorResult:
    # Select prompt template from prompts.py based on retry_context presence
    # Call gemini-2.5-pro with response_schema=SQL_RESPONSE_SCHEMA
    # Parse response.text → GeneratorResult
    # ambiguity field: None if JSON "ambiguity" is null, else AmbiguityInfo(...)
```

**Generator system prompt (in `prompts.py`):**

```
You are a SQLite expert generating SQL from natural language for an AP automation database.

SQLite dialect — follow strictly:
- Date: date('now'), date('now', '-3 months'), strftime('%Y-%m', col)
- No ILIKE — SQLite LIKE is case-insensitive for ASCII; use col LIKE '%pattern%'
- No NOW() — use date('now')
- Window functions supported: RANK(), ROW_NUMBER(), LAG(), LEAD(), SUM() OVER (PARTITION BY ... ORDER BY ...)
- Always alias tables in JOINs (e.g. invoices i, vendors v)
- Always qualify column names with aliases when joining multiple tables
- Use WITH (CTEs) for complex multi-step queries

Ambiguity handling:
- If a question has multiple valid interpretations (e.g. "top vendors" — by count? by value?),
  pick the most reasonable one and populate the ambiguity fields.
- If the question is unambiguous, set ambiguity to null.
```

**Normal user prompt:**
```
Schema context:
{schema_context}

Temporal expression patterns (replace {col} with the relevant date column):
{temporal_expressions_formatted}

Question: {rewritten_question}
```

**Retry user prompt:**
```
Schema context:
{schema_context}

Temporal expression patterns:
{temporal_expressions_formatted}

Question: {rewritten_question}

Previous SQL attempt failed validation:
{previous_sql}

Validation error: {error_message}

Identify the error and produce a corrected SQL query.
```

---

### `validator.py`

```python
from dataclasses import dataclass
import sqlite3, re

@dataclass
class ValidationResult:
    ok: bool
    error: str | None

# Patterns that indicate destructive or unsafe SQL — reject immediately, no retry
_UNSAFE_PATTERN = re.compile(
    r'\b(DROP|DELETE|UPDATE|INSERT|ALTER|CREATE|ATTACH|DETACH|PRAGMA)\b',
    re.IGNORECASE
)

def validate(sql: str, db_path: str) -> ValidationResult:
    # Check 1: Strip leading whitespace and SQL comments (-- ... and /* ... */)
    stripped = _strip_comments(sql).strip()

    # Check 2: Safety — reject if unsafe keywords present
    if _UNSAFE_PATTERN.search(stripped):
        return ValidationResult(ok=False, error="Only SELECT queries are permitted.")

    # Check 3: Must start with SELECT or WITH (CTE)
    if not re.match(r'^(SELECT|WITH)\b', stripped, re.IGNORECASE):
        return ValidationResult(ok=False, error="Query must be a SELECT statement.")

    # Check 4: SQLite syntax check via EXPLAIN QUERY PLAN
    try:
        conn = sqlite3.connect(db_path)
        conn.execute("EXPLAIN QUERY PLAN " + sql)
        conn.close()
        return ValidationResult(ok=True, error=None)
    except sqlite3.OperationalError as e:
        return ValidationResult(ok=False, error=str(e))
```

**Retry loop lives in `query_engine.py`:**

```python
all_tables = list(semantic_layer["tables"].keys())
schema_context = build_schema_context(tables, semantic_layer)

gen_result = sql_generator.generate_sql(
    question, schema_context, temporal_exprs, client, config.pro_model
)

for attempt in range(config.max_retries):
    v = validator.validate(gen_result.sql, config.db_path)
    if v.ok:
        break

    # On final attempt: retry once with full schema before giving up
    if attempt == config.max_retries - 1:
        if sorted(tables) != sorted(all_tables):
            full_context = build_schema_context(all_tables, semantic_layer)
            gen_result = sql_generator.generate_sql(
                question, full_context, temporal_exprs, client, config.pro_model
            )
            v = validator.validate(gen_result.sql, config.db_path)
        if not v.ok:
            return QueryResult(
                original_question=question,
                error=f"Could not generate valid SQL after {config.max_retries} attempts. "
                      f"Last error: {v.error}"
            )
        break

    retry_ctx = RetryContext(previous_sql=gen_result.sql, error_message=v.error)
    gen_result = sql_generator.generate_sql(
        question, schema_context, temporal_exprs, client, config.pro_model, retry_ctx
    )
```

---

### `executor.py`

```python
from dataclasses import dataclass
import sqlite3, time

@dataclass
class ExecutionResult:
    columns: list[str]
    rows: list[tuple]
    row_count: int
    truncated: bool
    duration_ms: float

ROW_CAP = 500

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
```

Note: `QueryExecutor` is instantiated once in `main.py` and passed through. Connection is reused across turns — no reconnect per query.

---

### `cache.py` — `QueryCache`

**Stores SQL + explanation only. Result rows are never cached. Always re-execute SQL for live data.**

```python
from dataclasses import dataclass
import sqlite3, hashlib, json
from datetime import datetime, timezone

@dataclass
class CacheEntry:
    sql: str
    explanation: str
    hit_count: int

_DDL = """
CREATE TABLE IF NOT EXISTS query_cache (
    key          TEXT PRIMARY KEY,
    question     TEXT,
    sql          TEXT,
    explanation  TEXT,
    hit_count    INTEGER DEFAULT 0,
    created_at   TEXT,
    last_hit     TEXT
)
"""

class QueryCache:
    def __init__(self, cache_db_path: str):
        self.disabled = False
        try:
            self.conn = sqlite3.connect(cache_db_path, check_same_thread=False)
            self.conn.execute(_DDL)
            self.conn.commit()
        except sqlite3.Error as e:
            import logging
            logging.warning(f"Cache unavailable: {e}. Continuing without cache.")
            self.disabled = True

    def make_key(self, rewritten_question: str, tables: list[str], schema_version: str) -> str:
        payload = json.dumps({
            "q": rewritten_question.lower().strip(),
            "tables": sorted(tables),
            "schema_version": schema_version,
        }, sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()

    def get(self, key: str) -> CacheEntry | None:
        if self.disabled:
            return None
        row = self.conn.execute(
            "SELECT sql, explanation, hit_count FROM query_cache WHERE key = ?", (key,)
        ).fetchone()
        if not row:
            return None
        self.conn.execute(
            "UPDATE query_cache SET hit_count = hit_count + 1, last_hit = ? WHERE key = ?",
            (datetime.now(timezone.utc).isoformat(), key)
        )
        self.conn.commit()
        return CacheEntry(sql=row[0], explanation=row[1], hit_count=row[2])

    def set(self, key: str, question: str, sql: str, explanation: str) -> None:
        if self.disabled:
            return
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            "INSERT OR REPLACE INTO query_cache VALUES (?, ?, ?, ?, 0, ?, ?)",
            (key, question, sql, explanation, now, now)
        )
        self.conn.commit()
```

**Why result rows are NOT cached:** Financial data changes continuously — new invoices, payments, status updates. Stale numbers in a financial tool destroy trust. LLM generation is the expensive step, not SQLite execution. Caching SQL avoids re-generation while always returning live data.

**Cache invalidation:** `schema_version` (sha256 of `semantic_layer.yaml` computed at load time) is part of the cache key. Any edit to the semantic layer produces a different hash and silently invalidates all old entries — no manual flush needed.

---

### `query_engine.py`

Orchestrates all stages. The single file that calls other modules in sequence. Nothing else should call modules out of order.

```python
from dataclasses import dataclass, field
from datetime import datetime
from google import genai

@dataclass
class QueryResult:
    original_question: str
    rewritten_question: str = ""
    sql: str = ""
    explanation: str = ""
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    duration_ms: float = 0.0
    cache_hit: bool = False
    ambiguity: AmbiguityInfo | None = None
    error: str | None = None   # set means pipeline failed — only original_question is valid

def build_schema_context(tables: list[str], semantic_layer: dict) -> str:
    """
    Pure Python — no LLM. Formats semantic layer entries for the given tables
    into a prompt-ready string. For each table:

      TABLE: invoices
      Description: AP invoices raised against purchase orders. Central fact table.
      Columns:
        - id (INTEGER, PK): Primary key
        - vendor_id (INTEGER, FK→vendors.id): FK to vendors table
        - status (TEXT): Invoice lifecycle status. Values: draft, validated, approved, paid, cancelled
        - grand_total (REAL): Total invoice amount including taxes [METRIC]
      Metrics:
        - total_outstanding: SUM(grand_total) WHERE status IN ('approved', 'validated')
        - revenue: SUM(grand_total) WHERE status = 'paid'
      Relationships:
        - invoices.vendor_id = vendors.id (many-to-one)

    Only includes tables present in the `tables` argument.
    """

def summarise_result(exec_result: ExecutionResult) -> str:
    """
    Pure Python — no LLM. Compact string stored in conversation history.
    Used only by the rewriter to understand what the previous query returned.
    Target: under 120 characters.

    Examples:
      "0 rows."
      "4 rows. Columns: department, outstanding."
      "1 row. grand_total=12,45,000, status=paid."
    """

def run_query(
    question: str,
    session: ConversationSession,
    config: Config,
    client: genai.Client,
    semantic_layer: dict,
    cache: QueryCache,
    executor: QueryExecutor,
) -> QueryResult:
    # 1.  rewritten_q = session.rewrite_question(question, client, config.flash_model)
    # 2.  tables = schema_filter.filter_tables(rewritten_q, semantic_layer, client, config.flash_model)
    # 3.  key = cache.make_key(rewritten_q, tables, semantic_layer["schema_version"])
    # 4.  cached = cache.get(key)
    # 5.  if cached:
    #         exec_result = executor.execute(cached.sql)
    #         summary = summarise_result(exec_result)
    #         session.add_turn(Turn(question, rewritten_q, cached.sql, summary, datetime.now()))
    #         return QueryResult(cache_hit=True, sql=cached.sql,
    #                            explanation=cached.explanation, ...exec_result fields...)
    # 6.  schema_context = build_schema_context(tables, semantic_layer)
    # 7.  temporal_exprs = semantic_layer["temporal_expressions"]
    # 8.  gen_result, final_sql = _generate_with_retry(...)   # see retry loop in validator section
    #     (returns None, error_msg on total failure)
    # 9.  exec_result = executor.execute(gen_result.sql)
    # 10. cache.set(key, rewritten_q, gen_result.sql, gen_result.explanation)
    # 11. summary = summarise_result(exec_result)
    # 12. session.add_turn(Turn(question, rewritten_q, gen_result.sql, summary, datetime.now()))
    # 13. return QueryResult(cache_hit=False, ambiguity=gen_result.ambiguity, ...all fields...)
```

---

### `prompts.py`

All prompt strings live here. No other file contains multi-line prompt strings.  
Other modules call the `format_*` helpers defined here which return ready-to-send strings.

```python
REWRITER_SYSTEM: str          # see conversation section
SCHEMA_FILTER_SYSTEM: str     # see schema_filter section
SQL_GENERATOR_SYSTEM: str     # see sql_generator section

def format_rewriter_prompt(turns: list[Turn], question: str) -> str:
    # Formats history + current question as shown in conversation section

def format_filter_prompt(question: str, table_summaries: list[tuple[str, str]]) -> str:
    # table_summaries: list of (table_name, one-sentence description)

def format_generator_prompt(
    question: str,
    schema_context: str,
    temporal_expressions: dict,
) -> str: ...

def format_retry_prompt(
    question: str,
    schema_context: str,
    temporal_expressions: dict,
    previous_sql: str,
    error: str,
) -> str: ...
```

---

### `main.py` — CLI REPL

```python
from config import load_config, make_client, load_semantic_layer
from query_engine import run_query
from conversation import ConversationSession
from cache import QueryCache
from executor import QueryExecutor

def main():
    config = load_config()                                   # exits on bad config
    client = make_client(config)                             # one client, whole session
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
            result = run_query(question, session, config, client, semantic_layer, cache, executor)
            print_result(result)
            print()
    except KeyboardInterrupt:
        pass
    finally:
        executor.close()
        print("\nBye.")

def print_result(result: QueryResult) -> None:
    # See output format below
```

**Terminal output format:**

```
┌──────────────────────────────────────────────────────────────────┐
│ Question  : What is the total outstanding amount by department?  │
│ Rewritten : (line omitted if same as Question)                   │
├──────────────────────────────────────────────────────────────────┤
│ SQL                                                              │
│ SELECT d.name, SUM(i.grand_total) AS outstanding                 │
│ FROM invoices i                                                  │
│ JOIN purchase_orders p ON i.po_id = p.id                        │
│ JOIN departments d ON p.dept_id = d.id                          │
│ WHERE i.status IN ('approved', 'validated')                      │
│ GROUP BY d.name ORDER BY outstanding DESC                        │
├──────────────────────────────────────────────────────────────────┤
│ Results (4 rows)                                                 │
│ department    │ outstanding                                      │
│ Engineering   │ 1245000                                         │
│ Finance       │ 832000                                          │
├──────────────────────────────────────────────────────────────────┤
│ Explanation                                                      │
│ Joins invoices to departments via purchase orders, filters for  │
│ unpaid statuses, then groups and sums the invoice total per     │
│ department.                                                      │
├──────────────────────────────────────────────────────────────────┤
│ [cache: MISS | gemini-2.5-pro | 2.1s]                          │
└──────────────────────────────────────────────────────────────────┘
```

Additional lines shown when relevant (placed between SQL and Results blocks):
```
⚠ Assumption: I interpreted "top vendors" as highest total invoice value.
  Alternatives: by invoice count · by on-time payment rate
```

After results if truncated:
```
⚠ Results truncated to 500 rows. Refine your question to narrow results.
```

On error:
```
✗ Could not generate valid SQL after 3 attempts.
  Last error: no such column: invoices.department_id
```

---

## Google GenAI SDK — Full Reference

```python
from google import genai
from google.genai import types
import json, os

# --- Client init (once at startup) ---
client = genai.Client(
    vertexai=True,
    project=os.environ["GOOGLE_CLOUD_PROJECT"],
    location=os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1"),
)

# --- Flash: plain text (rewriter) ---
response = client.models.generate_content(
    model="gemini-2.5-flash",
    contents=user_prompt,
    config=types.GenerateContentConfig(
        system_instruction=system_prompt,
        max_output_tokens=300,
    )
)
rewritten = response.text.strip()

# --- Flash: structured output (schema filter fallback) ---
response = client.models.generate_content(
    model="gemini-2.5-flash",
    contents=user_prompt,
    config=types.GenerateContentConfig(
        system_instruction=system_prompt,
        response_schema=FILTER_RESPONSE_SCHEMA,
        max_output_tokens=200,
    )
)
tables = json.loads(response.text)["tables"]

# --- Pro: structured output (SQL generator) ---
response = client.models.generate_content(
    model="gemini-2.5-pro",
    contents=user_prompt,
    config=types.GenerateContentConfig(
        system_instruction=system_prompt,
        response_schema=SQL_RESPONSE_SCHEMA,
        max_output_tokens=1500,
    )
)
result = json.loads(response.text)
# result["sql"], result["explanation"], result["ambiguity"]
```

**Critical rules for the agent:**
- Always `from google import genai` — never `import google.generativeai` (deprecated, removed Nov 2025)
- Always use `response_schema` for structured calls — `response_mime_type` alone does not enforce shape
- Never write "output JSON only" in system prompts for structured calls — `response_schema` handles it
- One client instance per process — pass it around, never instantiate per request

---

## Error Handling

| Condition | Where caught | Behaviour |
|-----------|-------------|-----------|
| SQL syntax error, attempt 1–2 | `validator.py` + retry loop | Re-prompt pro with failed SQL + error |
| SQL syntax error, attempt 3 | retry loop | Retry with full schema, then return `QueryResult(error=...)` |
| Unsafe/destructive SQL | `validator.py` | Reject immediately, no retry, return error |
| Zero rows returned | `executor.py` | Valid — show "0 rows" |
| Schema filter returns `[]` | `schema_filter.py` | Falls through to full-schema fallback |
| Ambiguous question | `sql_generator.py` output | Show assumption + alternatives before results |
| LLM `APIError` | `query_engine.py` wraps all LLM calls in `try/except` | Return `QueryResult(error=...)`, REPL prints error and continues |
| `GOOGLE_CLOUD_PROJECT` not set | `config.py` at startup | `sys.exit` with clear message |
| `service-account.json` missing | `config.py` at startup | `sys.exit` with file path in message |
| `cashflo_sample.db` not found | `config.py` at startup | `sys.exit` with file path in message |
| Cache DB corrupted | `cache.py.__init__` | Log warning, `self.disabled = True`, run without cache |
| `executor.execute()` raises | `query_engine.py` | Return `QueryResult(error=...)` with sqlite error text |

---

## Build Order

Complete each phase fully before starting the next. Each phase is independently runnable.

**Phase 1 — Schema foundation**  
Run `schema_discovery.py` against `cashflo_sample.db` → inspect `base_schema.yaml` → produce fully enriched `semantic_layer.yaml` with descriptions, synonyms, metrics, relationships, temporal expressions, and business rules for all tables.  
✓ Done when: `semantic_layer.yaml` covers all tables, loads without error, `load_semantic_layer()` returns dict with `schema_version`.

**Phase 2 — Infrastructure**  
Build `config.py` (SA resolution, env loading, `load_semantic_layer`), `executor.py` (connection reuse), `validator.py` (all three checks).  
✓ Done when: valid SELECT executes, destructive SQL is rejected, startup exits cleanly on missing config.

**Phase 3 — Single-turn query (no cache, no conversation)**  
Build `prompts.py`, `sql_generator.py`, `schema_filter.py`, `cache.py`, `query_engine.py` with `session=None` path.  
✓ Done when: each sample question from the brief returns correct SQL and results. Second identical question returns `[cache: HIT]`.

**Phase 4 — Multi-turn conversation**  
Build `conversation.py`. Wire `session.rewrite_question()` into `run_query()`.  
✓ Done when: the 3-turn rewrite sequence in this doc resolves correctly end-to-end, turn 1 produces no LLM rewriter call.

**Phase 5 — CLI + polish**  
Build `main.py` with `print_result()`, ambiguity display, truncation warning, error display, graceful shutdown.  
✓ Done when: full end-to-end REPL with formatted output, multi-turn, cache labels, error display without crash.

---

## `.env.example`

Commit this file. `.env` is gitignored.

```bash
# Required
GOOGLE_CLOUD_PROJECT=your-gcp-project-id

# Optional overrides (defaults shown)
GOOGLE_CLOUD_LOCATION=us-central1
GOOGLE_APPLICATION_CREDENTIALS=./service-account.json
DB_PATH=./cashflo_sample.db
CACHE_DB_PATH=./cache.db
SEMANTIC_LAYER_PATH=./semantic_layer.yaml
MAX_HISTORY_TURNS=10
MAX_RETRIES=3
FLASH_MODEL=gemini-2.5-flash
PRO_MODEL=gemini-2.5-pro
```

---

## `requirements.txt`

```
google-genai>=1.0.0
pyyaml>=6.0
python-dotenv>=1.0.0
```

`sqlite3` is Python stdlib — no install needed.

---

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `GOOGLE_CLOUD_PROJECT` | **Yes** | — | GCP project ID for Vertex AI |
| `GOOGLE_APPLICATION_CREDENTIALS` | No | `./service-account.json` | Path to service account JSON. Defaults to project root. |
| `GOOGLE_CLOUD_LOCATION` | No | `us-central1` | Vertex AI region |
| `DB_PATH` | No | `./cashflo_sample.db` | Path to the SQLite database |
| `CACHE_DB_PATH` | No | `./cache.db` | Path to cache SQLite file (auto-created) |
| `SEMANTIC_LAYER_PATH` | No | `./semantic_layer.yaml` | Path to semantic layer |
| `MAX_HISTORY_TURNS` | No | `10` | Max prior turns passed to rewriter |
| `MAX_RETRIES` | No | `3` | SQL generation retry attempts |
| `FLASH_MODEL` | No | `gemini-2.5-flash` | Model for rewriter + filter fallback |
| `PRO_MODEL` | No | `gemini-2.5-pro` | Model for SQL generation |