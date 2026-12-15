---
description: Diagnose and fix a problem in one part of the product
argument-hint: locators|cases|scripts|runs|orchestrator "<what is going wrong>"
---
Problem: $ARGUMENTS

Owner from the first word: `locators` -> @agent-locators-dev, `cases` -> @agent-test-generation-dev, `scripts` -> @agent-scripts-dev, `runs` -> @agent-execution-dev, `orchestrator` -> @agent-orchestrator-dev (a run that stops, waits wrongly, retries, spends AI tokens it should not, shows a wrong status). No word or several stages: decide from the symptom and say why.

1. Read `PROGRESS.md` and `ARCHITECTURE.md`.
2. DIAGNOSE without editing: reproduce offline (mock LLM, fixtures, fake tools, a recorded report, a stored run in `storage/projects/<id>/pipeline/` or `/runs/`). Name stage, file and root cause with evidence. WAIT for approval. If it belongs to another agent, say which.
3. FIX the smallest thing, with a test that fails before and passes after.
4. VERIFY: focused test, `pytest`, `python manage.py check`.
5. Update `docs/api-contract.md` if a shape changed, `PROGRESS.md`, and `DECISIONS.md` for non-obvious choices. Do not commit.
