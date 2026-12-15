---
description: Build a NEW backend feature (plan, approval, build by the owning agent, tests, docs)
argument-hint: <feature-name> "<what it should do>"
---
New feature: $ARGUMENTS

Do not commit. Stop and ask if anything is ambiguous.
1. Read `PROGRESS.md`, `ARCHITECTURE.md`, `AGENTS.md`.
2. PLAN with @agent-backend-architect. Show it and WAIT for approval.
3. BUILD with the owning development agent from the plan (locators-dev, test-generation-dev, scripts-dev, execution-dev, orchestrator-dev or backend-dev). Contract first, then code, plus pytest tests.
4. VERIFY: focused tests, `pytest`, `python manage.py check`. Report failures honestly.
5. REVIEW with @agent-backend-architect (review format).
6. DOCS: `docs/api-contract.md` (endpoints), `PROGRESS.md`, `DECISIONS.md` (non-obvious choices), `AGENTS.md` if an agent changed.
7. Summary: files changed, results, what the frontend must change.
