# Architecture (backend)

## The product in one line
BRD / user manual + DB schema + screenshots (locators come from discovery) -> **LLM test cases** -> human review -> **locators** (found by discovery, stored in the database; never uploaded)
crawled) -> **pytest-playwright scripts** -> **execution** -> results and report.

## Folder map
```
backend/
  qa_engine/                         THE STAGES. Each package's __init__.py is its ONE public API
    s01_locator_discovery/             crawl the app + validated locators   <- the teammate's engine, unchanged
      discovery-engine/                  his code (main.py, discovery_engine.py, ...), run as a subprocess
      docs/                              his architecture, data contract (schema 1.2), run guide, ENGINE-RULES.md
      service.py  read_pages.py          our wrapper: bootstrap login + page runs, read results via his public API
    s02_locator_registry/              app URL + logins (encrypted) and discovered locators in the DATABASE, step mapping, crawl import, discovery merge
    s03_test_generation/               ingest, extract, LLM, validate, review/approve, export     <- the ONLY stage with test-case AI
    s04_script_generation/             approved cases + locator file -> pytest-playwright project (deterministic)
    s05_test_execution/                run pytest, per-case results, HTML report
  orchestrator/                      THE RUNTIME AGENTS and their supervisor (see AGENTS.md)
    agents/                            the five runtime agents + PIPELINE order
    graph.py                           LangGraph StateGraph: one node per agent, wait_<id> nodes (interrupt) for people
    core.py  step_runner.py  tools.py  store.py  types.py
  api/                               Django REST framework: urls.py, views/*.py (thin), errors.py, http.py, management/commands/
  epigee/                            Django project settings, root urls
  shared/                            config.py, contracts/ (Pydantic), db/ (Django models + migrations), storage, utils
  schemas/  fixtures/  tests/
  docs/                              api-contract.md, AI_INTEGRATION.md
  .claude/                           development agents + commands
```
Folder numbers follow the DATA FLOW (a stage may use lower numbers). The RUNTIME ORDER is decided by the orchestrator: the
Locator agent runs after test generation, because the locator file is optional for test cases and only required for scripts.

## Rules (enforced by `tests/test_architecture.py`)
1. A stage's `__init__.py` is its only public API.
2. Stages depend only on lower numbers: 01 <- 02 <- 03 <- 04 <- 05.
3. `api/` and `orchestrator/` import stages only as `qa_engine.sNN_name`; stages never import `api/` or `orchestrator/`.
4. `shared/` imports nothing above it.
5. Nothing outside `s01_locator_discovery/` imports the discovery engine's modules. The engine runs in its own process.

## How stage 01 (the teammate's engine) is integrated
- `s01.service.discover()` runs `discovery-engine/main.py` in a fresh process with a pinned environment, the same way his `discovery-run`
  skill does: a login bootstrap (`MAX_PAGES=0`, saves `auth_state.json`), then the page run (`USE_SAVED_AUTH=true`). An expired
  session triggers one new bootstrap.
- Its output is read only through his public API (`list_extracted_urls`, `get_page_data`) via `read_pages.py`, as schema 1.2 page documents.
- `s02.merge_pages()` converts each page into a registry screen (`crawl_import.py`). Only validated locators are kept; data-like
  names, unnamed icons and shared menu links are skipped. Each crawl keeps `registry-before.json` as an undo copy.
- Per project, his working data (`auth_state.json`, `knowledge.db`, `pages/`, `run.log`) lives in `storage/projects/<id>/discovery/`.
  It is never deleted by the backend and is gitignored.

## Request paths
- **Screen by screen** (existing UI): views in `api/views/` call ONE stage function each (`/documents/:id/generate`, `/automation/spec`,
  `/automation/discover`, `/automation/runs`, ...).
- **Whole pipeline**: `api/views/pipeline.py` -> orchestrator (LangGraph) -> runtime agents -> the same stage functions.

## Data: where things are kept
| What | Where |
|---|---|
| projects, features, documents, requirements, test cases, versions | PostgreSQL (Django models in `shared/db/models.py`; same tables as the Prisma version) |
| uploaded files | `storage/uploads/` |
| app URL, logins (AES-GCM password), discovered screens/elements, discovery runs | PostgreSQL: `app_connections`, `test_logins`, `locator_screens`, `locator_elements`, `discovery_runs` (migration 0003) |
| discovery session + history | `storage/projects/<projectId>/discovery/` (stage 01) |
| pytest-playwright project | `storage/projects/<projectId>/playwright/<feature>/` (stage 04) |
| test runs (results, logs, artifacts) | `storage/projects/<projectId>/runs/<runId>/` (stage 05) |
| pipeline runs | `storage/projects/<projectId>/pipeline/<runId>.json` (source of truth; LangGraph's checkpointer only holds live pauses) |

## Contracts
- Test case: `shared/contracts/` (Pydantic) + `schemas/testcase.v1.json`. Every case traces to a `requirementCode`.
- Locator file: `LocatorRegistry` in `qa_engine/s02_locator_registry/registry.py`. The AI never writes locators.
- Discovery output: schema 1.2, `qa_engine/s01_locator_discovery/docs/data-contracts.md`.
- Pipeline run: `orchestrator/types.py`. HTTP: `docs/api-contract.md`.

## Where AI is called
Stage 03 (Test-case agent or the Generate button); optionally the wording of check lines in stage 04 (`aiAssertions`, off by default);
and the discovery engine's own action planner inside stage 01 (Ollama or Gemini, configured with `DISCOVERY_*`).

## Acceptance (what "working" means)
1. Test cases can be generated before discovery; the Locator agent then runs discovery (no LLM) or waits for the URL/login. *(test)*
2. The LLM is called only by the Test-case agent, skipped when cases exist, never auto-retried. *(test)*
3. Manual approval pauses; Approve continues; auto-approve does not pause. *(test)*
4. Missing URL / login pauses before scripts. *(test)*
5. Failed tests are a result; "could not run" is an error. *(test)*
6. One test run per project at a time; a restart never leaves a run "running" forever. *(test)*
7. All endpoints keep the paths and JSON shapes of the Express version. *(API tests + smoke run)*
8. Crawl -> locator file -> scripts -> run works end to end. *(verified against a local demo app; next: a real QA environment)*
