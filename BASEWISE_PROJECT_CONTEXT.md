# Basewise — Project Context

> Main reference document for the **Basewise** repository. Verify details against actual source files before making code changes.

---

## A. Project Overview

- **Project Name:** Basewise
- **Purpose:** AI-powered natural-language interface for PostgreSQL and Supabase databases.
- **Problem It Solves:** Enables users to query connected PostgreSQL/Supabase databases using plain English instead of writing SQL manually, while inspecting schema context and validating generated SQL for read-only safety before execution.
- **User Interaction:**
  - Currently via HTTP REST endpoints exposed by a **FastAPI** backend (with interactive Swagger UI at `/docs`).
  - A reusable Python package (`basewise`) is scaffolded in `src/basewise/` (currently providing the `Database` connection layer and a `Basewise` client stub).
  - A React/TypeScript frontend (`frontend/`) is planned for a later milestone and is not yet present.
- **Expected Overall Workflow:** User connects a PostgreSQL/Supabase database → Basewise introspects tables, columns, and foreign-key relationships → user submits a natural-language question → LLM generates a PostgreSQL `SELECT` query from the schema context → SQL safety layer validates the query → execution layer runs the read-only query → result is processed/formatted and returned via the API.

---

## B. Tech Stack

### Implemented
- **Language & Packaging:** Python `>=3.10` (`requires-python = ">=3.10"` in `pyproject.toml`; local Ubuntu environment uses Python `3.14.4`), `setuptools` (`src/` layout).
- **Web Framework & Server:** `fastapi>=0.100.0`, `uvicorn>=0.20.0`, `pydantic` (bundled via FastAPI).
- **Database Driver & Target:** `psycopg2-binary>=2.9.12` targeting PostgreSQL / Supabase (including Supabase Session Pooler connections).
- **AI / LLM Integration:** `groq>=0.4.0` (default model `openai/gpt-oss-20b` via `GROQ_MODEL`).
- **SQL Parsing & Safety:** `sqlglot>=25.0.0` (PostgreSQL dialect tokenization and AST inspection).
- **Configuration:** `python-dotenv>=1.0.0`.
- **Testing:** `pytest>=7.0` (`[project.optional-dependencies].dev`).

### Planned (Not Yet Implemented)
- **Frontend:** React + TypeScript (`frontend/`).
- **Visualization & Advanced Features:** Chart/table visualization layer, authentication & RBAC, query history storage, Supabase Realtime integration, anomaly/trend alerts, and migration/audit logging.

---

## C. Project Architecture

The repository uses a dual-directory Python layout configured in `pyproject.toml` (`pythonpath = ["src", "backend"]` for pytest; `extraPaths = ["backend"]` for pyright):

```text
BaseWise/
├── pyproject.toml                  # Package metadata, dependencies, pytest/pyright paths
├── .env.example                    # Example env file (currently lists DATABASE_URL only)
├── README.md                       # High-level overview, architecture, planned features
├── src/basewise/                   # Reusable core Python package (editable install)
│   ├── __init__.py                 # Public exports: __version__, Basewise, Database, errors
│   ├── _version.py                 # Package version ("0.1.0")
│   ├── client.py                   # Basewise client class stub
│   └── database.py                 # Database class wrapping psycopg2 + typed exceptions
├── backend/                        # FastAPI web application
│   ├── README.md                   # Backend design notes
│   ├── requirements.txt            # Backend pip dependencies
│   └── app/
│       ├── main.py                 # FastAPI app instance & router registration
│       ├── core/config.py          # Loads .env & backend/.env into Settings
│       ├── dependencies/database.py# Singleton Database instance, get_database, connect_user_database
│       ├── routers/                # HTTP route handlers
│       │   ├── health.py           # GET /, GET /health
│       │   ├── database.py         # POST /database/connect
│       │   ├── schema.py           # GET /schema/
│       │   └── query.py            # POST /query/
│       ├── schemas/                # Pydantic request/response models
│       │   ├── database.py         # DatabaseConnectionRequest, DatabaseConnectionResponse
│       │   └── query.py            # QueryRequest, QueryExecutionResult, QueryResponse
│       └── services/               # Application and domain logic
│           ├── database_service.py     # URL normalization & connection helper
│           ├── schema_service.py       # information_schema introspection
│           ├── llm_service.py          # Groq prompt & SQL generation
│           ├── sql_safety_service.py   # SQLGlot read-only SQL validation
│           ├── sql_execution_service.py# psycopg2 query execution & basic result dict
│           └── query_service.py        # Orchestrates schema -> LLM -> safety -> execution
├── tests/                          # Automated pytest suite
│   ├── test_import.py
│   ├── test_database.py
│   ├── test_schema.py
│   └── test_sql_safety.py
└── examples/                       # Manual test/demo scripts
    ├── basic_usage.py
    ├── database_test.py
    ├── database_service_test.py
    └── schema_test.py
```

**Architecture Note:** Although `backend/README.md` originally envisioned `backend/` as a thin wrapper calling business logic inside `src/basewise/`, the current implementation places schema introspection, LLM SQL generation, SQL safety validation, and SQL execution inside `backend/app/services/`, while `src/basewise/` provides the `Database` connection layer and `Basewise` stub. Preserve this structure unless explicitly asked to refactor.

---

## D. Application Workflow

Actual implemented flow for `POST /query/` (`backend/app/routers/query.py` → `backend/app/services/query_service.py`):

1. **Natural-Language Question:** Client sends `{"question": "..."}` (`QueryRequest`) to `POST /query/`.
2. **Active Database Retrieval:** `QueryService.process_question()` calls `get_database()` (`backend/app/dependencies/database.py`), which returns the active `Database` instance and connects using `DATABASE_URL` if not already connected (users can switch the active connection beforehand via `POST /database/connect`).
3. **Schema Context Introspection:** `SchemaService(database).get_schema()` queries `information_schema.tables`, `information_schema.columns`, and `information_schema.table_constraints`/`key_column_usage`/`constraint_column_usage` in the `public` schema, building `{"tables": {table: {"columns": [...], "primary_keys": [], "foreign_keys": [...]}}}`.
4. **LLM SQL Generation:** `LLMService.generate_sql(question, schema)` sends the schema dict and question to Groq (`chat.completions.create`, `temperature=0`) with rules restricting output to a single read-only PostgreSQL query, and strips markdown code fences if present.
5. **SQL Safety Validation:** `SQLSafetyService.validate(sql)` validates the generated SQL using `sqlglot` (`read="postgres"`). If unsafe (`is_safe == False`), execution is skipped and `QueryService` returns `safe: False` with the rejection `message` and `result: None`.
6. **SQL Execution:** If safe, `SQLExecutionService.execute(database, sql)` runs the query via `psycopg2` cursor, builds `columns` from `cursor.description`, converts rows via `[list(row) for row in raw_rows]`, commits the read transaction (or rolls back on error), and returns `{"columns": ..., "rows": ..., "row_count": ...}`.
7. **Basic Result Packaging & API Response:** `QueryService` wraps `{question, sql, safe, message, result}` and `POST /query/` serializes it via `QueryResponse` (`response_model_exclude_none=True`). Rich result formatting, natural-language answer explanation, and visualization are not yet implemented.

---

## E. Completed Features

### Implemented & Verified Offline (Confirmed via Tests / Local Startup)
- **Installable `basewise` package skeleton:** `src/basewise/` exports `__version__` (`"0.1.0"`), `Basewise`, `Database`, and typed DB exceptions (`tests/test_import.py`).
- **Missing database URL validation:** `Database.connect()` raises `DatabaseConnectionError` when `database_url` is unset (`tests/test_database.py::test_database_missing_url_raises`).
- **FastAPI app bootstrap & health endpoints:** `GET /` and `GET /health` in `backend/app/routers/health.py`, plus OpenAPI Swagger UI at `/docs` (verified via `uvicorn`).
- **AST/Token-based SQL safety validation:** `SQLSafetyService.validate()` enforcing single read-only `SELECT`/`UNION` queries without comments or DML/DDL (`tests/test_sql_safety.py`, 17 test cases).

### Implemented in Code (Requires Live DB / Groq API Key to Verify End-to-End)
- **PostgreSQL / Supabase database connection:** `Database` (`src/basewise/database.py`) with `psycopg2` error classification (`DatabaseAuthenticationError`, `DatabaseTimeoutError`, `DatabaseConnectionError`).
- **Dynamic connection endpoint:** `POST /database/connect` (`backend/app/routers/database.py`) calling `connect_user_database()`.
- **Schema introspection:** `SchemaService` (`get_tables`, `get_columns`, `get_relationships`, `get_schema`) and `GET /schema/` (`backend/app/routers/schema.py`).
- **Groq LLM SQL generation:** `LLMService` (`backend/app/services/llm_service.py`).
- **SQL execution & Query pipeline:** `SQLExecutionService`, `QueryService`, and `POST /query/`.

---

## F. Security and Design Decisions

- **SQL Safety Validation (`SQLSafetyService`):**
  - Rejects empty strings, multiple semicolon-separated statements, and SQL comments (`--` or `/* */`).
  - Tokenizes and parses with `sqlglot` (`read="postgres"`).
  - Requires root AST node to be `exp.Select` or `exp.Union`.
  - Walks the AST to block `Insert`, `Update`, `Delete`, `Drop`, `Alter`, `Create`, `TruncateTable`, `Grant`, `Revoke`, `Into`, `Command`, `Merge`, `Copy`, and checks tokens against a `FORBIDDEN_KEYWORDS` set.
- **Read-Only Restrictions:** Enforced both in the LLM prompt rules and in `SQLSafetyService`. Intended to be paired with read-only database credentials where possible.
- **Environment Variable & Secret Handling:**
  - `backend/app/core/config.py` and `src/basewise/database.py` load `.env` and `backend/.env` via `python-dotenv`.
  - Required variables: `DATABASE_URL` (default DB connection), `GROQ_API_KEY` (Groq client). Optional: `GROQ_MODEL` (defaults to `openai/gpt-oss-20b`), `APP_NAME`, `APP_VERSION`, `DEBUG`.
  - `.env` and `backend/.env` are gitignored; DB credentials are never sent to the LLM (only introspected schema metadata is sent).
- **Database Connection Approach:** Module-level global `database = Database(settings.DATABASE_URL)` in `backend/app/dependencies/database.py`; `connect_user_database()` closes and replaces the global `database` object.

### Known Security & Design Limitations (Need Hardening)
Security is **not guaranteed** by the current implementation. Existing gaps include:
1. **No Authentication / Multi-User Isolation:** The global mutable `database` singleton is shared across all API requests; there is no auth, session isolation, or RBAC yet.
2. **No Execution Guardrails:** No `statement_timeout`, row limit (`LIMIT`) enforcement, or result size cap in `SQLExecutionService`.
3. **Bypass / Edge Risks in SQL Validation:** No table/schema allowlisting (beyond LLM schema context), and PostgreSQL `SELECT` expressions calling volatile/system functions are not explicitly filtered.
4. **JSON Serialization Limitations:** `SQLExecutionService` converts rows with `[list(row) for row in raw_rows]` without explicit serialization for types like `datetime`, `Decimal`, or `UUID`.
5. **Error Detail Exposure:** Routers (`database.py`, `query.py`) return raw exception strings in HTTP 400 `detail`, which could leak driver or connection details in production.

---

## G. Current Development Status

- **Current Stage:** Core secure Text-to-SQL execution pipeline is complete (commit `0d00cc1`).
- **Completed:** Package skeleton, FastAPI bootstrap, Supabase/PostgreSQL connection & dynamic connect endpoint, schema introspection, Groq NL-to-SQL generation, SQLGlot safety validation, and read-only SQL execution with basic `{columns, rows, row_count}` packaging.
- **Incomplete / Not Started:** Result processing & natural-language explanation, query history, auth/RBAC, React frontend (`frontend/`), visualizations, and remaining roadmap items.
- **Confirmed Code/Config Quirks & Issues:**
  - `backend/app/routers/query.py` instantiates `query_service = QueryService()` at import time, which instantiates `LLMService()` and raises `ValueError("GROQ_API_KEY is not configured")` on server startup if `GROQ_API_KEY` is unset.
  - `.env.example` only documents `DATABASE_URL` and omits `GROQ_API_KEY`.
  - `SchemaService.get_schema()` initializes `"primary_keys": []` for every table and does not currently populate primary keys.
  - `QueryResponse` defines an optional `schema_` field (`alias="schema"`), which `QueryService.process_question()` does not currently populate.
  - `backend/requirements.txt` has a local uncommitted addition of `psycopg2-binary>=2.9.12` (present in `pyproject.toml`, previously missing from `backend/requirements.txt`).
  - `src/basewise/client.py` (`Basewise`) is still a minimal stub.

---

## H. Roadmap

Preserve the established Basewise milestone order:

1. **Completed:** Package Skeleton (`src/basewise/`) & Editable Install (Milestone 1)
2. **Completed:** FastAPI Backend Bootstrap & Database Connectivity (Phase 2)
3. **Completed:** Schema Introspection / Database-Understanding Layer (Milestone 3)
4. **Completed:** Natural Language → SQL Generation (Groq LLM integration)
5. **Completed:** SQL Safety Validation & Read-Only SQL Execution Pipeline
6. **Next Planned Milestone — Result Processing and Formatting:**
   - **Scope:** Extend the query pipeline to process raw execution outputs into formatted/JSON-safe structures and generate human-readable natural-language answers/explanations from query results.
   - **Note on Existing Code:** Basic result packaging (`columns`, `rows`, `row_count` via `SQLExecutionService` and `QueryExecutionResult`) already exists. This milestone must **extend** that existing layer rather than duplicating SQL execution or result schemas.
7. **Planned Later Milestones (from `README.md`, in order):**
   - Query history
   - Authentication
   - React frontend (`frontend/`)
   - Result visualization
   - Feedback loop
   - Supabase Realtime integration
   - Anomaly and trend alerts
   - Role-Based Access Control (RBAC)
   - Natural-language schema modification
   - Migration preview and confirmation
   - Migration/audit logging
   - Reusable Python package expansion (`src/basewise/`)

---

## I. Development Setup (Ubuntu)

Verified against the local workspace (`.venv` on Ubuntu with Python 3.14.4; Ubuntu enforces PEP 668 so a virtual environment is required):

```bash
# 1. From project root, create virtual environment (if not already present)
python3 -m venv .venv

# 2. Activate virtual environment
source .venv/bin/activate

# 3. Install package in editable mode + dev dependencies (pytest)
pip install -e ".[dev]"
```

- **Environment Configuration:** Create `.env` (or `backend/.env`) with `DATABASE_URL` and `GROQ_API_KEY` (do not commit `.env`).
- **Start Backend Server (from project root):**
  ```bash
  uvicorn app.main:app --app-dir backend --reload
  ```
  *(Or `cd backend && uvicorn app.main:app --reload`.)*
- **Swagger / OpenAPI Docs:** Visit `http://127.0.0.1:8000/docs` (health check at `http://127.0.0.1:8000/health`).
- **Run Tests:**
  - Offline unit tests (no DB/API required):
    ```bash
    pytest tests/test_import.py tests/test_sql_safety.py
    ```
  - Full test suite (requires live `DATABASE_URL` in `.env` for `test_database.py` and `test_schema.py`):
    ```bash
    pytest
    ```

---

## J. Important Project Constraints

1. **Preserve Architecture & Roadmap:** Do not change directory layout, service/router boundaries, or milestone order without explicit approval.
2. **Extend, Never Duplicate:** Build on existing services (`SQLExecutionService`, `QueryService`, `QueryResponse`, `Database`) rather than creating parallel implementations.
3. **Read-Only SQL Boundary:** Never weaken `SQLSafetyService` or execute unvalidated/mutating SQL against user databases.
4. **Protect Secrets:** Never read, print, log, commit, or hardcode `.env` contents, `DATABASE_URL` credentials, or `GROQ_API_KEY`.
5. **Verify Against Code:** Always inspect the target files before editing or answering implementation questions.
