# Website Discovery and UI Automation System
## Current Architecture & Technical Design

> **Status:** current specification. Last verified against the code on 2026-11-16.
> Where this document and the code disagree, the code is the truth. Record the gap in §17
> and fix one or the other deliberately. Stages 04–06 are **planned**: nothing here describes
> an implementation of them. Downstream data shapes are defined in `data-contracts.md`.

---

## 1. Project objective

Build a generic, AI-assisted website discovery system using Python, Playwright, Ollama, and SQLite.

The system automatically explores a website, identifies its pages and interactive UI elements, generates and validates locators, discovers different UI states, and records the actions that cause transitions between states.

The output is a structured representation of the website that can be used by downstream components:

- Automated test generation and execution
- Business requirement document (BRD) generation
- Test-case generation
- UI workflow analysis
- Page and component documentation
- Future AI-assisted website interaction

The discovery engine is independent of any particular website or business domain.

**Important distinction:** The system discovers and documents the website. It does not execute business workflows or perform actual business operations during discovery.

---

## 2. Core design principles

### 2.1 Generic website discovery

- No hardcoded website-specific pages, modules, menu names, or business entities
- The same engine works with different websites
- Base URL and authentication credentials are sufficient to start a run

### 2.2 Deterministic discovery first, AI as a bounded assistant

Playwright and DOM inspection do the primary discovery. The LLM provider has **two separate jobs** (§8.4, §8.6):

1. **Locator resolution** (`intelligence/locator_resolver.py` / `intelligence/gemini.py`): proposes locator definitions for elements that deterministic generation left unresolved. Optional; controlled by `LLM_LOCATOR_FALLBACK`.
2. **Action planning** (`intelligence/ollama.py` / `intelligence/gemini.py`): after the deterministic state-exploration loop on a page, picks at most one further click or hover from a list Python has already filtered. **No setting turns it off.** It is the only way a `REQUIRES_VALIDATION` control is ever clicked.

The active provider is selected by `LLM_PROVIDER` (default: `ollama`). Both providers share identical system prompts, JSON schemas, and grounding checks. Callers never import a provider class directly; they use the factory functions in `intelligence/providers.py`.

In both cases the LLM returns structured JSON proposals only. It never runs browser operations or generates code. Python checks every proposal (grounding, eligibility, classification) and Playwright validates it before anything is saved or executed.

### 2.3 Separate URL discovery from UI-state discovery

**URL discovery** — identifies distinct URLs via BFS-style exploration, controlled by `MAX_PAGES`.

**UI-state discovery** — identifies different states within the same URL (tabs, dialogs, menus, accordions, pagination). Multiple states can be discovered per URL without consuming the URL limit.

### 2.4 Non-mutating exploration

The system must not perform business-changing operations. It never fills, types into, submits, saves, deletes, uploads, downloads, exports, approves or pays.

The policy now allows **opening** forms and dialogs (for example "Add" or "Filter") so their fields can be inventoried. It never fills or submits them. The exact rules in the code are in §11. They are keyword based and have a known inconsistency for "New"/"Create" (§17, D1).

Safe actions include: opening View, Add or Filter dialogs, opening menus and dropdowns, switching tabs, expanding accordions, navigating pagination, and opening audit or history views.

### 2.5 Incremental persistence

Results are persisted to SQLite as they are collected. The database is the source of truth.

### 2.6 Separate discovery from test execution

The discovery engine identifies pages, states, elements, locators, and transitions. Test generation and execution are separate downstream components.

---

## 3. Technology stack

| Component | Technology | Responsibility |
|---|---|---|
| Main language | Python | Orchestration and application logic |
| Browser automation | Playwright (async) | Navigation, DOM inspection, interactions, locator validation |
| AI model | Ollama (HTTP `/api/chat`, JSON-schema `format`) | Action planning (always on) and fallback locator resolution (optional) |
| Database | SQLite | Persistent discovery knowledge |
| Structured output | JSON (schema 1.2) | Per-page discovery exports |
| Configuration | Python dataclass + env vars | Runtime settings and credentials |

---

## 4. Stages and physical structure

### 4.1 Stages

| Stage | Status | Implemented in | Main output |
|---|---|---|---|
| 01 Application discovery | Implemented | `qa-engine/discovery-engine/` | Pages, UI states, elements, transitions in SQLite |
| 02 Locator generation | Implemented | same engine | Prioritised locator candidates (plus optional LLM proposals) |
| 03 Locator validation & registry | Implemented | same engine | `locators` table and schema 1.2 page documents |
| 04–06 Test generation, execution, self-healing | Planned | not created | — |

Stages 01–03 are **one engine run**, not three separate programs. A single `main.py` run (which calls `run_discovery()`) extracts, generates and validates together for each UI state. How to run it: `running-discovery.md`.

### 4.2 Physical structure (verified 2026-11-18)

```
epigee-ai-qa/
├── CLAUDE.md, README.md, requirements.txt
├── .env / .env.example          runtime configuration (the only configuration the engine reads)
├── .claude/                     Claude Code agentic workflow (skills, subagents, settings)
├── qa-engine/
│   └── discovery-engine/        Python source root for stages 01–03 (detail below)
├── applications/<app>/          application-config.yaml (descriptive only) + discovery_output/
└── docs/locator-discovery/      running-discovery.md, architecture.md (this file), data-contracts.md
```

The engine lives in `epigee-ai-qa/qa-engine/discovery-engine/`. That folder is the Python
**source root**: every import is absolute from it (`from locator.validator import ...`), so it
must be on `sys.path` / `PYTHONPATH`. Paths in `.env` are relative to the `epigee-ai-qa/` root.

```
qa-engine/discovery-engine/
│
├── main.py                     Entry point — one discovery run per process, writes auth state + JSON exports
├── discovery_engine.py         Public API + orchestrator — wires all modules together
├── config.py                   Settings dataclass (reads .env, found by searching upward)
│
├── discovery/
│   ├── controller.py           URL + UI-state discovery, snapshot, validation, transitions
│   └── dom.py                  JS injected into browser — extracts element properties
│
├── locator/
│   ├── candidates.py           Builds prioritised locator candidate list per element
│   └── validator.py            Validates candidates (count / visible / enabled / actionable)
│
├── browser/
│   ├── actions.py              classify_element() + execute_planned_action()
│   └── manager.py              Browser session management
│
├── knowledge/
│   └── store.py                SQLite read/write — pages, states, elements, locators, transitions
│
├── intelligence/
│   ├── providers.py            Factory: make_planner() and make_locator_resolver() — picks provider from LLM_PROVIDER
│   ├── ollama.py               Ollama provider: OllamaPlanner (LLM job 2) + shared PLAN_SCHEMA / SYSTEM_PROMPT
│   ├── gemini.py               Gemini provider: GeminiPlanner + GeminiLocatorResolver (REST via httpx)
│   └── locator_resolver.py     LLM job 1: locator proposals for unresolved elements (optional; Ollama flavour)
│
├── authentication/
│   └── login.py                attempt_password_login(), heuristic username/password/submit detection
│
applications/admin-portal/discovery_output/   (OUTPUT_DIR — temporary test output, gitignored)
    ├── knowledge.db            Active SQLite database (DATABASE_PATH)
    ├── auth_state.json         Saved browser session / cookies (STORAGE_STATE, written by main.py)
    ├── discovery_report.json   Run summary (main.py)
    └── pages/                  One JSON per discovered URL, schema 1.2 (main.py)
```

Downstream components call the engine directly (see `data-contracts.md`) and read
results through `get_page_data()` rather than the JSON files.

### 4.3 Responsibility levels

| Level | Owns | Current state |
|---|---|---|
| **Engine** (`qa-engine/discovery-engine/`) | Generic discovery, locator generation, validation, persistence. Contains no application-specific names. | Implemented |
| **Entry point** (`main.py`) | One discovery run per process: reads `.env`/environment, calls `run_discovery()`, writes `auth_state.json`, `discovery_report.json`, `pages/*.json` | Implemented; all runs (manual and agentic) use it |
| **Application** (`applications/<app>/`) | Target URL, environment, discovery output | `application-config.yaml` is **descriptive only**; the engine reads `.env`. One DB per application, set by `DATABASE_PATH`. |
| **Agentic workflow** (`.claude/`) | Campaigns of sequential `main.py` runs, run archives, reports, root-cause analysis, improvements, regression checks | Configured as Claude Code skills/subagents (see `CLAUDE.md`) |

### 4.4 Module boundaries (current rules)

- Only `knowledge/store.py` issues SQL. One exception exists: `discovery_engine.py:383` (§17, D3).
- Only `browser/actions.py` decides whether an element may be interacted with (`classify_element`), and only `execute_planned_action` performs clicks or hovers. The login helper and the login-page expansion in `discovery_engine.py` are the deliberate exceptions.
- `intelligence/*` never touches the browser or the database. It returns JSON that callers validate.
- `locator/*` is free of side effects apart from Playwright reads and trial clicks.
- Downstream stages must use the public API in `data-contracts.md` §1 and must not import engine internals.

---

## 5. High-level architecture

```
main.py (one run per process)  ──or──  a future Stage 04 caller of the API
        │  Settings.from_env()  (config.py reads .env at import time)
        ▼
discovery_engine.run_discovery()
        │  BrowserManager.start()                 browser/manager.py (loads auth_state if present)
        │  capture_anonymous_login_page()         login UI captured in a clean context
        │  pre-auth snapshot + attempt_password_login()   authentication/login.py
        │  auth failed? ──► save login snapshot, return report (no crawl)
        ▼
DiscoveryController.run()  — BFS over URLs (MAX_PAGES, MAX_DEPTH, allowed_url)
  for each URL:
    _snapshot(): extract_dom ─► candidates_for ─► validate_candidates (pass 1 A/B)
                 ─► hover retry (pass 2) ─► menuitem inference (pass 3)
                 ─► column-header hover discovery (pass 4, listing_table only)
                 ─► [LLM job 1] make_locator_resolver()   (only if LLM_LOCATOR_FALLBACK)
    _save_state() ─────────────────────────────────────────────► knowledge/store.py (SQLite)
    deterministic loop: SAFE_TO_EXPLORE controls without href ─► execute_planned_action
                 ─► re-snapshot ─► transition         (until MAX_ACTIONS_PER_PAGE or nothing new)
    [LLM job 2] planner (Ollama or Gemini): ≤1 action from SAFE + REQUIRES_VALIDATION controls
                 ─► execute_planned_action(llm_approved) ─► snapshot / transition
        ▼
report dict (+ _auth_state_data)
        ▼
main.py: auth_state.json, discovery_report.json, pages/*.json via get_page_data()
```

---

## 6. Configuration (`config.py`)

All settings come from environment variables, with defaults in `config.py`.

**How loading works (it affects callers):**
- `load_dotenv()` runs when `config` is imported. It searches upward from `config.py`'s folder, so it finds `epigee-ai-qa/.env`. It does **not** override variables already set in the OS environment.
- `Settings` field defaults are evaluated **once, at import time**. Changing `os.environ` after `import config` has no effect; use `Settings.with_overrides(...)` or the `run_discovery(**overrides)` keywords instead.
- Relative paths resolve against the **current working directory**. Always run from the `epigee-ai-qa/` root.

The complete variable table (default, which module reads it, purpose) and the run recipes are in
**`running-discovery.md` §3**. In this repository `.env` points `OUTPUT_DIR`, `DATABASE_PATH` and
`STORAGE_STATE` at `applications/admin-portal/discovery_output/`.

`redact_values` is hard-coded to `True`. Credentials are never written to the database or JSON exports.

`applications/<app>/application-config.yaml` is **descriptive only** — no code reads it; `.env` and
process environment variables are the only configuration sources.

---

## 7. Discovery engine (`discovery_engine.py`)

This is the public API module and the top-level orchestrator. Signatures are in `data-contracts.md` §1. Responsibilities of `run_discovery()`:

1. Merge `Settings` with the call arguments (`base_url`, `username`, `password`, `**overrides`)
2. Launch Playwright through `browser/manager.py`, restoring `STORAGE_STATE` when `USE_SAVED_AUTH` is on and the file exists
3. If a saved session was restored, capture the login page in a separate **anonymous** context (`capture_anonymous_login_page`) so the login UI is still inventoried
4. Open `APP_URL`, wait for an interactive UI, and snapshot the login page **before** entering credentials. If the password form is hidden behind "Login with password", expand it and record that as a second state plus a transition.
5. Authenticate with `attempt_password_login()`. Only `completed` or `already_authenticated` allow crawling. Any other status saves a diagnostic login snapshot, sets the page `status=authentication_required`, and returns without crawling.
6. Create a planner via `make_planner(settings)` (Ollama or Gemini depending on `LLM_PROVIDER`) and pass it to `DiscoveryController`, then run the crawl (§8)
7. Add `authentication`, `login_page_capture`, `start_url`, `database` and `_auth_state_data` to the controller's report, and return it

Login-page snapshots go through `_save_snapshot_with_locators()`, which also calls `make_locator_resolver(settings)` directly when `LLM_LOCATOR_FALLBACK` is on. That path is **not cached**, unlike the controller's.

The module also provides the read API: `get_page_data`, `get_page_elements` and `list_extracted_urls`.

### Authentication

- The login page and its elements are captured as part of discovery (page type `authentication`)
- Login statuses: `completed`, `already_authenticated`, `not_a_password_login_page`, `needs_manual_review` (also returned when MFA/CAPTCHA is detected), `credentials_missing`, `login_form_changed`, `login_button_not_unique`, `submit_still_disabled`, `login_submit_failed`, `login_failed`, `login_not_confirmed`
- The saved session is returned in `report["_auth_state_data"]` and written to disk **only by `main.py`**. Callers that bypass `main.py` must save it themselves (`data-contracts.md` §1.3).
- Credential values are never stored in any output. Sensitive inputs are flagged and their values are never read.

---

## 8. Discovery controller (`discovery/controller.py`)

The main browser exploration engine. Coordinates URL discovery, state discovery, element extraction, locator validation, safe interactions, and transition recording.

### 8.1 URL discovery (BFS)

1. Start from `APP_URL`. URLs are normalised (fragment removed, trailing `/` stripped).
2. Take links (`href`) from each snapshot that are `SAFE_TO_EXPLORE` and are not downloads
3. Filter them with `allowed_url`: http(s) only, then same-origin, or `ALLOWED_DOMAINS` when `SAME_ORIGIN_ONLY=false`
4. Add unseen URLs to the BFS queue at `depth+1`. At `MAX_DEPTH`, links are not queued and the page is reported in `depth_limited_pages`.
5. Stop when the queue is empty or `MAX_PAGES` URLs have been visited (`max_pages_reached: true`, with the rest listed in `remaining_urls`)
6. Redirects are recorded as the actual destination (`navigation_redirected` event). Navigation failures produce a `navigation_failed` event and page status `failed`.

### 8.2 Per-page snapshot (`_snapshot`)

For each page or UI state:

1. Run `extract_dom()` → list of elements
2. For each element, generate locator candidates (`candidates_for`)
3. Validate candidates against the live browser (see §9)
4. Classify each element for safe interaction (`classify_element`)
5. Persist the snapshot to SQLite

### 8.3 Three-pass locator validation

**Pass 1 — Two-phase parallel validation**

Elements are split into two groups and validated in order:

- **Phase A (transient):** dialog-scoped elements and menu/menuitem roles validated first, fully, before Phase B starts. Ensures dialog is still open during validation.
- **Phase B (stable):** all remaining elements validated in parallel (semaphore=15 concurrent Playwright calls).

Short-circuit: validation stops at the first valid candidate, skipping lower-priority ones.

**Pass 2 — Hover-reveal retry**

Table-row-scoped elements that failed Phase B are retried after hovering the specific row. Many apps hide row action buttons until hover. Serialised (semaphore=1) to avoid concurrent hovers cancelling each other.

**Pass 3 — Menu-item inference**

`role=menuitem` elements inside a table row (Edit/Delete/View in a "⋮" dropdown) are only visible after the trigger is clicked. These are marked `validation_status: "inferred"` with `menu_trigger_required: true` so test generators know to open the menu first.

**Pass 4 — Column-header hover-reveal discovery** *(listing_table pages only)*

After Pass 3, each extracted `[role="columnheader"]` element is hovered in turn. Any interactive elements that become visible inside the hovered cell (e.g. a "Menu" button triggering a sort/filter popup, or a "Sort" button) that were absent from the existing snapshot are extracted, validated with `require_enabled=False`, and appended. Validated elements receive `hover_required: true` and `hover_target: {type: "column_header", table_index, column_index}`. `_validated_controls` dispatches `_hover_column_header` before click-trial for these elements, so the deterministic loop can click them (the Menu button is `SAFE_TO_EXPLORE` via the SAFE_LABEL "menu" match).

### 8.4 LLM fallback

This is LLM job 1. After the three passes, elements still unresolved (no `selected_locator`, not a `<table>`, not sensitive) are sent to the locator resolver (Ollama or Gemini, via `make_locator_resolver`) in one bounded batch (the first `LLM_LOCATOR_MAX_ELEMENTS`). It is disabled when `LLM_LOCATOR_FALLBACK=false`. A failure is logged as a `llm_locator_resolution_failed` event and never stops discovery. Details are in §10.3.

### 8.5 UI-state exploration (deterministic loop)

For each URL, starting from the first snapshot:

1. Collect `SAFE_TO_EXPLORE` controls **without `href`** (links go to the URL queue instead) and re-validate them in click-trial mode (`require_enabled=True, require_actionable=True`)
2. Pick the first control whose `_action_signature` (tag, role, name, context type, table index, section, interaction kind) hasn't been tried on this URL
3. Click it with `execute_planned_action`, then record an `interaction_actions` row and an `interaction_attempted` event
4. If the URL changed (and the control isn't pagination): queue the new URL, record a transition with `target_state_id = null` (linked later by `link_pending_transitions`), and **stop exploring this URL**
5. Otherwise: re-snapshot, save the state, and record a transition source → target
6. **Continue from the new state.** The previous state is **not** restored; there is no close-dialog or back step.
7. Repeat until `MAX_ACTIONS_PER_PAGE` attempts (page status `action_limit_reached`, which also skips step 8) or no untried control is left

Pagination clicks are saved under the page URL even if the query string changes (`pagination_sampled` event).

### 8.6 LLM action planning

This is LLM job 2. It runs once per URL, **after** the deterministic loop, unless the action limit was reached. **No setting disables it.** The planner instance is created by `make_planner(settings)` and is either `OllamaPlanner` or `GeminiPlanner` depending on `LLM_PROVIDER`.

1. Eligible elements: classification `SAFE_TO_EXPLORE` **or `REQUIRES_VALIDATION`**, no `href`, not already tried. `BLOCKED` is never sent.
2. If there is at least one eligible element, a cached plan is looked up by (URL, state fingerprint, eligible fingerprints) in `ai_cache`. Otherwise the planner is called with at most 40 compact element summaries, temperature 0, and a JSON-schema response format.
3. `_validate_plan` keeps **at most one** action. It must be `click` or `hover` on an eligible index (or `inspect`/`stop`, which do nothing).
4. The action is marked `llm_approved: true` and run through `execute_planned_action`. That function still rejects `BLOCKED`, out-of-scope URLs and unresolvable locators. Its result goes to the `ai_actions` table.
5. If the action ran: a same-URL change → snapshot, state and transition. A new URL → queued, but **no transition is recorded** (§17, D5).
6. If the LLM provider fails or times out (one retry for transport errors), an `ai_plan_failed` event is logged, the page status becomes `partial_ai_unavailable`, and the LLM step is skipped. States already found by the deterministic loop are kept.

---

## 9. DOM extraction (`discovery/dom.py`)

A JavaScript snippet injected into the page via Playwright. Extracts structured element data for every visible interactive element.

### Elements captured

Links, buttons, inputs, selects, checkboxes, radio buttons, tabs, menus and menu items, dialogs, tables and grids, pagination controls, column headers, comboboxes.

### Per-element fields

| Field | Description |
|---|---|
| `tag` | HTML tag name |
| `role` | ARIA role |
| `accessible_name` | ARIA-computed name (excludes `el.value` for form fields) |
| `text` | Raw inner text |
| `label` | Associated `<label>` text |
| `placeholder` | Input placeholder |
| `title` | `title` attribute |
| `aria_label` | `aria-label` attribute |
| `id` | Element ID (`id_stable` flags framework-generated IDs) |
| `name` | `name` attribute |
| `href` | Resolved absolute URL |
| `href_raw` | Raw `href` attribute value (relative path) — used for CSS selectors |
| `test_id` | `data-testid` / `data-cy` / `data-test` |
| `parent_context` | `{type: "table_row", table_index, row_index, column_index}` or `{type: "dialog", name}` — `column_index` is the 0-based position of the containing cell within its row (`null` when the element is not inside a table cell) |
| `icon_class` | Child SVG/icon CSS class (FontAwesome, Bootstrap, etc.) |
| `sibling_trigger_for` | For "Open"/"Clear" buttons: the label of their owning form control |
| `visible` | Always `true`. Only visible nodes are extracted. |
| `disabled`, `required`, `sensitive`, `download` | Boolean flags |
| `index` | Position in **this snapshot**. Not stable across states or runs; use the fingerprint as identity. |
| `type`, `control_type` | `type` attribute; `control_type` = role, else `tag[type=…]` |
| `field_name`, `logical_name`, `logical_name_source` | Human-readable name. `logical_name_source` is one of `dom_label_or_attribute`, `accessible_name`, `generated_contextual_fallback`, `llm_contextual` |
| `parent_section`, `ancestors` | Nearest dialog/form/section/region/main name; up to 4 named or role-bearing ancestors |
| `interaction_kind` | `pagination` for next/previous/first/last controls, otherwise absent |
| `aria_expanded`, `aria_controls`, `aria_haspopup`, `checked`, `selected`, `multiple`, `options` | State attributes (`options` only for `<select>`) |
| `value` | Always `null`. Field values are never captured. |

**Table records.** Each table or grid also produces one structural element with `component_type: "data_table"`: `columns`, `row_count`, `aria_row_count`, `row_actions` (deduplicated action types), `pagination` (controls, page size, total entries) and `cell_data_captured: false`. Cell contents are never read.

**Snapshot-level fields** (persisted in `snapshots.data`): `url`, `title`, `page_type` (`authentication` / `listing_table` / `form` / `dialog` / `tabbed_page` / `content_page` / `unknown`), `is_authentication_page`, `headings`, `dialogs`, `tables`, `extraction` (`total_matching`, `total_visible`, `extracted`, `truncated`, `empty_due_to_dom_mismatch`, …) and `diagnostics`.

**Key design decisions:**
- `accessible_name` never uses `el.value` for `input`/`textarea` — prevents business data leaking into locators
- `href_raw` stores the raw relative path; `href` stores the resolved absolute URL. Locators use `href_raw` for CSS selectors (`a[href="/Dashboard"]` matches; `a[href="https://..."]` does not)
- Sibling trigger detection uses `el.getAttribute('role')` not a local JS variable (prevents `ReferenceError`)

---

## 10. Locator architecture

### 10.1 Candidate generation (`locator/candidates.py`)

Generates a prioritised list of locator candidates per element. Strategies in priority order:

| Priority | Strategy | Description |
|---|---|---|
| 1 | `test_id` | `data-testid` / `data-cy` |
| 2 | `role` | `get_by_role(role, name=accessible_name, exact=True)` |
| 2 | `columnheader_css` | `[role='columnheader']:has-text(...)` for column headers |
| 3 | `label` | `get_by_label(label, exact=True)` |
| 3 | `listbox_option` | `[id=<listbox_id>].get_by_role("option", name=v, exact=True)` — listbox options scoped by parent listbox's React `useId` (`parent_listbox_id` from `dom.py`) |
| 4 | `id` | `[id="..."]` (stable IDs only) |
| 4 | `label_partial` | `get_by_label(prefix, exact=False)` — prefix before ": value" suffix (e.g. "Rows per page") |
| 4 | `css_listbox_option` | `[id=<listbox_id>] [role='option']:text-is(v)` — CSS fallback for listbox options when ARIA tree is suppressed |
| 5 | `name` | `[name="..."]` |
| 5 | `react_id` | `[id="..."]` for React `useId()` deterministic IDs (e.g. `:r2:`) — lower priority than stable ids |
| 5 | `xpath_pagination_total` | `page.locator(container).locator("xpath=.//input[@type='number']/following-sibling::button[not(@aria-label)][1]")` — total-pages indicator button located by DOM structure, independent of its current numeric value |
| 5 | `css_pagination` | `{container} button:text-is({page_number})` — navigable pagination page-number button, value-dependent |
| 6 | `placeholder` | `get_by_placeholder(...)` |
| 6 | `css_pagination_total` | `input[type='number'] ~ button:not([aria-label]):not([title])` — CSS sibling fallback for total-pages indicator when XPath fails |
| 7 | `title` | `get_by_title(...)` |
| 7 | `href_nav` | `aside/header/nav a[href="..."]` — scoped to nav container |
| 7 | `sibling_trigger_css` | `[aria-label=X] ~ button[title=Y]` — Open/Clear sibling triggers |
| 8 | `href` | `a[href="..."]` using raw relative href |
| 8 | `sibling_trigger_label` | `get_by_label(X).locator("xpath=..").locator("button[title=Y]")` |
| 8 | `css_column_header_button` | `[role="columnheader"][aria-label=X] button[title=Y]` — Sort/Menu button scoped to its column header |
| 9 | `css_text` | `button:has-text(...)` — bypasses aria-modal traps |
| 9 | `css_text_no_aria` | `button:not([aria-label]):has-text(...)` — disambiguates text-only buttons from same-named aria-label buttons |
| 9 | `aria_label_css` | `[aria-label="..."]` — icon buttons with suppressed ARIA tree |
| 9 | `role_no_name` | `get_by_role(role)` — when label came from visual `<label>` only |
| 9 | `css_role_named` | `[role="X"][aria-label="Y"]` — bypasses `aria-hidden` ancestors |
| 10 | `row_last_button` | Last button in row — unnamed "⋮" action trigger |
| 10 | `css_type` | `input[type='number']` / `input[type='checkbox'][aria-label=X]` — typed input fallbacks |
| 10 | `css_role` | `[role="X"]` — raw DOM role, last resort when count=1 |
| 10 | `css_icon_class` | `button:has([class*="fa-..."])` — icon-class fallback |
| 10 | `css_svg_testid` | `button:has(svg[data-testid=X])` — MUI SVG icon testid |
| 10 | `css_column_header_nth` | `[role="columnheader"]:nth(n)` scoped to header row — unnamed column headers by position |
| 10 | `css_sibling_id` | `[id=X] ~ target` / `[id=X] ~ * target` / XPath `following::` — element adjacent to a known sibling anchor |
| 11 | `css_no_name_button` | Full CSS negative-attribute selector — only anonymous button on page (count=1) |
| 11 | `css_no_name_input` | Full CSS selector — only anonymous text input on page (count=1) |
| 11 | `css_dialog_input_nth` | `input[type=X]:nth(n)` inside named dialog — positional fallback for unlabelled dialog inputs |
| 11 | `css_aria_controls` | `[aria-controls="X"]` — unnamed combobox/container by its popup's id |
| 99 | `xpath_text` | `xpath=//tag[normalize-space(.)='text']` — exact full-text XPath, absolute last resort |

**Scoping:** Row-scoped candidates include `scope: {type: "table_row", table_index, row_index}`. Dialog-scoped candidates include `scope: {type: "dialog", name}`. `build_locator` applies the scope only for `test_id`, `role`, `label`, `name`, `placeholder`, `title`, `css_text`, `role_no_name`, `row_last_button`, `css_icon_class` and the `sibling_trigger_*` strategies. `id`, `href`, `href_nav`, `aria_label_css`, `columnheader_css`, `css_type` and `css_role*` are always page-level.

LLM-proposed candidates (§10.3) use only `role`, `label`, `test_id`, `id`, `name`, `placeholder`, `title` or `href`, carry `resolution_source: "llm"`, and have their priority clamped to 1–50.

**Duplicate handling:** Navigation links that appear in both top-nav and sidebar (count=2) are handled with `.first` via the `first_of_duplicates` flag set during secondary validation.

### 10.2 Validation (`locator/validator.py`)

```
candidates_for(element)
       |
       v (sorted by priority)
  build_locator(page, candidate)
       |
       v
  loc.count() / is_visible() / is_enabled()
       |
  valid? → break (short-circuit)
       |
  no valid found?
       |
       v (secondary pass)
  href/href_nav count>1 → try .first.is_visible()
```

**Scope resolution:**
- `table_row` scope: `table.nth(i).locator('tr,[role="row"]').nth(j)`
- `dialog` scope: `get_by_role("dialog", name=..., exact=False)` — `exact=False` tolerates whitespace and aria-labelledby variations

**Validity rule:** `count == 1 && visible`, plus `enabled` when `require_enabled`, plus a successful `click(trial=True)` when `require_actionable`. Snapshot-time validation uses `require_enabled=False`, so a **disabled element can be `validated`**. Click-trial validation is used only for the controls the explorer actually clicks.

**Validation output:**

```json
{
  "selected_locator": { "strategy": "role", "value": "link", "name": "Dashboard", "priority": 2 },
  "validation_status": "validated" | "unresolved",
  "identification_status": "unique_visible" | "unresolved",
  "action_ready": true | false,
  "actionability_status": "passed" | "failed" | "not_checked",
  "selected_candidate_validation": { "candidate": {...}, "count": 1, "unique": true, "visible": true, "enabled": true, "actionable": null, "valid": true },
  "candidates": [ ... ]
}
```

`validate_candidates` itself returns only `validated` or `unresolved`. The controller adds or replaces fields afterwards:
- Pass 2 adds `hover_required: true` and `hover_target: {type: "table_row", table_index, row_index}`.
- Pass 3 **replaces** the record with `validation_status: "inferred"`, `menu_trigger_required` and `menu_trigger_context`. That record has **no** `action_ready`, `actionability_status` or `selected_candidate_validation`, and its `selected_locator` carries `inferred: true`.
- Pass 4 adds `hover_required: true` and `hover_target: {type: "column_header", table_index, column_index}` on newly-discovered column-header elements.
- LLM job 1 adds `resolution_method` (`llm_fallback` or `python_candidates_after_llm`).

The full semantics are in `data-contracts.md` §4.

### 10.3 LLM fallback (`intelligence/locator_resolver.py` / `intelligence/gemini.py`)

Flow:
1. Collect unresolved elements (no `selected_locator`, not `<table>`, not sensitive)
2. Send to the active provider (Ollama or Gemini, via `make_locator_resolver`) in one batch (max `LLM_LOCATOR_MAX_ELEMENTS`)
3. Provider returns structured JSON candidates grounded in extracted DOM attributes
4. Each proposal is verified against extracted evidence (grounding check)
5. Verified proposals are validated with Playwright
6. Only Playwright-validated results are saved

Controlled by `LLM_LOCATOR_FALLBACK`, `LLM_LOCATOR_MAX_ELEMENTS` and `LLM_PROVIDER`.

- **Grounding check** (`_candidate`): a proposed value must exactly equal an attribute the element already has (role, label/field_name, test_id, stable id, name, placeholder, title or href). Anything else is discarded.
- **Caching:** controller results are stored in `ai_cache`, keyed by (URL, unresolved fingerprints). **Known defect (§17, D4):** cached results are keyed by integer element index, but JSON round-tripping turns those keys into strings. A cache hit therefore never matches an element, so cached resolutions are silently not applied. Login-page resolutions are not cached at all.

---

## 11. Element classification (`browser/actions.py`)

Each element is classified before any interaction:

| Classification | Meaning (as enforced) |
|---|---|
| `SAFE_TO_EXPLORE` | May be clicked by the deterministic loop (§8.5). Links are followed by the URL queue instead. |
| `REQUIRES_VALIDATION` | Never clicked deterministically. May be clicked **only** if the LLM planner proposes it (`llm_approved`, §8.6). No human review step exists. |
| `BLOCKED` | Never executed. `execute_planned_action` rejects it even when the LLM has approved it. |

`label` below means `accessible_name + text + title + aria_label`. `classify_element` applies these rules **in order**; the first match wins:

1. `disabled`, `sensitive` or `download` → **BLOCKED**
2. `<a>` with `href`: label matches the navigation-block list (delete, remove, save, submit, approve, reject, pay, purchase, send, download, export, logout, sign out, confirm, process, execute, lock, unlock, reset, retry, reprocess, post, release) → **BLOCKED**; otherwise → **SAFE**
3. `<input type=button|image>`: label matches `SAFE_LABEL` → **SAFE**, otherwise **REQUIRES_VALIDATION**. Note that the `BLOCKED` keywords are **not checked** for these inputs.
4. Other `input`, `textarea`, `select`, `option`: `select` → SAFE; combobox/listbox role → SAFE if it has `aria-haspopup`, otherwise REQUIRES_VALIDATION; everything else (text fields, checkboxes, radios) → **BLOCKED**, because fields are inventoried and never filled or toggled
5. `type` attribute matching submit, reset, file or password → **BLOCKED**
6. Label matches `BLOCKED` (delete, remove, save, update, **create, new**, submit, approve, reject, pay, purchase, send, upload, download, export, import, assign, allocate, confirm, process, execute, lock, unlock, reset, retry, reprocess, post, release, cancel transaction, logout, sign out) → **BLOCKED**
7. `href` to `.pdf/.csv/.xls(x)/.zip` → BLOCKED; any other `href` → SAFE
8. `interaction_kind == pagination` → SAFE, unless it is plain span/div/p/td/li text (BLOCKED)
9. Role tab, menuitem or columnheader; `aria-expanded` set; or `aria-haspopup` in menu/listbox/tree/grid/dialog → **SAFE**
10. Button or link (role or tag, or `<summary>`): label matches `SAFE_LABEL` (view, detail(s), preview, show, open, more, options, audit, history, activity, expand, collapse, close, dismiss, back, home, **add, new, create, filter**) → SAFE; otherwise → **REQUIRES_VALIDATION**
11. Anything else → REQUIRES_VALIDATION

**What this means in practice:**
- "Add" and "Filter" buttons → SAFE, so they are clicked deterministically.
- "New" and "Create" buttons → BLOCKED by rule 6, which runs before rule 10. So adding `new`/`create` to `SAFE_LABEL` has **no effect** on buttons. But `<input type=button value="Create">` → SAFE through rule 3 (§17, D1).
- "Search" buttons → REQUIRES_VALIDATION, so they are clicked only if the LLM proposes them.

**Execution guards in `execute_planned_action`:**
1. Classification gate (above)
2. Out-of-scope `href` rejected
3. Locator re-validated with `require_enabled` and `require_actionable` (unresolvable → `unresolved`)
4. Only `click` or `hover`
5. `expect_download` listener (700 ms): a download that starts anyway → `blocked_download`
6. A post-action URL outside scope → `go_back`, status `reverted`

The result `status` is one of `executed`, `rejected`, `unresolved`, `failed`, `blocked_download`, `reverted` or `no_interaction`.

---

## 12. SQLite persistence (`knowledge/store.py`)

The database is the persistent source of truth. JSON exports are generated from it.

The connection uses `PRAGMA foreign_keys=ON`, `journal_mode=WAL` and `synchronous=NORMAL`. Opening a `KnowledgeStore` **creates the file and the schema if they are missing**, and runs in-place column migrations. This applies to the read API too (`data-contracts.md` §1.4).

### Schema tables (all 10, verified against `store.py` and `knowledge.db`)

| Table | Key columns | Written by | Purpose |
|---|---|---|---|
| `pages` | `id`, `url` UNIQUE, `title`, `page_type`, `status`, `depth`, `first_seen`, `last_seen` | `upsert_page` | One row per normalised URL. `depth` keeps its first value. |
| `snapshots` | `page_id`, `captured_at`, `fingerprint`, `data` (full snapshot JSON) | `save_snapshot` | Raw snapshot history. Grows on every save and is **not exported**. |
| `page_states` | `page_id`, `fingerprint` (UNIQUE per page), `status`, `element_count`, `truncated`, `first_seen`, `last_seen` | `save_snapshot` | Distinct UI states. Fingerprint = digest(url, page_type, headings, dialogs, element fingerprints). |
| `elements` | `state_id`, `page_id`, `dom_index`, `fingerprint` (UNIQUE per state), `data` (element JSON) | `save_snapshot` | Elements per state |
| `locators` | `state_id`, `page_id`, `element_fingerprint`, `data` (validation JSON), `status`, `updated_at` | `save_locator` | At most one row per (page, state, element). Replaced on each save; orphaned rows are pruned. |
| `interaction_actions` | `state_id`, `element_fingerprint`, `action`, `status`, `result`, `attempted_at` (UNIQUE state+element+action) | `record_interaction` | Deterministic-loop interactions only |
| `transitions` | `source_page_id`, `source_state_id`, `target_url`, `target_state_id`, `action` (trigger JSON), `result`, `created_at` | `transition`, `link_pending_transitions` | Observed state-to-state and page-to-page edges |
| `ai_cache` | `cache_key` PK, `response`, `created_at` | `put_ai_cache` | Planner plans and controller locator resolutions |
| `ai_actions` | `page_id`, `cache_key`, `action`, `result`, `created_at` | `record_ai_action` | LLM-planned actions and their results. **Not exported** in schema 1.2. |
| `events` | `event_type`, `payload`, `created_at` | `event` | Diagnostics and audit trail |

Event types emitted by the code: `page_discovered`, `navigation_failed`, `navigation_not_confirmed`, `navigation_redirected`, `interaction_attempted`, `url_transition`, `pagination_sampled`, `page_action_limit_reached`, `ai_plan_created`, `ai_plan_failed`, `llm_locator_resolution`, `llm_locator_resolution_failed`, `login_llm_locator_resolution_failed`, `empty_dom_diagnostic`, `dom_extraction_incomplete`, `authentication`, `authentication_blocked_discovery`, `login_page_captured`, `login_page_state_captured`, `login_page_snapshot_incomplete`, `login_expanded_snapshot_incomplete`, `login_form_expansion_not_captured`, `anonymous_login_page_not_detected`, `anonymous_login_capture_failed`.

**Persistence across runs:** the database accumulates. A new run upserts pages and states and replaces locator rows for the states it revisits. Pages it doesn't revisit keep their old data. A run's `discovery_report.json` describes **that run only**, while `get_page_data()` and the JSON exports describe **the whole database**.

### Deduplication

Intra-state deduplication only: within one state, an element with matching `(state_id, fingerprint)` is upserted rather than inserted twice. Cross-state migration (overwriting `state_id` on matching fingerprint+dom_index) was removed — elements are strictly per-state.

---

## 13. JSON export format (`knowledge/store.py` → `main.py`)

**Schema version: 1.2**

One JSON file per discovered URL, written to `discovery_output/pages/`.

### Top-level structure

```json
{
  "schema_version": "1.2",
  "page": {
    "url": "...", "title": "...", "page_type": "...", "status": "...",
    "depth": 0, "first_seen": "...", "last_seen": "..."
  },
  "elements": {
    "<fingerprint>": {
      "index": 0, "tag": "a", "accessible_name": "Dashboard",
      "href_raw": "/Dashboard", ...
    }
  },
  "states": [
    {
      "state_id": 1, "state_fingerprint": "...",
      "first_seen": "...", "last_seen": "...",
      "status": "discovered", "element_count": 42, "truncated": false,
      "elements": [
        {
          "element_fingerprint": "<fingerprint>",
          "locators": [
            {
              "validation_status": "validated" | "inferred" | "unresolved",
              "updated_at": "...",
              "validation": { "selected_locator": {...}, "candidates": [...] }
            }
          ],
          "interactions": []
        }
      ],
      "opened_by": [...],
      "opens": [...]
    }
  ],
  "transitions": [...]
}
```

### Key design decisions in schema 1.2

- **Element definitions are stored once** in the top-level `elements` dict, keyed by fingerprint. States reference fingerprints only — nav/header elements that appear in every state are not repeated.
- **Redundant fields stripped** from element dicts: `locator_candidates`, `locator_validation`, `action_classification` (all redundant with `locators[0].validation`).
- **Null/empty fields dropped** from element dicts to reduce file size.
- **Locators remain per-state** — the same element may validate differently across states (e.g. a nav link is `validated` in state 1 but `unresolved` in state 2 when a dialog is open).
- **Elements without candidates** have `locators: []`, because no locator row is written.
- **Transitions** list every edge where this page is the source (`direction: "outgoing"`) or the `target_url` (`"incoming"`). Each state's `opens` / `opened_by` are filtered copies, by `source_state_id` / `target_state_id`.
- **Not exported:** `snapshots`, `ai_cache`, `ai_actions`, `events`.
- `main.py` deletes all `pages/*.json` and rebuilds them from the database on every run.

The authoritative field-by-field contract is in `data-contracts.md` §3–§5.

### Reading element data

To get properties of an element in a state:
```python
element_props = data["elements"][record["element_fingerprint"]]
locator       = record["locators"][0]["validation"]["selected_locator"]
status        = record["locators"][0]["validation_status"]
```

---

## 14. Expected end-to-end execution

1. Load `Settings` from `.env` (at import time)
2. Initialise SQLite (`knowledge/store.py`)
3. Launch Playwright, restoring the saved session if one is enabled and present
4. If a session was restored, capture the login page in an anonymous context
5. Open `APP_URL`, snapshot the login page (and its expanded state) if shown, then authenticate. On failure, stop after saving the login snapshot.
6. Start BFS URL discovery (`DiscoveryController`)
7. For each URL:
   a. `extract_dom()` → element list (each element classified while being validated)
   b. Generate candidates (`candidates_for`)
   c. Two-phase parallel validation (transient first, then stable)
   d. Hover-reveal retry for failed row-scoped elements
   e. Menu-item inference for table-row dropdown items
   f. Column-header hover-reveal discovery (listing_table pages)
   f. LLM job 1: locator resolution for remaining unresolved elements (if enabled)
   g. Persist snapshot, state, elements and locators to SQLite; queue safe links
   h. Deterministic loop: click untried `SAFE_TO_EXPLORE` controls → new states and transitions, continuing from each new state
   i. LLM job 2: the planner proposes at most one more action (SAFE or REQUIRES_VALIDATION) → state and transition
8. Continue until the queue is empty or `MAX_PAGES` is reached
9. `run_discovery()` returns the report with `_auth_state_data`
10. `main.py` writes `auth_state.json`, rebuilds `pages/*.json` from SQLite, and writes `discovery_report.json`

---

## 15. Resolution rates

**Method.** For each page, take the unique element fingerprints. For each fingerprint, take the best status across states (validated > inferred > unresolved). Effective rate = (validated + inferred) / elements that have a locator row. Elements with no candidates have no locator row and are listed separately.

### 15.1 Verified current results: `applications/admin-portal/discovery_output/knowledge.db`, run of 2026-12-10/11

Run configuration: `MAX_PAGES=1`, `USE_SAVED_AUTH=true` for page runs, `LLM_PROVIDER=ollama`. Six pages run in sequence. BER re-run on 2026-12-11 after engine change `ch20261211-pagination-total`; all four table pages re-run after `ch20261211-listbox-option`. Counts are cumulative best-status per fingerprint across all states.

| Page | States | Unique elements | Validated | Inferred | Unresolved | Effective rate |
|---|---|---|---|---|---|---|
| Login | 6+ | 11 | 11 | 0 | 0 | **100.0%** |
| SLA Table | 13+ | 103 | 103 | 0 | 0 | **100.0%** |
| Bank Exchange Rate | 30+ | 286 | 286 | 0 | 0 | **100.0%** |
| Cash Tracker | 18+ | 272 | 272 | 0 | 0 | **100.0%** |
| Bank Statement Transactions | 25+ | 637 | 637 | 0 | 0 | **100.0%** |
| Admin Portal Home | 26+ | 277 | 277 | 0 | 0 | **100.0%** |
| **Total** | **118+** | **1,586** | **1,586** | **0** | **0** | **100.0%** |

Engine changes applied before this baseline: `ch20261211-pagination-total` (total-pages indicator button via structural XPath) and `ch20261211-listbox-option` (listbox options scoped by `parent_listbox_id`). See §17.

Elements typically left unresolved (observed historically):
- Anonymous `<input>` and `<button>` with zero HTML attributes — no candidates can be generated
- `div[role=combobox]` "Rows per page" — 7+ identical instances, never unique
- `ul[role=menu]` sort popup — only exists in DOM while menu is open

---

## 16. What is not in scope

The following are downstream capabilities, not part of the discovery engine:

- Executing generated test cases
- Performing business transactions
- Generating complete BRDs or test cases from requirements
- Automatically determining business correctness
- Using Figma as a mandatory input
- Using LLM-generated Python or browser scripts

These are built as separate components using the discovery output.

---

## 17. Notes for downstream integration

**Config evaluated at import time** (`config.py`): `os.environ` changes after import have no effect. Not a problem for normal `main.py` runs (each run is a fresh process). Code that imports the engine programmatically must use `with_overrides()`.

**`action_ready` is a snapshot-time flag, not an execution-time guarantee**: a `validated` locator means Playwright resolved exactly one visible element at snapshot time. `action_ready` reflects whether the element appeared enabled at that moment. The actual interactive state at test execution time (enabled, hovered into view, within an open dialog, etc.) must be evaluated against the live browser — `action_ready` is not the right filter for deciding which elements to interact with. `hover_required`, `parent_context`, and element `role`/`disabled` fields in the registry give the context needed to set up the right preconditions.
