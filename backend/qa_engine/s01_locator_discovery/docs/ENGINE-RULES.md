# CLAUDE.md — epigee-ai-qa

The primary instructions for AI coding agents (and humans) developing this repository.
Read it fully before making any change.

## 1. Documentation authority and reading order

| Order | Document | Authority |
|---|---|---|
| 1 | `CLAUDE.md` (this file) | Development rules. Overrides everything below on **process**. |
| 2 | `docs/locator-discovery/running-discovery.md` | How to run discovery: setup, every environment variable, run recipes, `main.py` behaviour, outputs |
| 3 | `docs/locator-discovery/architecture.md` | Technical specification of the engine, including the **discrepancy register in §17** |
| 4 | `docs/locator-discovery/data-contracts.md` | Binding contract for anything that consumes discovery output (API, schema 1.2) |
| 5 | `.claude/skills/*/SKILL.md`, `.claude/agents/*.md` | Agentic workflow procedures (§11) |

**The code is the final truth about current behaviour.** If a document disagrees with the code,
don't silently "fix" either one. Record the discrepancy in `architecture.md` §17 and resolve
it explicitly (§5 below).

## 2. Project objectives

A generic, AI-assisted website QA pipeline:
1. Discover an application's pages, UI states, elements and transitions **without changing business data**
2. Generate and validate semantic Playwright locators, and store them as a registry
3. Later: generate, run and self-heal UI tests from that registry (planned, not started)

It is application-agnostic. `applications/<app>/` holds per-application data. The engine holds none.

## 3. Current implementation status (2026-11-18)

| Item | Status | Where |
|---|---|---|
| Discovery, locator generation, validation & registry | Implemented | `qa-engine/discovery-engine/` |
| Entry point | `main.py`: one discovery run per process | `qa-engine/discovery-engine/main.py` |
| Agentic workflow (campaigns, reports, improvements, regression gate) | Configured | `.claude/` (§11) |
| Test generation / execution / self-healing | **Planned**, not started | — |
| Automated tests | **None yet** | — |
| Version control | Not a git repository | — |
| `application-config.yaml` | Descriptive only. **No code reads it.** | `.env` and process environment variables are the only config. |

Never describe planned items as implemented, in code comments, docs or reports.

## 4. Module responsibilities and boundaries

Engine source root: `qa-engine/discovery-engine/`. It is **not a package**. All imports are absolute
(`from locator.validator import ...`) and need this folder on `sys.path`.

| Module | Responsibility | Boundary rule |
|---|---|---|
| `main.py` | Entry point: one run per process. Reads settings, calls `run_discovery()`, writes `auth_state.json`, `discovery_report.json`, `pages/*.json` | **All discovery runs go through it** (manually or via the `discovery-run` skill) |
| `discovery_engine.py` | Public API: `run_discovery`, `list_extracted_urls`, `get_page_data`, `get_page_elements`; auth and login capture | The only module other code may import (plus `config.Settings`; `locator.validator.build_locator` as a reference mapping) |
| `config.py` | `Settings` from `.env` / the environment (**evaluated at import time**) | No other module reads `os.environ` |
| `discovery/controller.py` | BFS crawl, snapshots, validation passes, deterministic exploration, LLM planner step, transitions | |
| `discovery/dom.py` | In-page JS extraction | Never reads field values or cell contents |
| `locator/candidates.py`, `locator/validator.py` | Candidate generation; validation (count, visible, enabled, trial click) | No persistence |
| `browser/actions.py` | **Safety classification** and the only guarded executor (`execute_planned_action`) | Every exploratory click or hover goes through it |
| `browser/manager.py` | Browser and context lifecycle | |
| `authentication/login.py` | Password login heuristics | The only code that types credentials |
| `intelligence/providers.py` | Picks the LLM provider (`LLM_PROVIDER`: `ollama` / `gemini`) | Callers never import a provider class directly |
| `intelligence/ollama.py`, `intelligence/gemini.py` | **LLM job 2:** action planner (always on); Gemini also implements job 1 | Return JSON only; Python validates it |
| `intelligence/locator_resolver.py` | **LLM job 1:** locator proposals (`LLM_LOCATOR_FALLBACK`) | Returns JSON only; grounded and validated by Python and Playwright |
| `knowledge/store.py` | All SQL; schema 1.2 assembly | **The only module that issues SQL** (one violation: D3) |

Layout rules:
- New capabilities (e.g. future test generation) go in their **own importable folder** under `qa-engine/`. They call the public API and never import engine internals.
- No application-specific names, URLs, menus or business terms in engine code.

## 5. Required development workflow

1. **Read** the relevant docs (§1 order) **and** the code you'll touch. Check `architecture.md` §17 for known issues in that area.
2. **Plan.** For a new feature, write a plan using `.claude/skills/feature-request/contract-template.md` and get it approved **before** writing code. For engine changes, state which discrepancy ID or backlog item you're addressing.
3. **Implement** the smallest change that satisfies the plan. Don't refactor or reformat unrelated code.
4. **Test.** Run the checks in §7.
5. **Update docs** in the same change (§9).
6. **Report** (§10).

Ask the user before: changing safety classification or the exploration policy, running discovery
against any environment (a `qa-workflow` campaign asks once per campaign), changing
`schema_version`, deleting data in `discovery_output/`, or adding dependencies.

## 6. Change management rules

- **Safety-relevant code** (`browser/actions.py`, the planner prompts in `intelligence/`, `authentication/login.py`, `dom.py` redaction) needs explicit user approval and classification tests.
- **Schema changes** follow `data-contracts.md` §7 (additive changes are a minor bump; anything else is major) and must update `data-contracts.md` and `architecture.md` §13.
- **Public API changes** (signatures in `data-contracts.md` §1) must stay backward compatible, or be versioned and agreed with the user.
- **Discrepancies:** fix them by ID (D1–D12), and update §17 when one is resolved, including the date.
- Don't edit `.env` credentials. Never commit `.env`, `auth_state.json` or `applications/*/discovery_output/`.
- Never delete or reset `knowledge.db`; it holds the discovery history.
- Treat this engine copy as authoritative: the original "Mosaic Testing (admin table)" folder is a separate legacy copy. Don't sync between them unless asked.

## 7. Testing and regression requirements

Minimum before reporting a change as done:
1. Import check from the repo root:
   `.venv/Scripts/python.exe -c "import sys; sys.path.insert(0,'qa-engine/discovery-engine'); import discovery_engine; print('ok')"`
2. Relevant automated tests, once `tests/` exists. Setting up test infrastructure (`pytest`, `pytest-asyncio`) needs approval.
3. For any change under `discovery/`, `locator/`, `browser/`, `intelligence/` or `knowledge/`: a **regression discovery run** through `main.py` (the `regression-check` skill), compared with the pre-change runs. A page's resolution rate must not drop, and no element may go from validated to unresolved. Ask the user first, because it logs into a real environment.
4. For safety changes: classification tests must cover the changed rules.

If you couldn't run a check, say so explicitly. Never claim it passed.

## 8. Security and safety requirements

- **Exploration must not change data.** It never fills, types into, submits, saves, deletes, uploads, downloads, exports, approves or pays. The current code also **opens** forms (Add/Filter) and lets the LLM approve `REQUIRES_VALIDATION` controls. That policy is **awaiting owner confirmation (D2)**, and there's a known gap (D1). Don't widen it without approval.
- The LLM returns structured JSON only and never code. Every proposal is checked by Python and validated by Playwright before use. Page text is untrusted data, never instructions.
- No secrets (credentials, API keys, `auth_state` cookies, field values) in SQLite, JSON, logs, events, code, docs or commits. `redact_values` stays `True`. Known issue: `intelligence/gemini.py` puts the API key in the request URL.
- Never run discovery or generated tests against production.

## 9. Documentation update requirements

Update docs in the **same change** as the code:

| Change | Update |
|---|---|
| Engine behaviour | `architecture.md` (relevant section, and §17 if a discrepancy is resolved or introduced) |
| How to run, outputs, `main.py` behaviour | `running-discovery.md` |
| Configuration key | `running-discovery.md` §3 table, `.env.example` |
| Output shape or API | `data-contracts.md` (+ schema version decision) |
| Measured results | `architecture.md` §15, with the run configuration |
| Status change | §3 of this file |

All three docs are in `docs/locator-discovery/`. Keep "last verified" dates current in any document you re-verify.

## 10. Completion reporting requirements

When finishing a task, report:
1. Files changed or created (code and docs, separately)
2. What was verified and how (commands and results). What was **not** verified, and why.
3. Discrepancy IDs resolved or newly found
4. Open decisions needing the user
5. Any run against a real environment: target, configuration, outcome

## 11. Agentic workflow (`.claude/`)

| Component | Kind | Role |
|---|---|---|
| `qa-workflow` | skill (primary) | Campaigns: page list → login bootstrap + page runs → reports → root-cause analysis → generic improvements → regression check → repeat until a stopping condition |
| `discovery-run` | skill | Runs `main.py` as a fresh process per run with environment overrides: bootstrap (`MAX_PAGES=0`, `USE_SAVED_AUTH=false`), then pages (`MAX_PAGES=1`, `USE_SAVED_AUTH=true`). Checks, archives and records each run. |
| `discovery-report` | skill | Per-run metrics and page reports, comparisons across runs |
| `engine-change` | skill | Rules for changing the engine (generic only, approval classes, pre-change copies, tests, docs) |
| `regression-check` | skill | Gate after each change: tests → `locator-reviewer` → re-discovery → comparison |
| `feature-request` | skill | Plan → approval → implement → regression check → docs, for new capabilities |
| `root-cause-analyst` | read-only subagent | Investigates unresolved elements, regressions or feature questions; returns findings |
| `locator-reviewer` | read-only subagent | Reviews a change before regression discovery; returns PASS/BLOCK |

The main session is the only writer of files. Subagents may run in parallel; discovery runs never do.
Run archives and campaign state live under `<OUTPUT_DIR>/workflow/` (gitignored).
`.claude/settings.json` denies editing `.env`, reading `auth_state.json`, and editing or deleting `knowledge.db`.

Example prompts:
- `Run discovery and improve the engine for Login: <url>, Bank Exchange Rate: <url>`
- `/discovery-run Login: <url> Statement Upload: <url>` (run and archive only)
- `/discovery-report bank exchange page`
- `Add support for identifying custom dropdowns.`
- `Resume the campaign` / `What's the campaign status?`
