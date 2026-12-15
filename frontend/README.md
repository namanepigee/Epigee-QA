# Epigee AI QA: frontend

React dashboard of Epigee AI QA. Create a project and a feature, upload a BRD (plus DB schema and screenshots), then open the feature's **Pipeline** tab and press **Run pipeline**. The backend's agents generate test cases (AI), wait for your approval, ask for the locator file, build Playwright scripts and run them; the screen shows each step live.
Every step can still be done by hand on its own screen (Test cases, Connect, Scripts, Dashboard).

## Run it
Needs Node 22 and the backend running on :4000 (`../backend`).
```
npm install
npm run dev        # http://localhost:5173 (/api is proxied to :4000)
npm test           # Vitest
npx tsc --noEmit   # typecheck
npm run build
```

## Screens
| Screen | Route | What it does |
|---|---|---|
| Projects / Features | `#/projects`, `#/p/:id/features` | list and create |
| **Pipeline** | `#/p/:id/pipeline?feature=` | run all steps with the backend's agents; approve, continue, retry |
| Ingest | `#/p/:id/ingest` | upload a BRD / manual, DB schema, screenshots; generate |
| Test cases | `#/p/:id/tests?feature=` | review, edit, approve; versions; traceability; scenarios |
| Connect | `#/p/:id/connect` | application URL, test login, locator file upload |
| Scripts | `#/p/:id/scripts?feature=` | Playwright scripts |
| Dashboard | `#/p/:id/results?feature=` | run tests, results, report |

## Read next
| File | What it tells you |
|---|---|
| `AGENTS.md` | the frontend's development agents and how the UI shows the backend's runtime agents |
| `DESIGN.md` | design system: tokens, classes, page anatomy, status colours |
| `PROGRESS.md` / `DECISIONS.md` | current state; why things are the way they are |
| `CLAUDE.md` | rules for Claude Code in this folder |
| `../backend/docs/api-contract.md` | the endpoints this UI may call |
