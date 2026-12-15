# Running Locator Discovery

How to set up and run the discovery engine (`qa-engine/discovery-engine/`): for one page,
for a whole website, or as a login bootstrap followed by individual pages. Verified against
the code on 2026-12-14.

Related: `architecture.md` (how it works internally) · `data-contracts.md` (API and output format).

---

## 1. Setup (once)

From the repository root `epigee-ai-qa/` (Windows PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt          # playwright, python-dotenv, httpx
playwright install chromium
copy .env.example .env                    # then fill in APP_URL, APP_USERNAME, APP_PASSWORD
ollama pull qwen2.5:7b                    # if LLM_PROVIDER=ollama (default); Ollama must be running
```

**Always run from the `epigee-ai-qa/` root.** Paths in `.env` are relative to the current directory.

---

## 2. How configuration is loaded

- `config.py` loads `.env` when it's imported. It searches upward from its own folder, so it finds `epigee-ai-qa/.env`.
- **Variables already set in the process environment win.** `.env` never overrides them. So you can change any setting for one run by setting an environment variable before starting `main.py`; there's no need to edit `.env`.
- Settings are read **once, when the process starts**. Each run is a separate `main.py` process.

---

## 3. Environment variables

| Variable | Default in `config.py` | Read by | Purpose |
|---|---|---|---|
| `APP_URL` (legacy fallback `START_URL`) | `""` (**required** by `main.py`) | engine, controller, `main.py` | URL the run starts from. Its origin defines the crawl scope. |
| `APP_USERNAME` (`LOGIN_USERNAME`) | `""` | `authentication/login.py` | Login username |
| `APP_PASSWORD` (`LOGIN_PASSWORD`) | `""` | `authentication/login.py` | Login password |
| `MAX_PAGES` | 150 | controller | Maximum distinct URLs visited in this run. `0` = log in only and visit no page; `1` = just the `APP_URL` page. |
| `MAX_DEPTH` | 10 | controller | Link depth from `APP_URL` (BFS) |
| `MAX_ACTIONS_PER_PAGE` | 30 | controller | Maximum deterministic clicks per URL while exploring UI states |
| `SAME_ORIGIN_ONLY` | true | controller | Only crawl the `APP_URL` origin. When true, `ALLOWED_DOMAINS` is ignored. |
| `ALLOWED_DOMAINS` | empty | controller | Comma-separated hosts, used only when `SAME_ORIGIN_ONLY=false` |
| `USE_SAVED_AUTH` | true | `browser/manager.py`, engine | Start the browser with the saved session in `STORAGE_STATE` if the file exists |
| `STORAGE_STATE` | `discovery_output/auth_state.json` | manager (read), `main.py` (write) | Saved browser session (cookies and local storage). **Secret.** |
| `HEADLESS` | true | manager | `false` shows the browser window |
| `BROWSER` | chromium | manager | `chromium` / `firefox` / `webkit` |
| `NAVIGATION_TIMEOUT_MS` | 30000 | controller, engine | Page navigation timeout |
| `ACTION_TIMEOUT_MS` | 10000 | manager, actions, login | Default Playwright action timeout |
| `DOM_MAX_ELEMENTS` | 1000 | `discovery/dom.py` | Maximum visible interactive elements per snapshot. If exceeded, the snapshot is marked `truncated`. |
| `DOM_MAX_TEXT` | 300 | `discovery/dom.py` | Text truncation length |
| `LLM_PROVIDER` | `ollama` | both LLM jobs | `ollama` or `gemini` |
| `OLLAMA_URL` | `http://localhost:11434` | Ollama provider | Ollama endpoint |
| `OLLAMA_MODEL` | `qwen2.5:7b` | Ollama provider | Model |
| `OLLAMA_TIMEOUT` | 180 | both providers | LLM read timeout in seconds |
| `GEMINI_API_KEY` | empty | Gemini provider | Required when `LLM_PROVIDER=gemini`. **Secret.** |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Gemini provider | Model |
| `LLM_LOCATOR_FALLBACK` | true | locator resolver only | LLM proposes locators for unresolved elements. Does **not** switch off the LLM action planner. |
| `LLM_LOCATOR_MAX_ELEMENTS` | 12 | locator resolver | Elements per LLM batch |
| `OUTPUT_DIR` | `discovery_output` | `main.py` | Where exports are written |
| `DATABASE_PATH` | `discovery_output/knowledge.db` | engine, `main.py` | SQLite database. Accumulates across runs. |

In this repository, `.env` sets `OUTPUT_DIR`, `DATABASE_PATH` and `STORAGE_STATE` under `applications/admin-portal/discovery_output/`.

**The LLM is used for two jobs** (`architecture.md` §2.2):
1. **Action planning.** Always on. After the deterministic clicks on each page, it may choose one more control to click. If the provider is unreachable, the page ends as `partial_ai_unavailable`, and the deterministic results are kept.
2. **Locator fallback.** Only when `LLM_LOCATOR_FALLBACK=true`.

> **Known issue:** with `LLM_PROVIDER=gemini`, the API key is sent in the request URL, so error messages could expose it in logs and the `events` table (`architecture.md` §17).

---

## 4. Run recipes

Each recipe is **one `main.py` process**. The examples set variables for the current PowerShell
session. Clear them afterwards (`Remove-Item Env:APP_URL, Env:MAX_PAGES, Env:USE_SAVED_AUTH`) or
use a new terminal, otherwise they apply to later runs too. Setting `PYTHONIOENCODING=utf-8`
avoids a crash when the output is redirected to a file and page text contains characters such
as U+200B.

### 4.1 Whole website (crawl from a start URL)

```powershell
$env:APP_URL = "https://<host>/"          # login or start page
$env:MAX_PAGES = "150"                    # how many URLs to visit
$env:MAX_DEPTH = "10"
$env:PYTHONIOENCODING = "utf-8"
.venv\Scripts\python.exe qa-engine\discovery-engine\main.py
```

The run captures the login page, logs in (or reuses the saved session), then follows safe
same-origin links breadth-first until `MAX_PAGES` or `MAX_DEPTH`. On each page it explores UI
states.

### 4.2 Login bootstrap (save the session, visit nothing else)

```powershell
$env:APP_URL = "https://<host>/<login page>"
$env:MAX_PAGES = "0"
$env:USE_SAVED_AUTH = "false"             # force a real login with APP_USERNAME / APP_PASSWORD
$env:PYTHONIOENCODING = "utf-8"
.venv\Scripts\python.exe qa-engine\discovery-engine\main.py
```

The login page (and its expanded password form, if any) is captured with locators. The run
logs in, and `main.py` writes `STORAGE_STATE`. With `MAX_PAGES=0` the crawler stops before
visiting any authenticated page. Expected report: `authentication.status = completed`,
`pages_discovered = 0`, `status = partial`.

### 4.3 A single page (after the bootstrap)

```powershell
$env:APP_URL = "https://<host>/<path of the page>"
$env:MAX_PAGES = "1"
$env:USE_SAVED_AUTH = "true"
$env:PYTHONIOENCODING = "utf-8"
.venv\Scripts\python.exe qa-engine\discovery-engine\main.py
```

The run reuses the saved session and discovers only that URL and its UI states. Run several
pages **one after another** (never in parallel), keeping the same `STORAGE_STATE`,
`DATABASE_PATH` and `OUTPUT_DIR`. Expected report: `authentication.status = already_authenticated`
and the page URL in `visited_urls`.

### 4.4 Separate database for a clean comparison

To compare runs without mixing data, point `DATABASE_PATH` and `OUTPUT_DIR` at a new folder for
that run. Never delete the existing `knowledge.db`; it holds the discovery history.

---

## 5. What `main.py` does

1. `Settings.from_env(require_url=True)` (fails if `APP_URL` is empty)
2. `run_discovery(base_url=APP_URL, username, password, settings=settings)`
3. `export_discovery_files()`:
   - **deletes** every `OUTPUT_DIR/pages/*.json` and rebuilds one JSON per URL stored in the database for the `APP_URL` origin (`list_extracted_urls()` + `get_page_data()`)
   - writes `STORAGE_STATE`, but **only if login succeeded** in this run
   - **overwrites** `OUTPUT_DIR/discovery_report.json` with this run's report, plus `extracted_urls`, `page_data_files` and `database`
4. Prints the export summary

### Outputs

| File | Content | Lifetime |
|---|---|---|
| `knowledge.db` | Pages, states, elements, locators, transitions, snapshots, events | Accumulates across runs (source of truth) |
| `discovery_report.json` | Summary of **this run only** | Overwritten every run |
| `pages/*.json` | One schema 1.2 document per page, built from the **whole** database | Rebuilt every run; can mix states from several runs |
| `auth_state.json` | Saved login session | Rewritten after each successful login; never share or print it |

Copy `discovery_report.json` and the page JSON you need **before** the next run.

---

## 6. Checking that a run worked

`main.py` exits with code **0 even when login fails**. Check `discovery_report.json`:

| Field | Good value |
|---|---|
| `authentication.status` | `completed` (fresh login) or `already_authenticated` (saved session). `authentication_required` or any other status means no crawl happened. |
| `visited_urls` | Contains the page you asked for. If a saved session expired, the engine logs in again and may crawl the landing page instead. |
| `page_results[<url>].status` | `captured`. `action_limit_reached`, `dom_truncated` or `partial_ai_unavailable` mean partial results. `failed` means navigation failed. |
| file time | Newer than the run start. A crash leaves the previous run's report in place. |

An `anonymous_login_page_not_detected` event on page runs is normal: each run checks whether the
start URL shows a login page in a fresh context.

---

## 7. Using the engine from Python (`discovery_engine.py`)

`main.py` uses three functions from `discovery_engine.py`; a fourth is available:

| Function | Purpose |
|---|---|
| `run_discovery(base_url, username=None, password=None, *, settings=None, **overrides)` (async) | Run discovery and persist to the DB. Returns the run report; the saved session is in `report["_auth_state_data"]`, and the caller must write it to disk. |
| `list_extracted_urls(base_url, database_path=None)` | All stored URLs for the origin of `base_url` |
| `get_page_data(page_url, database_path=None)` | The schema 1.2 document for one stored URL |
| `get_page_elements(page_url, database_path=None, state_id=None)` | Flat element list for a page, optionally one state |

```python
import sys; sys.path.insert(0, "qa-engine/discovery-engine")   # run from the epigee-ai-qa/ root
from discovery_engine import list_extracted_urls, get_page_data
for url in list_extracted_urls("https://<host>/"):
    doc = get_page_data(url)
```

For full signatures, return values and the output format, see `data-contracts.md`. For
discovery runs, prefer `main.py` (§4) so that the saved session and exports are handled.

---

## 8. Agentic workflow (Claude Code)

`.claude/` configures Claude Code to run these recipes for you. It runs sequential `main.py`
runs with per-run environment variables, checks and archives each run, reports, and analyses
and improves the engine. See `CLAUDE.md`, "Agentic workflow".
