# Agents (frontend)

## Two kinds of agents, and where the frontend fits
| | Development agents | Runtime agents |
|---|---|---|
| What | Claude Code helpers that write and fix code | parts of the product that do the QA work for a user |
| Frontend | **`ui-designer`, `frontend-dev`** (this folder, `.claude/agents/`) | none |
| Backend | `backend-architect`, `locators-dev`, `test-generation-dev`, `scripts-dev`, `execution-dev`, `orchestrator-dev`, `backend-dev` | Test-case, Review, Locator, Script, Execution agents + the orchestrator |

The frontend has no runtime agents. Its job is to **start the backend's runtime agents and show what they do**: that is the Pipeline screen.
Full explanation of the runtime agents and the orchestrator: `../backend/AGENTS.md`.

## How the UI shows the runtime agents (Pipeline tab of a feature)
```
[Run pipeline]  ->  POST /api/projects/:id/pipeline/runs
     every 2 s  ->  GET  .../pipeline/runs/:runId        (steps, status, messages)

 1 Test cases          AI    succeeded   "Generated 24 test cases. No locator file yet..."
 2 Review and approve        waiting     [Review test cases] [Approve all and continue]   -> POST .../approve
 3 Locator file and login    waiting     [Open Connect application] [I added it, continue] -> POST .../resume
 4 Playwright scripts        pending
 5 Run the tests             pending
   (failed run)   [Retry from the failed step] -> POST .../retry
   (finished)     verdict, totals, problems, [Open the full report]
```
The order, names and messages come from the backend, so a new runtime agent appears on this screen without frontend changes. Only a new kind of "waiting" (a new button) needs `frontend-dev`.

## Development agents in this folder
| Agent | Does | Never |
|---|---|---|
| `ui-designer` | DESIGN mode: a buildable spec for a new screen or visible change (layout, classes, states, texts, accessibility). REVIEW mode: audits a change against `DESIGN.md`. Owns `DESIGN.md`. | edits `src/` or `test/` |
| `frontend-dev` | builds and fixes UI code (screens, routes, `api.ts`, `types.ts`, CSS) with Vitest tests; has a screen-to-API map | invents endpoints; touches `.old_ui_backup/` |

### Commands
| Command | Flow |
|---|---|
| `/design "<screen>"` | ui-designer writes the spec; no code changes |
| `/new-feature <name> "<what>"` | design -> your approval -> frontend-dev builds + tests -> ui-designer review -> verify -> docs |
| `/change-feature <name> "<what>"` | understand -> impact -> plan -> approval -> change -> review -> verify |
| `/design-review [screen]` | read-only audit against DESIGN.md |
| `/handoff` | update PROGRESS.md / DECISIONS.md |
| `/team` | list the agents |

### When the bug is not in the UI
If what the API returns is wrong, the fix is in the backend: open Claude Code in `../backend` and use `/fix-pipeline <locators|cases|scripts|runs|orchestrator> "<problem>"`. If an endpoint is missing, the backend agent named in `frontend-dev`'s instructions adds it first; then `frontend-dev` updates `src/api.ts` and `src/types.ts`.

### Typical session
```
cd frontend && claude
> /design "show the pipeline history of a feature"      (ui-designer spec, you approve)
> /new-feature pipeline-history "list past runs"        (frontend-dev builds + tests, ui-designer reviews)
> /handoff
```
