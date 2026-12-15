# Epigee AI QA: backend (Python / Django)

The API and the **runtime multi-agent pipeline** of Epigee AI QA. It runs Python, Django and LangGraph and serves the same
HTTP API as the earlier Express/TypeScript version, so the React UI in `../frontend` works unchanged.

```
BRD / user manual + DB schema + screenshots (locators are found by discovery)
   │
   ▼  1 Test-case agent   (AI)          stage 03   validated, traceable test cases
   ▼  2 Review agent      (person)      stage 03   approve
   ▼  3 Locator agent     (person)      stage 02   locators FOUND by discovery (stage 01, no LLM) and stored in the database + app URL + test login (database)
   ▼  4 Script agent                    stage 04   pytest-playwright project
   ▼  5 Execution agent                 stage 05   results + HTML report
```
The orchestrator is a LangGraph graph. It runs these agents in order, pauses when a person is needed (a LangGraph
`interrupt`) and continues when they act. Stage 01 is the teammate's discovery engine, included as is in
`qa_engine/s01_locator_discovery/discovery-engine/`.

## Run it
Needs Python 3.12+, Docker (for Postgres) and Chromium for Playwright.
```
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium            # once
cp .env.example .env                   # first time only: DATABASE_URL, APP_SECRET, LLM_PROVIDER (gemini | openrouter | mock), keys
docker compose up -d                   # Postgres 16
python manage.py migrate --fake-initial  # adopts the existing Prisma database (or creates a new one)
python manage.py runserver 4000        # API on http://localhost:4000
```
Then start the UI in `../frontend` (`npm install && npm run dev`, http://localhost:5173).

**Already have data from the TypeScript version?** Point `DATABASE_URL` at the same database and keep the same
`APP_SECRET`. `migrate --fake-initial` marks the existing tables as present and only adds missing columns. Your
projects, cases and saved (encrypted) test logins stay as they are.

## Crawling an application (stage 01)
On the **Connect application** screen, or through the pipeline with "discover locators", the backend runs the teammate's
engine as a separate process. It signs in once with the saved test login, explores each page without changing
data, and keeps only validated locators. The results go into the project's locator file. The engine's action planner uses
an LLM (`DISCOVERY_LLM_PROVIDER=ollama` with a local Ollama, or `gemini`). Without one, discovery still works, but pages
are only partly explored. Only crawl test environments, never production.

## Use the pipeline
- **UI**: open a feature -> **Pipeline** tab -> Run pipeline.
- **Terminal**: `python manage.py pipeline agents`, or
  `python manage.py pipeline run <projectId> <documentId> [--auto-approve]`.
- **API**: `POST /api/projects/:id/pipeline/runs` (see `docs/api-contract.md`).

## Check it
`pytest` (56 tests: orchestrator, contracts, generation, registry, scripts, runs, the API on a test Postgres, architecture rules)
and `python manage.py check`.

## Read next
| File | What it tells you |
|---|---|
| `AGENTS.md` | development agents vs runtime agents, the pipeline, how to add an agent |
| `ARCHITECTURE.md` | folders, rules, where data lives, where AI is called |
| `PROGRESS.md` | current state and next steps |
| `DECISIONS.md` | why things are the way they are |
| `CLAUDE.md` | rules for Claude Code in this folder |
| `docs/api-contract.md`, `docs/AI_INTEGRATION.md` | endpoints; LLM setup and security |
| `qa_engine/s01_locator_discovery/docs/` | the teammate's engine: architecture, data contract (schema 1.2), how to run it |
