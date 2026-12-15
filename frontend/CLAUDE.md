# Epigee QA: Frontend

React 19 + TypeScript + Vite dashboard for Epigee AI QA. The Pipeline screen starts the backend's runtime agents
(test cases -> review -> locator file -> scripts -> run) and shows them live; the other screens do each step by hand.
The API is `../backend`. **Read `AGENTS.md`** (how the UI relates to the agents) and **`DESIGN.md` before any UI change.**

## Commands (run inside `frontend/`)
- `npm run dev`        Vite on http://localhost:5173 (`/api` proxied to http://localhost:4000; start the backend too)
- `npm test`           Vitest once (jsdom + Testing Library); one file: `npx vitest run test/<name>.test.tsx`
- `npx tsc --noEmit`   typecheck (quality gate; noUnusedLocals/Parameters on)
- `npm run build`      `tsc && vite build`
- `npm run lint`       BROKEN: eslint is not in devDependencies (see PROGRESS.md)

## Stack
React 19, TypeScript strict, Vite 6, `lucide-react`, plain CSS, Vitest 3 + Testing Library + jsdom. No router or state library.

## Where things live
```
src/main.tsx, App.tsx      entry; App owns main state and wires screens
src/route.ts               hash router (#/, #/projects, #/p/:id/features|pipeline|tests|ingest|connect|scripts|results)
src/api.ts                 the ONLY place that calls the backend
src/types.ts               API types (mirror the backend contract)
src/components/*.tsx       *Screen.tsx = screens, *Modal.tsx = dialogs, others = widgets
src/index.css              app styles + design tokens;  src/components/landing.css  landing page styles
README.md AGENTS.md DESIGN.md DECISIONS.md PROGRESS.md   overview, agents, design system (authoritative for UI), decisions, state
test/*.test.tsx            Vitest component tests (jsdom, API mocked)
.claude/                   agents/, commands/, settings.json
```
Ignore: `dist/`, `node_modules/`, `.old_ui_backup/` (old UI, reference only: never edit or import).

## API contract (owned by the backend)
Endpoints: `../backend/docs/api-contract.md`; shapes: `../backend/shared/contracts/v1/` and, for pipeline runs, `../backend/orchestrator/types.ts`. Never guess an endpoint or field.
If one is missing, STOP and say the backend must change first. When the contract changes, update `src/types.ts` and `src/api.ts`.

## Conventions
- Server calls only via `src/api.ts`; never `fetch` in components. Use relative `/api/...` (no hardcoded URLs).
- Function components with typed props. Styling follows `DESIGN.md`: tokens, existing classes, lucide icons.
- New screen = component + `Route` variant and parse/format in `route.ts` + wiring in `App.tsx`.
- Vitest: Testing Library by role/text; `vi.mock('../src/api', ...)`; start with `/** @vitest-environment jsdom */`; no backend needed.

## Hard rules
1. No secrets or `.env` values in frontend code (the browser sees everything).
2. UI changes follow `DESIGN.md`; a new pattern is added there in the same change.
3. Done means `npm test` and `npx tsc --noEmit` pass and `PROGRESS.md` is updated.

## Working with agents
- `ui-designer`: designs before building (`/design`) and audits after (`/design-review`); owns `DESIGN.md`; never edits code.
- `frontend-dev`: builds and fixes UI code with Vitest tests.
- The frontend has no runtime agents; the Pipeline screen shows the backend's. If the API returns something wrong, fix it in `../backend` (`/fix-pipeline`).
Commands: `/design`, `/new-feature`, `/change-feature`, `/design-review`, `/handoff`, `/team`.
Human gates: approve every design and plan before code is edited. Agents never commit or push.
Start of session: read `PROGRESS.md`. After every task: update it and log choices in `DECISIONS.md` (newest first).

@PROGRESS.md
