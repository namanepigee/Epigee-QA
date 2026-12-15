---
description: Change an EXISTING backend feature safely (understand, impact, plan, change, regression)
argument-hint: <feature-name> "<what to change>"
---
Change request: $ARGUMENTS

Do not edit before step 3 is approved. Do not commit.
1. UNDERSTAND: find all code for the feature (route, stage function, contract, the Django ORM model, runtime agent, tests). Explain how it works today with file references, and which development agent owns it.
2. IMPACT: dependents (other stages, orchestrator agents, `../frontend/src/api.ts`, the JSON contract, tests). Breaking changes need contract `v2`.
3. PLAN with @agent-backend-architect: exact files and edits. WAIT for approval.
4. CHANGE with the owning agent; update or add tests with the code.
5. VERIFY: focused tests, `pytest`, `python manage.py check`.
6. DOCS: `docs/api-contract.md` if needed, `PROGRESS.md`, `DECISIONS.md` (why, alternatives rejected).
7. Summary: what changed, what was verified, frontend impact.
