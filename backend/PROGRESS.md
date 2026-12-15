# Progress (backend)

_Update at the end of every task (or run `/handoff`)._

## Current state (2026-11-18)
- Backend is **Python 3.12 + Django 6 / DRF + LangGraph**. Same endpoints and JSON as the TypeScript version; the React frontend is unchanged.
- Stage 01 = the teammate's discovery engine (unchanged copy) + our wrapper. Locator agent option `locatorSource: discovery` crawls the app.
- Runtime pipeline: Test-case (AI) -> Review -> Locator -> Script -> Execution, as a LangGraph graph with interrupts for people.
- Generated test projects are pytest-playwright.
- Verified in a sandbox (Postgres 16, mock LLM, Chromium):
  - `pytest`: 56 passed (orchestrator 22, contracts/generation, registry/mapping incl. a real schema 1.2 page, scripts/runs, API on a test Postgres, architecture).
  - `python manage.py check`: clean.
  - Every endpoint smoke-tested over HTTP.
  - End to end against a local demo app: crawl with the teammate's engine (login bootstrap + page) -> 5 validated locators ->
    remap -> approve -> pytest bundle -> real browser run **passed**; wrong password -> "Sign-in failed, so no test was run";
    full pipeline run via API with `locatorSource: discovery` -> succeeded, all tests passed.
  - The Prisma migration SQL was replayed into a fresh database, then adopted with `migrate --fake-initial`.
  - Saved-password encryption is compatible both ways with the TypeScript format.

## Known issues / not verified
- Not yet run on your Mac against your real database, a real Gemini/OpenRouter key, or a real QA environment.
- Discovery without Ollama (or `DISCOVERY_LLM_PROVIDER=gemini`) explores pages only partly (deterministic pass only).
- The engine's own known issues apply (its `docs/architecture.md` §17: D1/D2 exploration policy awaiting owner confirmation; Gemini key in URL).
- LangGraph pauses live in memory; after a restart a waiting run resumes from its run file (by design, tested).
- No git repository yet.

## Next steps
1. On your Mac: venv, `pip install -r requirements.txt`, `playwright install chromium`, keep your `.env` values (same `DATABASE_URL`, same `APP_SECRET`) and add the new `DISCOVERY_*` keys from `.env.example`.
2. `python manage.py migrate --fake-initial`, `python manage.py runserver 4000`, `pytest`.
3. In the UI: Connect screen -> discover one screen of a QA environment; then a feature -> Pipeline with a real BRD.
4. Frontend: optionally add `'discovery'` to `locatorSource` in `src/types.ts` and a choice on the Pipeline screen.
5. `git init` and a first commit.

## Log
- 2026-11-26: Sources and conflicts. Every case has `sources` (BRD / User manual / Screenshot / DB schema / Use case, tags `source:*`); disagreements between inputs are written as two linked cases (`conflict:<id>`) plus a `conflicts` list saved in the BRD version's metadata. New endpoints: `GET /api/test-cases/conflicts`, `POST /api/test-cases/conflicts/resolve`, `GET /api/test-cases/coverage-matrix`. Excel package has Source and Conflict columns. Verified in a sandbox (Postgres, scripted model reply): `pytest` 114 passed (16 new in `tests/test_sources_conflicts.py`: normalizer, merge, matrix rules, the full flow over HTTP incl. two-pass and undo); the 7 discovery-engine tests need Playwright, which that sandbox did not have. Not yet tried with a real model: how often it reports a conflict, and whether it names sources correctly, is unknown.
- 2026-11-19: Pipeline order is now locators (discovery) -> test cases -> review -> scripts -> run. The AI is given the discovered screens and elements. Discovery needs `testEnvironmentConfirmed`; existing locators for the same URL are reused (`rediscover` forces a crawl); `skipLocators` continues without them. One input screen ("New feature"): application login + confirmation + documents -> Start.
- 2026-11-18 (later): Locators, app URL and logins moved to the database; sample/upload removed; UI is one Application screen; discovery runs with LLM_PROVIDER=none; engine login detection fixed; submit/save locators verified end to end.
- 2026-11-18: Ported the backend to Python/Django/LangGraph; integrated the teammate's discovery engine as stage 01; scripts are pytest-playwright; tests ported to pytest; fixed edit-after-regenerate version clash, 1.2 page import via registry upload, sign-in result detection.
- 2026-11-17: Restructured to 5 stages (1:1 with agents), locator file optional, development agents renamed `*-dev` + `backend-architect`, run files under `storage/projects/<id>/pipeline/`.
- 2026-11-17: Orchestrator and pipeline API added.
- 2026-11-16: Stages behind one `index.ts`; architecture test.
