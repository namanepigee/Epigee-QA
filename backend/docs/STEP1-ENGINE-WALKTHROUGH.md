# Step 1 (locator discovery engine): code walkthrough and review

Reviewed: 2026-11-18. Source reviewed: `/Users/namangupta/Downloads/epigee-ai-qa/qa-engine/discovery-engine/` (20 Python files, about 2,300 lines),
compared byte for byte with the copy integrated at `qa_engine/s01_locator_discovery/discovery-engine/`.

**Result of the comparison:** the two are identical except for three intentional edits (listed in section 9) and empty `__init__.py` files.
Nothing in the Downloads folder is missing from the integration. Line numbers below refer to the teammate's original files.

## 1. How one run goes (the whole picture)

```
main.py main()                          read Settings from the environment (APP_URL, APP_USERNAME, ...)
 -> discovery_engine.run_discovery()    one run
     1. BrowserManager.start()          Chromium, reuse auth_state.json when USE_SAVED_AUTH=true
     2. capture_anonymous_login_page()  only when a saved session exists: clean context, no credentials, records the login UI
     3. open APP_URL, wait for UI       up to 15 s for a visible control
     4. extract_dom() + save            record the login page BEFORE typing credentials
        "Login with password" button    if the password form is collapsed, expand it and record that second state too
     5. attempt_password_login()        the only code that types credentials
        not confirmed -> stop           record only the login page, never crawl while logged out (status authentication_required)
     6. storage_state saved             only after a confirmed login
     7. DiscoveryController.run()       breadth-first crawl (section 4)
 -> main.export_discovery_files()       pages/*.json (one per URL, from SQLite), discovery_report.json, auth_state.json
```

## 2. `config.py` (72 lines)

| Lines | What it does |
|---|---|
| 1-19 | `_bool`, `_optional_bool`, `_csv` turn environment text into values. |
| 22-72 | `Settings`: a frozen dataclass. Every default is read from the environment **when the module is imported**. A new process is needed to change settings, which is why every run is its own subprocess. |
| 24-30 | Site inputs: `APP_URL`, `APP_USERNAME`, `APP_PASSWORD`, `ALLOWED_DOMAINS`, `SAME_ORIGIN_ONLY`, `USE_SAVED_AUTH`, `STORAGE_STATE`. |
| 33-47 | Limits and LLM settings: `MAX_PAGES` (150), `MAX_ACTIONS_PER_PAGE` (30), `MAX_DEPTH` (10), timeouts, provider, `LLM_LOCATOR_FALLBACK`. |
| 48-52 | `DOM_MAX_ELEMENTS` (1000), `DOM_MAX_TEXT` (300), `redact_values = True` (fixed, not configurable). |
| 54-59 | `from_env(require_url)` refuses to start without `APP_URL`. |
| 61-72 | `with_overrides(**kw)` returns a copy; ignores unknown keys and `None` values. |

## 3. `discovery_engine.py` (468 lines): the public API

| Lines | Function | Meaning |
|---|---|---|
| 20-93 | `_save_snapshot_with_locators(page, snapshot, store, settings, ...)` | Used for login pages. For every element: classify (safe/blocked), generate candidates, validate them in the live page. Unresolved elements may go to the LLM resolver if `llm_locator_fallback`. Then `upsert_page`, `save_snapshot`, `save_locator`. Values are never read. |
| 96-200 | `capture_anonymous_login_page` | With a saved session the main browser is already logged in, so the login screen would never be seen. This opens a **clean context with no credentials**, records the login page, and if the password form is collapsed clicks "Login with password" to record the expanded form as a second state plus a transition between them. |
| 204-432 | `run_discovery(base_url, username, password, settings=..., **overrides)` | The orchestration in section 1. Always closes the store and browser in `finally`. Returns a report dict. It never writes files; `main.py` does. |
| 360-409 | authentication gate | If login is not `completed` or `already_authenticated`, it records the login page as `authentication_required` and **returns without crawling**. This prevents visiting app routes while logged out. |
| 435-457 | `get_page_data(url)`, `get_page_elements(url, state_id)` | Read stored data for one URL (all states, elements, locators). |
| 460-468 | `list_extracted_urls(base_url)` | All discovered URLs of the origin. |

## 4. `discovery/controller.py` (505 lines): the crawler

| Lines | Function | Meaning |
|---|---|---|
| 14-21 | `__init__` | `visited`, `queued`, `page_results`, `limit_reached`, and the (optional) locator resolver. |
| 23-26 | `normalize_url` | Drops `#fragment` and a trailing `/`. Query strings are kept (so `?page=2` is a different page; bounded by `MAX_PAGES`). |
| 28-38 | `allowed_url` | http/https only. `SAME_ORIGIN_ONLY` compares scheme and host. Otherwise `ALLOWED_DOMAINS` (host or subdomain). |
| 40-232 | `_snapshot` | **The locator-quality engine.** `extract_dom` -> for every element classify + `candidates_for` + `validate_candidates` (concurrency 15). Pass 1: dialogs and menus are validated first (they may close), then everything else. Pass 2: elements in table rows that failed are retried after hovering the row (hover-revealed Edit/Delete). Pass 3: menu items inside table rows that cannot be seen until the row menu opens get the highest-priority candidate as `inferred` with `menu_trigger_required`. Then the optional LLM fallback (skipped when `LLM_LOCATOR_FALLBACK=false`). Empty pages are recorded as diagnostics events. |
| 234-251 | `_queue_links` | Adds each safe same-scope `href` to the queue (depth + 1). At max depth it only records that links were left unexplored. Downloads are skipped. |
| 253-262 | `_action_signature` | Identity of a control (tag, role, name, table, section, kind) so equivalent row actions are tried once. |
| 264-277 | `_hover_row` | Hovers one table row. |
| 279-300 | `_validated_controls` | Safe, non-link controls, re-validated with `click(trial=True)` (Playwright checks the click would work **without clicking**). |
| 302-315 | `_save_state` | Writes the page, snapshot, and each element's locator to SQLite. |
| 317-481 | `_process_page` | Navigate -> snapshot -> save -> queue links -> loop: take the next untried safe control, click it through the guarded executor, record the interaction. If the URL changed, queue the new URL and record a transition. If the same URL, snapshot the new UI state (dialog, panel), save it, record the transition, continue from the new state. Stops at `MAX_ACTIONS_PER_PAGE`. Finally, optional LLM planner step for controls the rules left undecided. |
| 483-505 | `run` | Queue loop. Stops at `MAX_PAGES`. Status is `completed` only if the queue was emptied, no limit was hit, and no page was partial; otherwise `partial`. The note in the report says completed does not mean every workflow was explored. |

## 5. `browser/actions.py` (158 lines): the safety layer

| Lines | What |
|---|---|
| 7-12 | `BLOCKED` words: delete, remove, save, update, create, new, submit, approve, reject, pay, purchase, send, upload, download, export, import, assign, allocate, confirm, process, execute, lock, unlock, reset, retry, reprocess, post, hide, release, cancel transaction, logout, sign out. |
| 14-18 | `SAFE_LABEL` words: view, details, preview, show, open, more, options, audit, history, activity, expand, collapse, close, dismiss, back, home, add, new, create, filter, menu. |
| 23-84 `classify_element` | Order of rules: disabled / sensitive / download -> BLOCKED. Links: BLOCKED if the label has a destructive word, else SAFE (navigation). `input` buttons: SAFE only with a safe label. Other inputs and textareas: **BLOCKED** (never filled), except `select` and popup comboboxes. `type` submit/reset/file/password -> BLOCKED. Blocked words in the label -> BLOCKED. Files (pdf, csv, xlsx, zip) -> BLOCKED. Tabs, menu items, expandable and popup controls -> SAFE. Any other button with no clear label -> REQUIRES_VALIDATION. |
| 91-158 `execute_planned_action` | The only place that clicks. Rejects BLOCKED. Rejects REQUIRES_VALIDATION unless the LLM approved it. Rejects out-of-scope links. Re-validates the locator with a trial click. Clicks inside `expect_download` (a download is detected and reported as `blocked_download`). If the click leaves the allowed scope it goes back (`reverted`). |

**Consequence:** Submit, Save, Delete, Confirm and similar are located and validated, never clicked.
With `LLM_PROVIDER=none` nothing in REQUIRES_VALIDATION is ever clicked, so exploration is purely rule-based.

## 6. `locator/candidates.py` (133 lines) and `locator/validator.py` (165 lines)

`candidates_for(element)` returns a ranked list (lower number is tried first):

1. `test_id` (1)
2. `role` + accessible name (2); `columnheader_css` for column headers (2)
3. `label` (3)
4. `id` (4), only if the extractor marked it stable (framework-generated ids are skipped)
5. `name` (5), skipped when purely numeric
6. `placeholder` (6)
7. `title` (7); `href_nav` in aside/header/nav (7); `sibling_trigger_css` (7)
8. `href` (8); `sibling_trigger_label` (8)
9. `css_text` buttons/links by visible text (9, also bypasses modal blocking); `aria_label_css`; `role_no_name` for grids/lists/comboboxes; `css_role_named` (9)
10. `css_role`, `row_last_button` (the unnamed "..." in a row), `css_type` for unnamed numeric inputs, `css_icon_class` (10)

Scopes: a table row (table index + row index) or a dialog (by name). Scoped candidates are searched inside that region only.

`validate_candidates(page, candidates, require_enabled, require_actionable)`:
- Tries candidates in priority order and stops at the first **valid** one.
- Valid = `count == 1` AND visible AND (enabled if required) AND (trial click passes if required).
- Duplicate nav links (top bar plus sidebar, count 2+) are accepted as `.first` with `first_of_duplicates`.
- Returns `selected_locator`, `validation_status` (`validated` or `unresolved`), every candidate's evidence, and the actionability result.

`build_locator` maps each strategy to a Playwright call (`get_by_role`, `get_by_label`, `locator("[name=...]")`, `:has-text`, etc.).

## 7. `discovery/dom.py` (543 lines)

- 5-473 `DOM_SNAPSHOT_JS`, JavaScript run inside the page. It collects visible interactive elements (links, buttons, inputs, selects, ARIA roles) up to `DOM_MAX_ELEMENTS`, plus one structural record per table or grid (columns, row action types) **without reading any cell**.
- For each element: tag, type, role, accessible name (native label, `aria-labelledby`, wrapping label, `label for`, form-group heuristics for inputs only), id (plus whether it looks stable), name, placeholder, title, test id, href (secrets in query strings removed), parent context (dialog or table row), section, expanded/popup attributes, icon classes, sibling triggers.
- **Privacy:** `sensitive` marks password, hidden, file, token, ssn, card and account-number fields and, on login pages, username fields. Values are never read.
- Also detects `is_authentication_page` and `page_type` (authentication / other).
- 474-484 `wait_for_interactive_dom`; 486-539 `extract_dom` (up to 3 attempts when the DOM is not ready yet); 541-543 `diagnose_page`.

## 8. Remaining files

- `authentication/login.py` (124 lines): password detection, username detection, submit detection, disabled-button wait, instrumented click, then outcome statuses (see section 9 for what changed).
- `browser/manager.py` (31 lines): launch browser, create context (loads `auth_state.json` when allowed), `get_storage_state`, `close`.
- `knowledge/store.py` (511 lines): SQLite. Tables: pages, snapshots, page_states, elements, locators, interaction_actions, transitions, ai_cache, ai_actions, events. `element_fingerprint` is a hash of identity fields (not values), so the same element is recognised across runs. `save_snapshot` upserts states and elements and deletes locator rows that no longer match an element. `get_page_discovery_data` assembles the schema 1.2 page document.
- `intelligence/`: `providers.py` picks the provider; `ollama.py`, `gemini.py` implement the action planner and `locator_resolver.py` / Gemini the locator proposals. They return JSON only and Python validates every proposal. Not used when `LLM_PROVIDER=none`.
- `main.py` (92 lines): entry point; rebuilds `pages/*.json` from SQLite every run, writes `auth_state.json` and `discovery_report.json`.

## 9. What we changed (and why)

1. `authentication/login.py`: the original needed exact button text ("login", "log in", "sign in", "submit") and failed with a decoy button, an arrow in the label, or an unusual label. Now: the form is found from the password field, the submit control is searched inside that form (own submit control, only button, prefix label match), then page-wide; Enter in the password field is the fallback; single-page-app success (form disappears with no URL change) is recognised. A wrong password is still reported as `login_failed`.
2. `intelligence/none.py` + `providers.py`: `LLM_PROVIDER=none` returns a planner and resolver that propose nothing. Default in this product.
3. Everything else in the engine is untouched.

Outside the engine: `s01/service.py` (runs it as a subprocess with no LLM), `s02/discovery.py` (merges into the database), `s02/crawl_import.py` (schema 1.2 to registry), `s04/bundle.py` (generates the pytest script).

## 10. Review findings (not changed; need your decision)

| # | Finding | Impact | Suggested handling |
|---|---|---|---|
| F1 | `controller.py` 371-387 then 429-478: after a click that **changes the URL**, the loop breaks, but the LLM planner step still runs with the **old page's snapshot against the new page**. | Only matters with an LLM planner. With `none` it does nothing. | Skip the LLM step when the page URL is no longer the one being processed. |
| F2 | `_validated_controls` is called on every loop iteration and trial-clicks every safe control each time. | Slow on pages with many controls (cost grows with the square of the control count). | Cache validation per state fingerprint. |
| F3 | `classify_element` rule order: a button labelled "Add new customer" is BLOCKED ("new") but "Add" is SAFE, and "Add"/"Create"/"New" is in `SAFE_LABEL`. | Behaviour is inconsistent; opening an Add form is allowed only by label luck. This is the open owner decision D2 in the teammate's register. | Decide the policy for opening forms, then align the two word lists. |
| F4 | Query strings are kept in `normalize_url`. | Pages like `?page=2` or `?id=...` count as separate pages (bounded by `MAX_PAGES`). | Optional: strip known paging parameters. |
| F5 | `gemini.py` puts the API key in the request URL (the teammate already lists this). | Key can leak into logs. Not used with `none`. | Send it in a header. |
| F6 | `auth_state.json` holds session cookies in plain JSON. | Gitignored; in our backend it lives under the project's storage folder. | Keep out of backups and git (already ignored). |
| F7 | `Settings` reads the environment at import. | A long-lived server cannot change settings without a new process. | Already handled: each run is a fresh subprocess. |

The teammate's `.claude/` workflow (campaign skills and reviewer agents) and `applications/admin-portal/application-config.yaml` are development tooling and a descriptive file. Nothing in the engine reads them, so they are not part of the runtime integration.
