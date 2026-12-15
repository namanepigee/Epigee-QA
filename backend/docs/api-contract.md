# API contract (source of truth: the backend)

The frontend (`../frontend/src/api.ts`, `../frontend/src/types.ts`) consumes this API. **Update this file whenever an endpoint
is added, removed or changes shape.** Exact request/response shapes are the Pydantic schemas in `shared/contracts/`
(`base.py`, `brd.py`, `testcase.py`, `actions.py`) and the per-view Pydantic models in `api/views/`; this file is the index.

Base URL (dev): `http://localhost:4000` (the Vite dev server proxies `/api` to it).
Errors: `{ "success": false, "error": { "code": "...", "message": "..." } }`; unknown routes return `ROUTE_NOT_FOUND` (404).
JSON test-case contract version: `v1` (`schemas/testcase.v1.json`). Breaking changes need `v2`.

_Route index from `api/views/*.py`, updated 2026-11-18 (Python port: same paths and shapes). Verify against code when in doubt._

> **Per feature (2026-11-24).** The application URL, test logins, discovered screens and discovery runs belong to a FEATURE, not the project.
> `registry`, `registry/screens`, `discovery-output`, `remap`, `connection`, `discover` and `discover/runs` all REQUIRE `?featureId=` (400 when missing,
> 404 when the feature is not in that project). `spec`, `scripts` and `runs` already take `featureId` and now use that feature's connection and locators.
> A pipeline run needs a feature (the document must be uploaded under one).


| Method | Path | Router |
|---|---|---|
| GET | /api/health | health |
| GET | /api/llm/models | llm |
| GET, POST | /api/projects | projects |
| GET, DELETE | /api/projects/:id | projects |
| GET, POST | /api/projects/:projectId/features | features |
| GET, PATCH, DELETE | /api/features/:id | features |
| POST | /api/documents/upload | documents |
| GET | /api/documents, /api/documents/:id | documents |
| POST | /api/documents/:id/artifacts, /generate, /analyze-pipeline | documents |
| GET | /api/documents/:id/test-cases | documents |
| GET | /api/test-cases (list), /traceability, /export/step4, /export/contract, /:id | test_cases |
| POST | /api/test-cases/bulk-approve, /api/test-cases/:id/regenerate | test_cases |
| PATCH | /api/test-cases/:id/status | test_cases |
| PUT | /api/test-cases/:id | test_cases |
| GET | /api/projects/:projectId/automation/registry (discovered screens and elements, read-only; no upload, no sample) · DELETE `/registry/screens?path=` | automation |
| POST, GET | /api/projects/:projectId/automation/discover (POST `{}` whole app or `{screenPath, screenName}`; 202; GET latest run) · GET `/discover/runs` | automation |
| GET, PUT | /api/projects/:projectId/automation/connection | automation |
| POST | /api/projects/:projectId/automation/remap, /scripts, /spec, /discover | automation |
| GET | /api/projects/:projectId/automation/discover | automation |
| GET, POST | /api/projects/:projectId/automation/runs | automation |
| GET | .../runs/:runId, .../runs/:runId/report, .../runs/:runId/artifact | automation |
| POST | .../runs/:runId/cancel | automation |

### Sources, conflicts, coverage matrix - added 2026-11-26
Every test case in `GET /api/test-cases`, `/:id` and `/api/documents/:id/test-cases` has two extra keys: `sources` (`("BRD"|"User manual"|"Screenshot"|"DB schema"|"Use case")[]`, never empty, priority order) and `conflictIds` (`string[]`). They are read from the case's `source:<name>` / `conflict:<id>` tags, which also stay in `tags`.

| Method | Path | Notes |
|---|---|---|
| GET | /api/test-cases/conflicts?projectId=&featureId=&documentId= | `{ conflicts, open, resolved }`. A conflict: `{ id, item, requirementCode?, documentSource, documentSays, otherSource, otherSays, status: OPEN\|RESOLVED, decision?, decidedAt?, documentId, versionNumber, cases[] }`; each case `{ id, stableCode, title, description, priority, status, sources, side: document\|other, expectedResult, steps[], dropped }` |
| POST | /api/test-cases/conflicts/resolve | body `{ documentId, conflictId, decision }`, decision `DOCUMENT` (keep the BRD / manual version), `OTHER` (keep the screenshot / DB schema / use case version) or `REOPEN` (undo). The other side's cases become DEPRECATED ("Dropped: conflict ..."); returns the updated conflict. 400 for another decision, 404 for an unknown document or conflict |
| GET | /api/test-cases/coverage-matrix?projectId=&featureId=&documentId= | one BRD version (the asked one, else the newest of the feature): `{ documentId, versionNumber, granularity: scenario\|requirement, inputs[{key, provided}], rows[{ id, label, kind, requirementCode, counts{input: n}, caseCodes, conflictIds, status, note }], summary{ rows, cases, unassignedCases, byStatus, bySource[{sources, count}], conflicts{open, resolved} } }`. Row `status`: `COVERED`, `CONFLICT` (open), `NOT_IN_DOCUMENT` (only screenshot / DB / use case cases), `NOT_VISIBLE_IN_SCREENSHOTS` (screenshots uploaded, none backs it), `NOT_COVERED` |

The model's reply (compact schema) gained `sources` per case, `conflict` (an id such as `C-01`) on the two cases of a conflict, and a top-level `conflicts` array between `requirements` and `testCases`. `TestContractV1.conflicts` is optional and absent when empty, so the contract shape for existing consumers is unchanged.

### Pipeline (orchestrator + runtime agents) - added 2026-11-17
| Method | Path | Notes |
|---|---|---|
| GET | /api/pipeline/agents | the runtime agents in order: `{ order, id, name, stage, goal, usesAI, humanGate, tools }[]` |
| POST | /api/projects/:projectId/pipeline/runs | body `{ documentId, featureId?, options? }` -> 202 + run. `options`: `{ approval: manual\|auto, locatorSource: discovery, regenerate, aiAssertions, testEnvironmentConfirmed, rediscover, skipLocators: boolean }`. Order: locators -> test-cases -> review -> scripts -> execution |
| POST | /api/projects/:projectId/pipeline/runs/batch | body `{ features: [{ documentId, featureId? }], options? }` -> 202 + runs |
| GET | /api/projects/:projectId/pipeline/runs[?featureId=] | runs, newest first |
| GET | /api/projects/:projectId/pipeline/runs/:runId | one run |
| POST | .../runs/:runId/approve | person approved the test cases; continues a run waiting for approval |
| POST | .../runs/:runId/resume, .../retry | continue from the first unfinished agent; optional body `{ options }` |
| POST | .../runs/:runId/cancel | |

Run shape = `PipelineRun` (`orchestrator/types.py`): `status` queued\|running\|waiting\|succeeded\|failed\|cancelled; `steps[]` in order `test-cases`, `review`, `locators`, `scripts`, `execution`, each `{ id, name, stage, usesAI, status, attempts, message?, waitingFor?, output? }`; `waitingFor` is `approval`, `locator-file` or `connection`; `aiSteps` lists agents that called an AI model; `result` `{ verdict, testRunId?, totals?, problems?, reportUrl? }`.


## Changes in the Python port (2026-11-18)
- Paths, request bodies, response envelopes and JSON field names are unchanged (camelCase), so the frontend needs no change.
- `options.locatorSource` is always `discovery`: the Locator agent runs stage 01 (no LLM) when nothing was discovered yet.
- `POST .../automation/discover` `{ screenPath, screenName }` -> 202; poll `GET .../automation/discover` (`status` running|done|error, `elements`, `notes`). It now runs the teammate's engine.
- `POST .../automation/spec` returns a **pytest-playwright** project (`pytest.ini`, `tests/conftest.py`, `tests/support.py`, `tests/test_*.py`) instead of `*.spec.ts` files.
- `PUT .../automation/registry` also accepts one discovery page document (schema 1.2) per call.
