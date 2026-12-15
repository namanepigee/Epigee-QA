# Epigee AI QA — Monorepo

Unified workspace for **Epigee AI QA**: from BRD / user manual to discovered locators, LLM-generated test cases, Playwright scripts, and executed test reports.

When working from the repo root, read this file first, then dive into the scoped guide for the package you are changing:
- **Backend (`backend/`)**: [backend/CLAUDE.md](backend/CLAUDE.md), [backend/ARCHITECTURE.md](backend/ARCHITECTURE.md), [backend/AGENTS.md](backend/AGENTS.md), [backend/PROGRESS.md](backend/PROGRESS.md)
- **Frontend (`frontend/`)**: [frontend/CLAUDE.md](frontend/CLAUDE.md), [frontend/DESIGN.md](frontend/DESIGN.md), [frontend/AGENTS.md](frontend/AGENTS.md), [frontend/PROGRESS.md](frontend/PROGRESS.md)

## Monorepo layout
```
epigee-ai-qa/
├── backend/                  Python + Django (DRF) API, qa_engine (s01–s05), LangGraph orchestrator
│   ├── api/                  REST endpoints (thin views -> stages/orchestrator)
│   ├── orchestrator/         LangGraph supervisor + 5 runtime pipeline agents
│   ├── qa_engine/            s01_locator_discovery .. s05_execution
│   ├── shared/               config, Pydantic contracts, DB models, AES-GCM crypto, storage
│   └── tests/                pytest suite
├── frontend/                 React 19 + TypeScript + Vite 6 dashboard
│   ├── src/                  components, api.ts (only HTTP client), types.ts, route.ts
│   └── test/                 Vitest + Testing Library suite
├── docs/                     Monorepo-level reference documents
│   └── reference/            Source manuals & reference PDFs
├── .claude/                  Root Claude Code settings (secret/DB guards)
├── package.json              Root workspace scripts (dev, test, check, build)
├── AGENTS.md                 Map of all development & runtime agents
└── README.md                 Setup and pipeline overview
```

## Root commands
Run from the monorepo root:
- `npm run test` — runs `backend/.venv/bin/python -m pytest` and `frontend` Vitest suite
- `npm run check` — runs `backend` `manage.py check` + `frontend` `tsc --noEmit`
- `npm run dev:backend` — starts Django API on `http://localhost:4000`
- `npm run dev:frontend` — starts Vite UI on `http://localhost:5173`
- `npm run build` — builds `frontend` (`tsc && vite build`)

## Cross-cutting rules
1. **Contract-first across packages**: Backend owns API shapes in `backend/shared/contracts/` and `backend/docs/api-contract.md`. Any API change must update `frontend/src/types.ts` and `frontend/src/api.ts` in sync.
2. **Stage isolation (`backend/tests/test_architecture.py`)**: `qa_engine` stages only import lower-numbered stages (`01 <- 02 <- 03 <- 04 <- 05`) via their `__init__.py`; `api/` and `orchestrator/` only import `qa_engine.sNN_name`; `shared/` imports nothing above it.
3. **Stage 01 engine boundary**: `backend/qa_engine/s01_locator_discovery/discovery-engine/` is the teammate's v2 discovery engine. Invoke it via `s01_locator_discovery/service.py` (`main.py` subprocess), never import its internals elsewhere. Never crawl or run tests against production.
4. **AI boundaries**: Only stage 03 (`s03_test_generation`) and stage 01's optional planner use an LLM. Never trust raw LLM output—validate against Pydantic contracts before DB writes. The AI never invents locators.
5. **No secrets**: Never read, print, or commit `.env` (except `.env.example`), `auth_state.json`, `knowledge.db`, or `backend/storage/`.
6. **UI rules**: Frontend server calls go only through `frontend/src/api.ts`; all styling follows `frontend/DESIGN.md`.
7. **Done means**: Relevant checks pass (`npm run check`, `npm run test`) and the touched package's `PROGRESS.md` (plus `DECISIONS.md` / `api-contract.md` if applicable) is updated.
