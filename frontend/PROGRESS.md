# Progress (frontend)

_Update at the end of every task (or run `/handoff`)._

## Current state (2026-11-17)
- Screens: landing, projects, features, **pipeline** (new, default feature tab), tests (history / trace / scenarios), ingest, connect, scripts, results (Dashboard).
- Pipeline screen shows the backend's 5 runtime agents in order (test cases -> review -> locator file -> scripts -> run), live status, and the buttons a waiting run needs (Approve all; Open Connect / I added it, continue; Retry; Cancel). It also lists the agents and which used AI.
- Development agents: `ui-designer` (design + review, owns DESIGN.md), `frontend-dev` (code + tests).
- Verified in a sandbox: `npx tsc --noEmit` clean, `npm test` 50 passed.

## Known issues
- `npm run lint`: eslint is not installed. The typecheck is the gate.
- Pipeline screen not yet checked in a real browser against a running backend.
- `DESIGN.md` section 6 lists known drift (landing literals, Google Fonts).
- `.old_ui_backup/` holds the previous UI (reference only).

## Next steps
1. `npm install`, `npm run dev` with the backend running; open a feature -> Pipeline; run with the sample locator file, then without one.
2. `/design-review PipelineScreen` and fix must-fix findings.

## Log
- 2026-11-26: Source chips on test cases, conflicts pop-up (side by side, keep one version, undo), Coverage matrix tab. `npx tsc --noEmit` clean, `npm test` 60 passed (8 new), `npm run build` ok (run in a Linux copy: the Mac `node_modules` has no Linux binaries). Not yet checked in a real browser against a running backend.
- 2026-11-24: URL + login + screens are per feature (see DECISIONS). `npx tsc --noEmit` clean, `npm test` 52 passed. Not yet checked in a real browser.
- 2026-11-17: Pipeline screen (new order, locator file optional), `ui-designer` agent and `/design`, docs moved to the top of the folder, README / AGENTS rewritten.
- 2026-11-16: Dark mode; `DESIGN.md`; `frontend-dev` with screen map; `design-reviewer` (now `ui-designer`).
