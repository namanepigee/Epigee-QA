---
description: Build a NEW frontend feature (design, approval, build, design review, tests, docs)
argument-hint: <feature-name> "<what it should do>"
---
New feature: $ARGUMENTS

Do not commit. Stop and ask if anything is ambiguous.
1. Read `PROGRESS.md`, `CLAUDE.md`, `DESIGN.md`, `AGENTS.md`.
2. DESIGN with @agent-ui-designer (DESIGN mode). Confirm every API method exists in `../backend/docs/api-contract.md`; if not, STOP and name the backend agent that must add it. Show the spec and WAIT for approval.
3. BUILD with @agent-frontend-dev: types and api first, then component, route, App wiring, plus Vitest tests.
4. REVIEW with @agent-ui-designer (REVIEW mode); fix must-fix findings via frontend-dev.
5. VERIFY: `npm test`, `npx tsc --noEmit`.
6. DOCS: `PROGRESS.md`; `DECISIONS.md` for non-obvious choices; `DESIGN.md` for new patterns.
7. Summary: files changed, results, what to check in the browser.
