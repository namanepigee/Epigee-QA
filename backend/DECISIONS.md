# Decisions (newest first)

Format: date, title, context, decision, why, affects.

## 2026-11-26: Every test case names its source(s); disagreements between inputs become linked conflict cases
- Context: a person can upload a BRD and/or user manual, screenshots, a DB schema and use cases. Cases came out as one list with no trace of which input produced them, and when two inputs disagreed the model silently picked one.
- Decision: (1) Priority of inputs is BRD and user manual (same level) > screenshots > DB schema > use cases. It decides which input the expected result is taken from; it is written into the system prompt (`generation/sources.py`, module 8) and the user prompt names the inputs that are really present ("INPUTS PROVIDED"). (2) Each case has `sources` (one or more of BRD, User manual, Screenshot, DB schema, Use case). The normalizer drops names of inputs that were not uploaded and falls back to the document, so it is never empty. It is stored as tags `source:<name>` and returned by the API as `sources`; no migration. (3) When two inputs speak about the same item and disagree, the model writes TWO cases (one per version) with the same `conflict` id and one entry in the top-level `conflicts` list. The record (what each input says) lives in the BRD version's `metadata.conflicts`; the cases carry the tag `conflict:<id>`. Several calls of the two-pass run number their own conflicts; `merge_contracts` renumbers them and joins the same item reported twice. (4) Nothing is decided automatically. `POST /api/test-cases/conflicts/resolve` keeps one side (`DOCUMENT` or `OTHER`) and marks the other cases DEPRECATED with a reason `Dropped: conflict C-01 ... [was STATUS]`, or `REOPEN`s (restores them). (5) `GET /api/test-cases/coverage-matrix` shows, per scenario (or requirement), how many cases each uploaded input backs and a status: Covered, Conflict, Not in BRD / manual, Not visible in screenshots, No test case.
- Why: traceable cases, no silent choice between inputs, and the more inputs the person gives the more cases carry several sources. Tags and metadata keep the database and the Test Contract v1 shape unchanged (`conflicts` is an optional new key).
- Affects: `generation/sources.py` (new), `generation/prompts/system_instruction.py`, `generation/contract_normalizer.py`, `contract_parser.py`, `two_pass.py`, `llm/providers/base.py`, `ai_generation.py`, `conflicts.py` and `reports/coverage_matrix.py` (new), `shared/contracts/testcase.py`, `api/serializers.py`, `api/views/test_cases.py`, Excel package (two new columns), frontend.
- Note: "Not visible in screenshots" is a hint, not a defect (a business rule may have no screen); the screenshots may also be incomplete. Matrix and conflicts are per BRD version.

## 2026-11-24: Application URL, logins, screens and discovery belong to a feature
- Context: URL, test login and discovered screens were per project, so every feature of a project shared one application. Each feature has its own URL, credentials and document.
- Decision: `app_connections`, `test_logins`, `discovery_runs` and `locator_screens` hang off `features` (migrations 0004-0006: add nullable, copy each project's rows to every one of its features, then make it required and drop the project column). Stage 02 functions are keyed by `feature_id`; discovery working data moved to `storage/projects/<p>/features/<f>/discovery/`. The `/automation/{registry,connection,discover,remap,...}` endpoints require `?featureId=`. The pipeline requires a feature.
- Why: one setup page per feature (URL + login + document); no cross-contamination between features of one project.
- Affects: `shared/db/models.py`, `qa_engine/s02_*`, `s03` (registry per document's feature), `s04`, `s05`, `orchestrator/`, `api/views/automation.py`, frontend `api.ts`, `route.ts`, Ingest/Application/Login screens.
- Note: a project with no features loses its old project-level connection in the migration (nothing to attach it to). Old engine session files under `projects/<p>/discovery/` are not reused; the first discovery per feature signs in again.

## 2026-11-18: Backend ported to Python + Django + LangGraph; the teammate's engine is stage 01
- Context: the teammate's discovery engine (stage 01) is Python; the rest of the backend was TypeScript. The question "TypeScript vs Python" was open.
- Decision: the whole backend is Python. Django + DRF serve the same API (paths and JSON unchanged, so the React frontend stays as is).
  Django models map onto the existing Prisma tables (`migrate --fake-initial` adopts the database; migration 0002 adds 6 columns Prisma
  created with `db push`). Pydantic replaces Zod. The orchestrator is a LangGraph `StateGraph` (one node per agent, `interrupt()` for human
  gates). Generated tests are pytest-playwright. The engine is copied unchanged into `qa_engine/s01_locator_discovery/discovery-engine/`
  and runs as a subprocess of its own `main.py`.
- Why: one language for the team; stage 01 runs exactly as its author tests it, under his rules (docs in `s01_locator_discovery/docs/`);
  the UI and the existing database keep working.
- Kept: the run JSON file is the source of truth; LangGraph only holds a live pause (`InMemorySaver`). Restart behaviour is the same as before.
- Fixed on the way (also present in the TS version): editing a case after a "preserved approval" regenerate reused a taken version number.
- Affects: everything in `backend/`; `../frontend/src/types.ts` may add `'discovery'` to the `locatorSource` union.

## 2026-11-19: Discovery runs before test-case generation
- Decision: pipeline order is locators -> test cases -> review -> scripts -> run. The test-case AI receives the real screens and elements (this input already existed; it was empty because discovery ran after it).
- Why: steps name real elements instead of guesses. Costs one crawl per application (reused afterwards). Discovery logs in for real, so it requires `testEnvironmentConfirmed`.

## 2026-11-18: Locators live in the database; no upload; no LLM in discovery
- Decision: app URL, logins and discovered locators are stored in PostgreSQL (migration 0003). The locator file upload and sample were removed. Discovery runs the teammate's engine with `LLM_PROVIDER=none` (`DISCOVERY_LLM_PROVIDER`). One UI screen (Application).
- Why: owner request: locators are generated by the program only; discovery must be deterministic and free.

## 2026-11-18: Discovery output enters the locator file only through stage 02
- Decision: stage 01 output (schema 1.2 page documents) is converted by `crawl_import.py` and merged by `discovery.merge_pages`;
  only validated or inferred locators become registry elements; the previous file is kept as `discovery/registry-before.json`.
- Why: one locator format for stages 03-05; the AI still never writes a locator.

## 2026-11-17: Locator file is optional for test generation
- Context: the locator file comes from a teammate's crawler (not merged yet) and is uploaded by hand; test cases do not need it.
- Decision: pipeline order is Test-case -> Review -> Locator -> Script -> Execution. Generation uses the file if present (steps matched immediately); otherwise steps are matched by the Script agent. The Locator agent waits for the file only before scripts.
- Why: users can generate and review test cases on day one; automation waits only for what it really needs.
- Affects: `orchestrator/agents/`, AGENTS.md.

## 2026-11-17: One stage = one folder = one development agent = one runtime agent
- Context: the team lead's sketch had 6 stages (discovery, locator generation, registry, generation, execution, self-healing) and step/module/application runners.
- Decision: 5 stages: `01-locator-discovery` (teammate, placeholder: crawl + generate are one job), `02-locator-registry`, `03-test-generation`, `04-script-generation` (split from execution: different owner, different runtime agent), `05-test-execution`. No self-healing (out of scope). Runners named project / feature / step (the product's own words).
- Why: each folder maps to exactly one development agent and one runtime agent, so ownership and the pipeline read the same way.
- Affects: `qa-engine/`, `.claude/agents/`, `tests/architecture.test.ts`.

## 2026-11-17: Development agents end in -dev
- Decision: `locators-dev`, `test-generation-dev`, `scripts-dev`, `execution-dev`, `orchestrator-dev`, `backend-dev`, plus read-only `backend-architect`. Replaces testcase-writer / test-script-writer / test-implementer / orchestrator-owner.
- Why: the old names sounded like runtime agents ("testcase-writer" sounded like the agent that writes test cases for the user).

## 2026-11-17: Pipeline runs stored next to the project's data; no per-module artifact folders
- Context: the earlier draft wrote `applications/<app>/<module>/{inventory,locators,test-cases,baselines,results}` with copies of stage outputs and YAML snapshots that nothing read.
- Decision: one file per run, `storage/projects/<projectId>/pipeline/<runId>.json`. Stage outputs stay in their one home (DB, `playwright/`, `runs/`); the run file links to them.
- Why: one source of truth for each thing; no stale copies; the project folder already holds its locator file, scripts and runs.

## 2026-11-17: The orchestrator is deterministic; only one agent uses an LLM
- Decision: a fixed supervisor (`orchestrator/index.ts`) runs specialist agents in a fixed order; the Test-case agent is the only LLM user, skipped when cases exist, never auto-retried. TypeScript, same process as the API.
- Why: the order never changes; an LLM supervisor would add cost and randomness. Behind `tools.ts`, a stage could later be replaced (even by a Python service) without touching the agents.
- Resolved 2026-11-18: Python (see above). LLM vendor for future agent loops still open.

## 2026-11-17: Human gates are statuses, not blocking calls
- Decision: an agent that needs a person returns `waiting` (`approval`, `locator-file`, `connection`); the run is saved and continued by approve / resume. Works across restarts and from any screen.

## 2026-11-17: Separate backend/ and frontend/ folders, each self-contained
- Decision: `epigee-ai-qa/backend` and `epigee-ai-qa/frontend`, each with its own README, CLAUDE.md, AGENTS.md, DECISIONS.md, PROGRESS.md and `.claude/`. The backend owns `docs/api-contract.md`. The old `Testing software/` folders are kept untouched as a reference.
- Why: works as one repository or as two.

## 2026-11-16: Stages behind one public index.ts; LLM providers live in stage 03
- Decision: modular monolith; routers thin; providers stay in `03-test-generation/llm/` (they hold stage logic; a shared LLM folder created a cycle).

## 2026-11-16: Rules from the original backend
Contract-first; never trust LLM output; the AI never writes locators; no secrets in logs or files; agents never commit.

## Source check against the document text, backfill, prompt log
- A case's sources are no longer only what the model says: `apply_sources` also adds BRD / User manual when the case's wording (word pairs) is found in the uploaded document text (`sources.supported_by`). Cases generated earlier are corrected once per BRD version by `conflicts.backfill_sources` (flag `metadata.sourcesChecked`), run when the case list or the coverage matrix is opened.
- Every prompt sent to a model is written in full to `backend/logs/llm_prompts.log` (system instruction, user prompt, screenshot descriptions) and summarised in `backend.log`. Turn off with `LOG_LLM_PROMPTS=false`.

## Why tests blocked on the Cash Tracker screen (fixed 2026-11-27)
- Custom dropdown step picked the option with `get_by_text(value, exact=True)` over the whole page; the grid already showed "Barclays", so that cell was clicked and the dropdown never opened (Search stayed disabled). The generated step now always opens the dropdown and looks for the option only in its popup (`s04_script_generation/generator.py`, `_verb_lines`).
- Filter inputs whose caption is plain text above them (Policy No, Transaction Id, Reference No, Receivable Amount) were discovered with no name and no locator. Discovery now reads the nearest caption above the input (`near_label`, `dom.py`) and adds an `xpath_near_label` candidate (`candidates.py`, `validator.py`, `crawl_import.py`). Needs a new discovery run to take effect.
