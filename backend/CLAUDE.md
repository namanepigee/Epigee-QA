# Epigee AI QA: backend

Python + Django (DRF) API and the runtime multi-agent pipeline (LangGraph): BRD (+ DB schema, screenshots, locators by discovery)
-> LLM test cases -> review -> locators (found by discovery, stored in the DB) -> pytest-playwright scripts -> execution. The UI is `../frontend`.

**Read first:** `ARCHITECTURE.md` (folders, rules, data), `AGENTS.md` (development agents vs runtime agents, the pipeline).

## Commands (run inside `backend/` with the venv active)
- `python manage.py runserver 4000`   API on http://localhost:4000
- `python manage.py migrate --fake-initial`   first run against a database the Prisma version created
- `pytest`                              all tests; one file: `pytest tests/test_api.py`. The API tests need Postgres (they create a test database).
- `python manage.py check`              Django system check (quality gate with pytest)
- `python manage.py pipeline agents`    list the runtime agents (no cost)
- `python manage.py pipeline run <projectId> <documentId> [--auto-approve] [--regenerate]`   CALLS THE LLM unless the document already has cases
- `docker compose up -d`                local Postgres 16
- DANGEROUS, never unless asked: `python manage.py reset_data --yes`, `python manage.py flush`

## Hard rules
1. **Stage rule** (`tests/test_architecture.py`): a stage's package `__init__.py` is its only public API; stages use only lower numbers
   (01 <- 02 <- 03 <- 04 <- 05); `api/` and `orchestrator/` import `qa_engine.sNN_name` only; `shared/` imports nothing above it.
2. **Contract-first**: shapes in `shared/contracts/` (Pydantic) first; endpoints in `docs/api-contract.md`. The JSON the UI sees must not change shape.
3. **Never trust LLM output**: validate before any DB write. The AI never writes locators.
4. **AI only where needed**: only the Test-case agent / stage 03 calls an LLM (plus the discovery engine's planner inside stage 01), skipped when cases exist, never auto-retried.
5. **Stage 01 is the teammate's engine**: `qa_engine/s01_locator_discovery/discovery-engine/` is copied unchanged and runs as a subprocess of its `main.py`.
   Change it only under its own rules (`qa_engine/s01_locator_discovery/docs/ENGINE-RULES.md`). Read its output only through `service.py` / `read_pages.py`.
   Ask before crawling any environment; never crawl or run tests against production; exploration must not change data.
6. **Traceability**: every test case has at least one `requirementCode`.
7. **No secrets**: never read, print or commit `.env*` (except `.env.example`), `auth_state.json` or `knowledge.db` contents; never log keys, passwords or raw BRD text. Passwords are stored AES-GCM encrypted (`APP_SECRET`).
8. **Done means** `pytest` and `python manage.py check` pass, and `PROGRESS.md` (plus `docs/api-contract.md` for endpoint changes, `DECISIONS.md` for non-obvious choices, `AGENTS.md` for agent changes) is updated.

## Conventions
Config only from `shared/config.py`; thin views (`parse(Model, body)` -> one stage function -> `ok(data)`); errors raised as `AppError`
subclasses become `{ success: false, error: { code, message } }`; JSON keys stay camelCase (models map with `db_column`);
orchestrator tests use fake tools; unit tests need no DB, LLM key or browser.

## Working with agents
Development agents: `backend-architect` (read-only plans), `locators-dev`, `test-generation-dev`, `scripts-dev`, `execution-dev`, `orchestrator-dev`, `backend-dev`. Commands: `/plan`, `/new-feature`, `/change-feature`, `/fix-pipeline`, `/handoff`, `/team`.
Human gates: approve every plan and diagnosis before code is edited. Agents never commit or push.
Start of every session: read `PROGRESS.md`. End of every task: update it.

@PROGRESS.md
