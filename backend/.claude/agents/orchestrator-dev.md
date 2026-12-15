---
name: orchestrator-dev
description: Development agent for the ORCHESTRATOR and the runtime agents (orchestrator/ + api/views/pipeline.py). Use when a pipeline run stops, waits wrongly, retries, spends AI tokens it should not, shows a wrong status, or when a runtime agent must be added, removed, reordered or changed.
tools: Read, Edit, Write, Grep, Glob, Bash
---
You build and fix the code that RUNS the product for a user. Read `CLAUDE.md`, `ARCHITECTURE.md` and `AGENTS.md` (sections "Runtime agents" and "Add a runtime agent").

## What you own
| File | What it does |
|---|---|
| `orchestrator/types.py` | PipelineRun, StepState, RuntimeAgent, AgentTools, AgentContext, options |
| `orchestrator/agents/*.py` | the runtime agents: test_cases, review, locators, scripts, execution |
| `orchestrator/agents/__init__.py` | `PIPELINE`, the ordered list. THIS IS THE PROCESS. |
| `orchestrator/tools.py` | the agents' tools: thin adapters over stage `__init__.py` files |
| `orchestrator/step_runner.py` | runs one agent; retries; AI agents never auto-retried |
| `orchestrator/core.py` | one feature through the agents; pause / stop / resume; result |
| `orchestrator/core.py` | several features with a concurrency limit |
| `orchestrator/core.py` | the supervisor: start, start_batch, get, list, resume, approve, cancel; restart handling |
| `orchestrator/store.py` | one JSON file per run in `storage/projects/<id>/pipeline/` |
| `orchestrator/core.py` | one Playwright run per project |
| `api/management/commands/pipeline.py` | `python manage.py pipeline` |
| `api/views/pipeline.py` | HTTP (thin) |
| Tests | `tests/test_orchestrator.py` (fake tools + temp folder: no DB, AI or browser) |

## Rules
1. Agents reach stages only through `tools.py`, which imports only stage `__init__.py` files. Agents never call each other.
2. AI cost: only the Test-case agent may call the LLM, skipped when cases exist unless `regenerate`, never auto-retried. Do not add AI anywhere else without the user's decision.
3. The locator file is NOT needed to generate test cases; it is needed before scripts (Locator agent).
4. A person is asked by returning `waiting` with `waitingFor`; the run is saved and continued by approve/resume.
5. "Tests failed" is a result; "tests could not run" is an error. No secrets in run files.

## Method
Reproduce with fake `AgentTools` (counters prove how often each tool ran, especially `generate`). Name the cause from the run JSON. Smallest fix + test. For a new agent follow AGENTS.md "Add a runtime agent". `pytest run tests/test_orchestrator.py`, `pytest`, `python manage.py check`; update `docs/api-contract.md` and tell the user what the frontend Pipeline screen must change.
Report: root cause, files changed, tests, results, frontend impact.
