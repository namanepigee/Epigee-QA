# Epigee AI QA

Monorepo for Epigee AI QA: upload a BRD (or user manual) with an optional DB schema and screenshots, and the platform discovers locators (`s01`), builds a locator registry (`s02`), generates test cases with an LLM (`s03`), lets a human approve them, generates `pytest-playwright` scripts (`s04`), and runs them (`s05`).

```
epigee-ai-qa/
├── CLAUDE.md          Unified monorepo rules & entry point for AI agents
├── AGENTS.md          Map of runtime pipeline agents + development agents
├── package.json       Root workspace scripts (dev, test, check, build)
├── .claude/           Root Claude Code guardrails
├── docs/reference/    Reference manuals & source PDFs
├── backend/           Python + Django API, qa_engine (s01–s05), LangGraph orchestrator
└── frontend/          React 19 + TypeScript + Vite 6 dashboard
```

Each sub-package (`backend/`, `frontend/`) keeps its own scoped docs (`CLAUDE.md`, `AGENTS.md`, `ARCHITECTURE.md` / `DESIGN.md`, `DECISIONS.md`, `PROGRESS.md`).

## The pipeline (runtime multi-agent orchestration)
```
                    Orchestrator (backend/orchestrator, the supervisor)
 1 Test-case agent  ->  2 Review agent  ->  3 Locator agent  ->  4 Script agent  ->  5 Execution agent
   LLM (only AI)        waits for you        waits for the        Playwright          runs, results,
   skipped if cases     to approve           locator file,        project             report
   already exist                             URL and login
```
- The **locator file is optional** for generating test cases; it is required only before scripts. It can be uploaded by hand, or crawled from the running application by the v2 discovery engine in `backend/qa_engine/s01_locator_discovery`.
- **AI is used once**, by the Test-case agent, and not at all when the document already has test cases.
- A run **pauses** when it needs a person and **continues** when they act (Pipeline screen buttons).

## Setup & Run
```bash
# Backend
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt \
           && playwright install chromium && docker compose up -d \
           && python manage.py migrate --fake-initial

# Frontend
cd ../frontend && npm install

# From monorepo root
cd ..
npm run dev:backend    # API on http://localhost:4000
npm run dev:frontend   # UI on http://localhost:5173
```
Open http://localhost:5173, create a project and a feature, upload a BRD, open the feature's **Pipeline** tab and press **Run pipeline**.

## Monorepo checks
```bash
npm run check          # Django system check + TypeScript check
npm run test           # Backend pytest + Frontend vitest
```
