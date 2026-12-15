# Agents (backend)

This project has **two kinds of agents**. They have nothing to do with each other except that one team builds the other.

| | Development agents | Runtime agents |
|---|---|---|
| What | Claude Code helpers that WRITE AND FIX CODE | parts of the PRODUCT that DO THE QA WORK for a user |
| Where | `.claude/agents/*.md` (Markdown instructions) | `orchestrator/agents/*.py` (Python) |
| Who uses them | you, the developer, while building | the end user, every time they press "Run pipeline" |
| Started by | a prompt or a command in Claude Code (`/fix-pipeline ...`) | the orchestrator (UI button, API, CLI) |
| Cost | your Claude Code usage | the product's LLM calls (Gemini), only in the Test-case agent |
| Names end with | `-dev` / `-architect` | `agent` (Test-case agent, Review agent, ...) |

One rule ties them together: **one stage folder = one development agent = one runtime agent.**

| Stage folder | Development agent (builds it) | Runtime agent (runs it) | AI at runtime |
|---|---|---|---|
| `qa_engine/s01_locator_discovery` | teammate's engine (his own workflow); our wrapper: `locators-dev` | Locator agent (`locatorSource: discovery`) | its action planner (Ollama/Gemini) |
| `qa_engine/s02_locator_registry` | `locators-dev` | Locator agent | no |
| `qa_engine/s03_test_generation` | `test-generation-dev` | Test-case agent, Review agent | **yes** (Test-case agent only) |
| `qa_engine/s04_script_generation` | `scripts-dev` | Script agent | no (optional) |
| `qa_engine/s05_test_execution` | `execution-dev` | Execution agent | no |
| `orchestrator/` | `orchestrator-dev` | the Orchestrator (supervisor) | no |
| `api/`, `shared/`, `shared/db/` | `backend-dev` | none | no |
| (whole backend, read-only) | `backend-architect` | none | no |

The frontend has its own development agents (`frontend-dev`, `ui-designer`) in `../frontend/AGENTS.md`. It has no runtime agents: it only shows what the orchestrator does.

---

## Part 1: Runtime agents (multi-agent orchestration in the product)

### What an "agent" means here
A runtime agent is a small worker with:
- a **goal** (one job, e.g. "turn the BRD into validated test cases"),
- **tools** (the stage functions it may call, e.g. `generate_test_cases`, `count_cases`),
- a **decision rule** (what to do in each situation: run, skip, wait for a person, fail),
- a **memory** it shares with the others: the run record (`storage/projects/<id>/pipeline/<runId>.json`).

Agents never call each other. A **supervisor**, the orchestrator, decides who works next. This is the supervisor + specialist workers pattern of multi-agent systems.

### The team, in pipeline order
```
                       ORCHESTRATOR (supervisor: orchestrator/core.py)
                                         |
   ┌──────────────┬──────────────┬───────┴───────┬──────────────┬──────────────┐
   1 Locator      2 Test-case    3 Review       4 Script       5 Execution
   agent          agent          agent          agent          agent
   stage 02 + 01  stage 03       stage 03       stage 04       stage 05
   no AI          LLM: YES       person gate    no AI          no AI
   discovers the  gets the real  approve all    Playwright     run, results,
   application    screens found  or wait        project        report
```

| # | Agent | File | Goal | Decision rule | Waits for |
|---|---|---|---|---|---|
| 1 | Locator agent | `locators.py` | know the real screens and elements first | `skipLocators` -> skip; no URL / login -> wait (**connection**); locators exist for this URL and no `rediscover` -> reuse; else a crawl is needed: no `testEnvironmentConfirmed` -> wait (**connection**); crawl (stage 01, no LLM, writes to the DB); fails or finds nothing -> wait (**locator-file**) | **connection**, **locator-file** |
| 2 | Test-case agent | `test_cases.py` | requirements -> validated test cases that name real elements | cases already exist and no `regenerate` -> SKIP (no AI); else call the LLM once, giving it the discovered screens and elements. Every case it writes carries its `sources`; inputs that disagree become two linked conflict cases (see DECISIONS 2026-11-26) | nothing |
| 3 | Review agent | `review.py` | only accepted cases are automated | all approved -> go; `approval: auto` or user pressed Approve -> approve, go; else wait | **approval** |
| 4 | Script agent | `scripts.py` | one pytest-playwright project | build; unmatched steps become listed gaps; 1 automatic retry | nothing |
| 5 | Execution agent | `execution.py` | run it and report | run under the per-project lock; test failures are a result, "could not run" is an error | nothing |

**Discovery runs first (changed 2026-11-19).** The AI that writes the test cases is given the real screens and elements, so its steps name real things, and the mapping afterwards only confirms them. Discovery logs in for real, so it never starts without `testEnvironmentConfirmed`. Existing locators for the same application URL are reused. If discovery cannot work, the person can continue without locators (`skipLocators`): the cases are then written from the BRD alone and the scripts list the steps that could not be matched.

### The parent chain (who calls whom)
```
Orchestrator  (core.py)              creates the run, starts / resumes / approves / cancels, survives restarts; batches: max 2 features at a time
 └ LangGraph graph (graph.py)        one node per agent in PIPELINE order; "waiting" -> a wait_<id> node calls interrupt();
    │                                Approve / Resume continue it (Command(resume=...)); "failed" -> END
    └ step runner (step_runner.py)   one agent: status, message, time, retries (AI agents: never retried)
       └ runtime agent               does its job with its tools (tools.py -> qa_engine.<stage> package API)
```
The run JSON file stays the source of truth. LangGraph's checkpointer only holds a live pause, so after a restart a
waiting run is resumed from its first unfinished agent and finished agents are skipped.
(The team lead's sketch called these application / module / step runners. Here application = project and module = feature, the words the product and the UI already use.)

### A run, step by step (example)
1. User fills the New feature screen (application URL + test login, confirms a test environment, uploads the BRD) -> **Start**.
2. Locator agent: no locators yet -> crawls the application (no AI, nothing submitted): "Discovered 3 screens with 26 elements." (A later feature of the same application: "Reused the locators already discovered", no crawl.)
3. Test-case agent: no cases yet -> calls the LLM once, giving it those screens and elements -> 24 cases whose steps name real elements.
4. Review agent: 24 pending -> **waits** (`approval`). The run is saved and nothing runs. The user reviews on the Test cases tab, comes back, presses **Approve all and continue**.
5. Script agent builds the Playwright project (no AI). Execution agent runs it: 21 passed, 2 failed, 1 blocked.
6. The run ends `succeeded` with verdict `failed`, the list of problems, and a link to the HTML report. `aiSteps: ["test-cases"]` shows the only AI call.
If discovery cannot work (wrong login, site down) the run **waits** at step 2 with the reason; the person fixes it and continues, or chooses **Continue without locators**.
Run it again later for the same document: the Test-case agent **skips** (no AI cost) and the run goes straight through.

### Where AI is used (and why nowhere else)
| Agent | AI | Why |
|---|---|---|
| Test-case | yes, once per document version | understanding a BRD needs a language model |
| Review | no | a person decides |
| Locator | no (`LLM_PROVIDER=none` for the crawl) | the crawl uses rules and Playwright validation only |
| Script | no (optional `aiAssertions`) | deterministic code is repeatable and free; an LLM could invent locators |
| Execution | no | pytest-playwright runs the tests |
| Orchestrator | no | the order never changes, so an LLM choosing the next agent would only add cost and randomness |

### Is this "real" agentic AI?
It is an orchestrated multi-agent workflow: a deterministic supervisor and specialist agents, one of which is LLM-powered. That is the recommended design when the order of work is fixed. An agent becomes an LLM loop (the model picks tools until the goal is met) only when its job needs judgement. A future example is repairing a broken locator after a failed run. That would be a new agent added to the list, without changing the others.

### API, CLI and UI
- UI: feature -> **Pipeline** tab (`../frontend/src/components/PipelineScreen.tsx`).
- API: `POST /api/projects/:id/pipeline/runs`, `.../runs/:runId` (`/approve`, `/resume`, `/retry`, `/cancel`), `.../runs/batch`, `GET /api/pipeline/agents`. See `docs/api-contract.md`.
- CLI: `python manage.py pipeline agents` (free) and `python manage.py pipeline run <projectId> <documentId> [--auto-approve] [--sample-locators | --discover-locators]`.

### Add a runtime agent (checklist)
1. Ask `backend-architect` for a plan (`/plan "..."`): goal, tools, decision rule, AI or not, where it goes in the order.
2. The stage work goes in its `qa_engine/<stage>/` folder, exposed through that stage's `__init__.py` (the stage's development agent builds it).
3. `orchestrator-dev`: add the id to `StepId` and the tool to `AgentTools` (`types.py`); wire it in `tools.py`; create `orchestrator/agents/<name>.py`; add it to `PIPELINE` in `agents/__init__.py`.
4. Tests in `tests/test_orchestrator.py` with fake tools: happy path, waiting, failure, and "no AI call when skipped" if it uses AI.
5. Update this file, `ARCHITECTURE.md`, `docs/api-contract.md` if the run shape changed, and the frontend Pipeline screen if it needs a new button.
Example: the Locator agent's `locatorSource: 'discovery'` option calls stage 01 (the teammate's engine) itself instead of waiting for an upload.

---

## Part 2: Development agents (Claude Code, for building the product)

### How they work
- Each is a Markdown file in `.claude/agents/` with a `description` (when to use it), `tools` (what it may do) and instructions (what it owns, its method, its hard rules).
- Claude Code picks one automatically from the description, or you name it: "use the scripts-dev agent to ...", or `@agent-scripts-dev`.
- Each runs in its own context, reads `CLAUDE.md` + the docs, works only in the folders it owns, writes tests with the code, and reports back. They never commit or push.
- `CLAUDE.md` is loaded in every session (rules + `@PROGRESS.md`), so you never repeat project context in prompts.

### The team
| Agent | Owns | Use it when |
|---|---|---|
| `backend-architect` | nothing (read-only) | before building anything non-trivial (`/plan`), and to review a change |
| `locators-dev` | `qa_engine/01-*`, `02-*` | locator file, URL/logins, step matching, merging the teammate's crawler |
| `test-generation-dev` | `qa_engine/03-*` | generated test cases are wrong; prompts, LLM, parsing, review, export |
| `scripts-dev` | `qa_engine/04-*` | Playwright scripts are wrong |
| `execution-dev` | `qa_engine/05-*` | runs fail, hang or report wrongly |
| `orchestrator-dev` | `orchestrator/`, pipeline API | the pipeline stops/waits/retries wrongly; add or change a runtime agent |
| `backend-dev` | `api/`, `shared/`, `shared/db/`, tooling | everything else |

### Commands (saved workflows, `.claude/commands/`)
| Command | What it does |
|---|---|
| `/plan "<idea>"` | architect writes a plan, no code changes |
| `/new-feature <name> "<what>"` | plan -> your approval -> owning agent builds + tests -> verify -> architect review -> docs |
| `/change-feature <name> "<what>"` | understand -> impact -> plan -> approval -> change -> regression |
| `/fix-pipeline locators\|cases\|scripts\|runs\|orchestrator "<problem>"` | diagnose offline -> approval -> fix + test -> verify |
| `/handoff` | write `PROGRESS.md` / `DECISIONS.md` for the next person |
| `/team` | print both teams |

### Typical session
```
cd backend && claude
> /fix-pipeline cases "login BRD produces duplicate negative cases"
  (test-generation-dev reproduces with the mock LLM, shows the cause, waits for you, fixes, adds a test, runs pytest)
> /handoff
```
Human gates: you approve every plan and every diagnosis before code is edited.
