# Epigee AI QA — Agents Overview

This monorepo has two distinct kinds of agents: **Development Agents** (help developers build and maintain code) and **Runtime Pipeline Agents** (execute the QA pipeline for end users).

## 1. Runtime Pipeline Agents (`backend/orchestrator/`)

Orchestrated by a LangGraph supervisor (`backend/orchestrator/`), visible live on the frontend **Pipeline** screen:

| Order | Agent | Responsibility | Human Gate / Notes |
|---|---|---|---|
| 1 | **Test-case agent** | Generates test cases from BRD / user manual (`s03_test_generation`) | Uses LLM; skipped if cases already exist |
| 2 | **Review agent** | Pauses for human review & approval of test cases | Waits for user action in UI |
| 3 | **Locator agent** | Ensures locator registry is populated (`s01_locator_discovery` + `s02_locator_registry`) | Waits for locator file / URL + credentials |
| 4 | **Script agent** | Generates `pytest-playwright` test scripts (`s04_script_generation`) | Pure code, no LLM |
| 5 | **Execution agent** | Runs Playwright suite & collects report (`s05_execution`) | Pure execution + classification |

For full runtime agent details, run `cd backend && .venv/bin/python manage.py pipeline agents` or read [backend/AGENTS.md](backend/AGENTS.md).

## 2. Development Agents

| Scope | Location | Agents | Slash Commands |
|---|---|---|---|
| **Backend** | [backend/.claude/agents/](backend/.claude/agents) | `backend-architect`, `locators-dev`, `test-generation-dev`, `scripts-dev`, `execution-dev`, `orchestrator-dev`, `backend-dev` | `/plan`, `/new-feature`, `/change-feature`, `/fix-pipeline`, `/handoff`, `/team` |
| **Frontend** | [frontend/.claude/agents/](frontend/.claude/agents) | `ui-designer`, `frontend-dev` | `/design`, `/new-feature`, `/change-feature`, `/design-review`, `/handoff`, `/team` |
| **Root** | [.claude/settings.json](.claude/settings.json) | Shared secret & runtime-data guardrails across the monorepo | — |

See [backend/AGENTS.md](backend/AGENTS.md) and [frontend/AGENTS.md](frontend/AGENTS.md) for detailed agent responsibilities.
