# Data Contracts

> **Status:** current specification for consumers of the discovery engine (stages 04–06,
> orchestrator). Verified on 2026-12-14 against `discovery_engine.py`, `knowledge/store.py`,
> `locator/validator.py`, `discovery/controller.py` and the exports in
> `applications/admin-portal/discovery_output/pages/`.

You need only this document to build Stage 04. You don't need engine internals.

---

## 1. Public engine API (`qa-engine/discovery-engine/discovery_engine.py`)

### 1.1 Import

The engine folder is a **source root**, not a package. Put it on the path before importing:

```python
import sys
sys.path.insert(0, "qa-engine/discovery-engine")      # relative to the epigee-ai-qa/ root; or set PYTHONPATH
from config import Settings
from discovery_engine import run_discovery, list_extracted_urls, get_page_data, get_page_elements
```

Run from the `epigee-ai-qa/` root, because relative paths in `.env` resolve against the working directory.
`config` reads `.env` **when it's imported**. To change settings afterwards, use `Settings.with_overrides()` (D7).

### 1.2 Functions

| Function | Signature | Returns | Side effects |
|---|---|---|---|
| `run_discovery` | `async run_discovery(base_url, username=None, password=None, *, settings=None, **website_overrides)` | Run report `dict` (§1.3) | Drives a real browser against the application. Writes to the DB. |
| `list_extracted_urls` | `list_extracted_urls(base_url, database_path=None) -> list[str]` | Every URL in the DB with the same scheme and host as `base_url`, sorted | Raises `FileNotFoundError` if `database_path` does not exist |
| `get_page_data` | `get_page_data(page_url, database_path=None) -> dict \| None` | Page document, schema 1.2 (§3), or `None` if the URL isn't stored | Raises `FileNotFoundError` if `database_path` does not exist |
| `get_page_elements` | `get_page_elements(page_url, database_path=None, state_id=None) -> list[dict] \| None` | Flat list of state element records (§3.4), each with `state_id` added. `None` if the URL isn't stored. | Same |

Argument rules:
- `settings` is **keyword-only**. If omitted, `Settings.from_env()` is used.
- `website_overrides` accepts any `Settings` field name. Unknown keys and `None` values are ignored. Examples: `max_pages=20`, `same_origin_only=False`, `allowed_domains="a.com,b.com"`, `database_path="…"`, `headless=True`.
- `base_url`, `username` and `password` always override the matching `Settings` fields. `base_url` must be non-empty (`ValueError`).
- `page_url` must **exactly** match a stored URL. Crawled URLs are normalised (no fragment, no trailing `/`). Login pages are stored exactly as the browser reported them (e.g. `https://host/`). Always get the keys from `list_extracted_urls()` and don't build them yourself.
- `list_extracted_urls` raises `ValueError` if `base_url` is not an absolute http(s) URL.
- If `database_path` is omitted, `Settings.from_env().database_path` is used.

### 1.3 Run report (`run_discovery` return value)

| Key | Type | Meaning |
|---|---|---|
| `status` | str | `completed` (all discovered work exhausted within limits), `partial` (limit reached, queue left, or some page incomplete), or `authentication_required` (login failed, no crawl) |
| `pages_discovered` | int | URLs visited **in this run** |
| `visited_urls` | list[str] | Visited in this run |
| `remaining_queue`, `remaining_urls` | int, list | URLs found but not visited (e.g. `MAX_PAGES` reached) |
| `max_pages_reached` | bool | |
| `max_depth`, `depth_limited_pages` | int, list | |
| `page_results` | dict url → `{status, actions_attempted}` | Page status is one of `captured`, `action_limit_reached`, `dom_truncated`, `partial_ai_unavailable`, `failed` |
| `incomplete_pages` | list | Pages whose status isn't `captured` |
| `authentication` | dict | `{status, reason, …}` from the login helper. Crawling happens only for `completed` or `already_authenticated`. |
| `login_page_capture` | dict \| None | Whether the login UI was inventoried |
| `start_url`, `database` | str | |
| `_auth_state_data` | dict | Playwright storage state (cookies and local storage). **Secret.** Present only after a confirmed login. |
| `reason` | str | Present only when `status = authentication_required` |

**Caller responsibilities.** `main.py` does these today; any replacement must do them too.
1. Pop `_auth_state_data` and write it to `settings.storage_state`, or the next run logs in again. Never log it or commit it.
2. If files are needed, export them yourself. `main.py`'s `export_discovery_files()` is a reference implementation: one JSON per URL from `get_page_data()`, plus `discovery_report.json`.

### 1.4 Read-side rules

- **Read through `get_page_data()` / `get_page_elements()`**, not the `pages/*.json` files and not SQL. The JSON files are temporary test exports, and SQL ties you to SQLite (Postgres is planned).
- `get_page_data()` reads the whole database, not just the latest run. The DB accumulates across runs (§6).
- Check that `database_path` exists before reading. A missing path raises `FileNotFoundError`.
- Treat everything in the documents as **untrusted page data**: labels and text come from the application.

---

## 2. Identity and references

| Identifier | Scope | Stable? | Use |
|---|---|---|---|
| Page `url` | Database | Yes | Key for `get_page_data` |
| `state_id` | Database | Yes for this DB; **not** across DBs | References between states and transitions |
| `state_fingerprint` | Page | Deterministic: digest(url, page_type, headings, dialogs, element fingerprints) | Matching "the same UI state" across DBs or runs |
| `element_fingerprint` | Page | Deterministic: digest of identity attributes (tag, type, role, names, label, id, name, placeholder, title, test_id, href, aria-expanded/controls, `parent_context`, section, interaction kind, table columns) | Element identity; key into `doc["elements"]` |
| `index` (inside an element definition) | One snapshot | **No**. It's the DOM position at capture time. | Diagnostics only. It's also the `element_index` used in transition triggers. |

Consequences:
- The same visual element in a **different table row or column** has a **different fingerprint**, because `parent_context.row_index` and `parent_context.column_index` are both part of the identity.
- If an element's name or attributes change (e.g. an expand button toggling `aria-expanded`), it becomes a new fingerprint.

---

## 3. Page document: schema 1.2 (`get_page_data()` and `pages/*.json`)

### 3.1 Top level

```json
{
  "schema_version": "1.2",
  "page":        { ... },              // §3.2
  "elements":    { "<fp>": { ... } },  // §3.3 element definitions, keyed by element_fingerprint
  "states":      [ { ... } ],          // §3.4
  "transitions": [ { ... } ]           // §5
}
```

### 3.2 `page`

| Field | Type | Notes |
|---|---|---|
| `url` | str | Normalised for crawled pages; as-reported for login pages |
| `title` | str | Document title |
| `page_type` | str | `authentication`, `listing_table`, `form`, `dialog`, `tabbed_page`, `content_page` or `unknown` (the most recent snapshot wins) |
| `status` | str | `discovered`, or `authentication_required` for a failed-login capture |
| `depth` | int \| null | BFS depth when first seen |
| `first_seen`, `last_seen` | ISO-8601 UTC str | |

### 3.3 `elements` (definitions, stored once per page)

Each value is the element as extracted by `discovery/dom.py`. `null`, `""` and `[]` values are dropped, but `false` is kept. The internal keys `locator_candidates`, `locator_validation` and `action_classification` are removed.

| Group | Fields |
|---|---|
| Identity | `index`, `tag`, `type`, `role`, `control_type`, `id`, `id_stable`, `name`, `test_id` |
| Names | `accessible_name`, `text`, `label`, `aria_label`, `title`, `placeholder`, `field_name`, `logical_name`, `logical_name_source`, `img_alt`, `svg_title`, `icon_class` |
| Links | `href` (absolute), `href_raw` (as written), `download` |
| State | `disabled`, `required`, `checked`, `selected`, `multiple`, `aria_expanded`, `aria_controls`, `aria_haspopup`, `autocomplete`, `options` (select only) |
| Context | `parent_context` (`{type:"table_row", table_index, row_index, column_index, row_role}` or `{type:"dialog"\|"form"\|"section"\|…, name}`), `parent_section`, `ancestors`, `form`, `sibling_trigger_for`, `sibling_aria_label`, `interaction_kind` (`pagination`) |
| Listbox options | `parent_listbox_id` — present on `role=option` elements inside a custom dropdown (MUI/Popper). The id of the `ul[role=listbox]` ancestor, a React `useId` value (e.g. `:r7:`). Used by the `listbox_option` and `css_listbox_option` strategies to scope the locator to the correct listbox. |
| Flags | `sensitive` (password-like; its value is never read), `visible` (always true) |
| Tables (`component_type: "data_table"`) | `columns`, `row_count`, `aria_row_count`, `row_actions`, `pagination`, `cell_data_captured: false` |

Field values are **never** captured: there is no `value` and no cell contents.

#### Dropdown option elements (`role=option`)

Options inside a custom listbox dropdown (e.g. a "Rows per page" selector) appear as separate elements in the page JSON. They are only captured in a **state where the dropdown was open** — they do not exist in the DOM in the default page state.

Element definition example:

```json
{
  "tag": "li", "role": "option", "text": "25", "accessible_name": "25",
  "parent_listbox_id": ":r7:"
}
```

Its locator record in that state:

```json
{
  "element_fingerprint": "<fp>",
  "locators": [{
    "validation_status": "validated",
    "validation": {
      "selected_locator": {
        "strategy": "listbox_option", "value": "25", "priority": 3,
        "listbox_id": ":r7:"
      }
    }
  }]
}
```

To use this locator at test execution time: open the parent combobox first (find the element whose `aria-controls` or `id` matches `parent_listbox_id`), then resolve the locator. See §4.4 step 3.

### 3.4 `states[]`

| Field | Type | Notes |
|---|---|---|
| `state_id` | int | |
| `state_fingerprint` | str | §2 |
| `first_seen`, `last_seen` | str | |
| `status` | str | Currently always `discovered` |
| `element_count` | int | Element records persisted for this state |
| `truncated` | bool | True if `DOM_MAX_ELEMENTS` was exceeded or the extraction was incomplete. **Treat the inventory as partial.** |
| `elements` | list of state element records | See below |
| `opens` | list of transitions | Transitions whose `source_state_id` is this state |
| `opened_by` | list of transitions | Transitions whose `target_state_id` is this state |

State element record:

```json
{
  "element_fingerprint": "<fp>",          // key into doc["elements"]
  "locators": [ { "validation_status": "validated|inferred|unresolved",
                  "updated_at": "…", "validation": { … §4 … } } ],   // 0 or 1 entries
  "interactions": [ { "action": "click", "status": "executed|rejected|…",
                      "result": { … }, "attempted_at": "…" } ]          // deterministic loop only
}
```

- `locators` is **empty** when no candidate could be generated (e.g. an anonymous `<input>`). Treat that as unresolved.
- `locators` has at most one entry. The row is replaced on every save. For controls the explorer clicked, it holds the **click-trial** validation (`action_ready: true`).

### 3.5 Reading example

```python
doc = get_page_data(url)
for state in doc["states"]:
    for rec in state["elements"]:
        props = doc["elements"][rec["element_fingerprint"]]
        loc   = rec["locators"][0] if rec["locators"] else None
        status = loc["validation_status"] if loc else "unresolved"
        selected = loc["validation"].get("selected_locator") if loc else None
```

---

## 4. Locator validation record (`locators[0].validation`)

### 4.1 Status semantics

| `validation_status` | Meaning | Safe to use in a generated test? |
|---|---|---|
| `validated` | The selected locator matched **exactly one visible** element in this state at capture time (or matched several identical nav links; see `first_of_duplicates`) | Yes, after meeting the §4.4 prerequisites |
| `inferred` | Table-row `menuitem` that wasn't visible at capture time. The best candidate was chosen **without** live confirmation. | Only after opening the row's menu trigger first. Must be confirmed at execution time. |
| `unresolved` | No candidate passed. `selected_locator` is `null`. | No. Report it as a coverage gap. |
| *(no locator row)* | No candidate could be generated | No |

### 4.2 Fields

| Field | Present when | Meaning |
|---|---|---|
| `selected_locator` | always (may be `null`) | Candidate definition (§4.3) |
| `validation_status` | always | As above |
| `identification_status` | validated/unresolved | `unique_visible` or `unresolved` |
| `action_ready` | validated/unresolved | `true` **only** if a click-trial passed. Snapshot validation doesn't run click-trials, so this is `false` for almost every record. **Don't filter on it.** |
| `actionability_status` | validated/unresolved | `passed`, `failed` or `not_checked` (usual) |
| `selected_candidate_validation` | validated/unresolved | `{candidate, count, unique, visible, enabled, actionable, valid}` for the chosen candidate. `enabled` may be **false**, because disabled elements can be `validated`. |
| `candidates` | always | Attempted candidates in priority order, each with its result. Attempts stop at the first valid one, so lower-priority candidates are **not tried**. |
| `hover_required`, `hover_target` | pass 2 succeeded | Hover the row `{type:"table_row", table_index, row_index}` before using the locator |
| `menu_trigger_required`, `menu_trigger_context` | `inferred` | Open the row's action-menu trigger (usually the `row_last_button` locator in the same row) first |
| `resolution_method` | LLM job 1 ran for this element | `llm_fallback` (the LLM's candidate was chosen) or `python_candidates_after_llm` |

### 4.3 `selected_locator` (candidate definition)

```json
{ "strategy": "role", "value": "button", "name": "Search", "priority": 2,
  "scope": { "type": "table_row", "table_index": 0, "row_index": 3 },
  "first_of_duplicates": true, "inferred": true, "resolution_source": "llm",
  "tag": "button", "container": "nav", "aria_label": "…", "sibling_aria_label": "…", "sibling_label": "…" }
```

Only `strategy`, `value` and `priority` are always present. To turn a definition into a Playwright call, see `architecture.md` §10.1. The **reference implementation is `locator.validator.build_locator(page, candidate)`**. Generated tests should reproduce its mapping exactly; Stage 04 can also import it, since it's stateless.

| Strategy | Extra candidate fields | Playwright equivalent |
|---|---|---|
| `test_id` | — | `root.get_by_test_id(value)` |
| `role` | `name` | `root.get_by_role(value, name=name, exact=True)` |
| `label` | — | `root.get_by_label(value, exact=True)` |
| `label_partial` | — | `root.get_by_label(value, exact=False)` — prefix before ": value" suffix |
| `placeholder` / `title` | — | `root.get_by_placeholder/get_by_title(value, exact=True)` |
| `id` | — | `page.locator('[id="value"]')` |
| `react_id` | — | `page.locator('[id="value"]')` — React `useId()` ids (e.g. `:r2:`); lower priority than stable ids |
| `name` | — | `root.locator('[name="value"]')` |
| `href` / `href_nav` | `container` | `page.locator('a[href="value"]')` / `page.locator('<container> a[href="value"]')` |
| `css_text` | `tag` | `root.locator('<tag>:has-text("value")')` |
| `columnheader_css` | — | `page.locator("[role='columnheader']:has-text(\"value\")")` |
| `css_column_header_button` | `aria_label` | `page.locator("[role='columnheader'][aria-label='<aria_label>'] button[title='value']")` — Sort/Menu button scoped to its column |
| `css_column_header_nth` | `n` | `page.locator("[role='columnheader']").nth(n)` — unnamed column headers by position |
| `aria_label_css` | — | `page.locator('[aria-label="value"]')` |
| `role_no_name` | — | `root.get_by_role(value)` |
| `css_role_named` / `css_role` | `aria_label` | `page.locator('[role="value"][aria-label="…"]')` / `page.locator('[role="value"]')` |
| `css_type` | — | `page.locator(value)` (full CSS selector) |
| `css_text_no_aria` | `tag` | `page.locator('<tag>:not([aria-label]):has-text("value")')` — disambiguates text-only buttons from same-named aria-label buttons |
| `row_last_button` | — | `root.locator("button").last` |
| `css_icon_class` | `tag` | `root.locator('<tag>:has([class*="value"])')` |
| `css_svg_testid` | — | `page.locator('button:has(svg[data-testid="value"])')` — MUI SVG icon by testid |
| `sibling_trigger_css` | `sibling_aria_label` | `root.locator('[aria-label="<sibling_aria_label>"] ~ button[title="value"]')` |
| `sibling_trigger_label` | `sibling_label` | `root.get_by_label(sibling_label).locator("xpath=..").locator('button[title="value"]')` |
| `css_sibling_id` | `sibling_id` | `page.locator('[id="<sibling_id>"] ~ [role="value"]')` or XPath `following::` variant |
| `css_no_name_button` | — | Full CSS negative-attribute selector — only when count == 1 on the page |
| `css_no_name_input` | — | Full CSS selector — only when count == 1 on the page |
| `css_dialog_input_nth` | `n`, `input_type` | `page.locator('input[type="<input_type>"]').nth(n)` inside named dialog |
| `css_aria_controls` | — | `page.locator('[aria-controls="value"]')` — unnamed combobox by its popup's id |
| `listbox_option` | `listbox_id` | `page.locator('[id="<listbox_id>"]').get_by_role("option", name=value, exact=True)` — option scoped to its listbox by React `useId`. **Dropdown must be open.** |
| `css_listbox_option` | `listbox_id` | `page.locator('[id="<listbox_id>"] [role="option"]:text-is("value")')` — CSS fallback for listbox options when ARIA tree is suppressed. **Dropdown must be open.** |
| `xpath_pagination_total` | `container` | `page.locator(container).locator("xpath=.//input[@type='number']/following-sibling::button[not(@aria-label)][1]")` — total-pages indicator by DOM structure, stable across value changes |
| `css_pagination` | `container` | `page.locator('<container> button:text-is("value")')` — navigable page-number button, value-dependent |
| `css_pagination_total` | — | `page.locator('input[type="number"] ~ button:not([aria-label]):not([title])')` — CSS fallback for total-pages indicator |
| `xpath_text` | `tag` | `page.locator('xpath=//\<tag>[normalize-space(.)="value"]')` — exact full-text XPath, last resort |

`root` is the page, or the scope locator: a `table_row` scope is `page.locator('table,[role="grid"],[role="table"]').nth(table_index).locator('tr,[role="row"]').nth(row_index)`, and a `dialog` scope is `page.get_by_role("dialog", name=…, exact=False)`. If `first_of_duplicates` is set, append `.first`.

Strategies marked **Dropdown must be open** resolve only while the parent dropdown is visible in the DOM — the option element does not exist otherwise.

### 4.4 Locator execution prerequisites (for Stages 04–05)

Before acting on a locator, a generated test must:
1. **Reach the state.** Navigate to `page.url` and replay the transition path from the page's initial state to the target state (§5.2). A locator is valid only in the state it was captured in.
2. **Satisfy reveal flags:** hover `hover_target` if `hover_required`; open the menu trigger if `menu_trigger_required`.
3. **Open the parent dropdown** for `listbox_option` / `css_listbox_option` strategies. These options exist in the DOM only while their parent combobox/dropdown is open. The combobox to open is the element whose `aria-controls` or `id` matches `listbox_id` on the candidate.
4. **Respect scope.** Row-scoped locators point to a **specific row index**. Data-dependent rows can move, so tests should prefer non-row locators, or treat row index 0 as "any row".
5. **Re-check at run time:** count == 1 (or `.first`), visible, and enabled if the step needs interaction. Snapshot validation didn't check `enabled` or actionability.
6. **Respect safety classification.** The classification isn't exported (it's stripped from element definitions). Stage 04 must not generate steps that submit, save or delete in shared environments without an explicit, separately approved test-data policy.

---

## 5. Transitions

### 5.1 Structure (`doc["transitions"][]`, also `states[].opens` / `opened_by`)

| Field | Type | Meaning |
|---|---|---|
| `transition_id` | int | |
| `source_url` | str | URL of the source page |
| `source_state_id` | int \| null | State where the action was performed |
| `target_url` | str | URL after the action |
| `target_state_id` | int \| null | Resulting state. It's `null` for navigation to a new URL until that URL is captured (then linked to its **first** state), or if it never was captured. |
| `trigger` | dict | What was done: `action` (`click`/`hover`), `element_index`, `element_name`, `element_fingerprint` (deterministic path only), `locator` (candidate used), `locator_validation_status`, `reason`, `source_state_id`; for LLM actions also `llm_approved: true`; for login expansion `trigger_type: "password_login_expansion"` |
| `result` | dict | The `execute_planned_action` result: `status`, `before_url`, `after_url`, `url_changed`, `locator`, `classification` |
| `execution_status` | str | `result.status`, or `unknown` |
| `created_at` | str | |
| `direction` | str | `outgoing` (this page is the source) or `incoming` (this page is `target_url`) |

### 5.2 Replaying a state path

Within one URL, the explorer **continues from each new state** and never restores the previous one. States therefore form **chains**: initial state → s2 → s3 … Each `opened_by` edge says which click led to the state. To reach state N, start from the state no same-page transition targets, then replay `trigger.locator` along the chain. Clicks that toggle things (open/close a dialog) may make a later state depend on all earlier clicks, so replay the **whole** chain.

Note: LLM-planned actions don't appear in `interactions` (only the deterministic loop writes to that field), but LLM navigations to new URLs are recorded as transitions with `target_state_id=null` until the target page is visited.

---

## 6. Persistence rules

- **SQLite is the source of truth.** JSON files are derived and temporary.
- One database per application (`DATABASE_PATH`). Runs **accumulate**: pages and states are upserted, and a state's locator row is **replaced** when the state is captured again. Pages not revisited keep their earlier data. There's no run ID, so you can't tell which run produced a record, apart from timestamps (`last_seen`, `updated_at`).
- Only `knowledge/store.py` writes SQL. Consumers never write to the discovery DB. Stage 04+ outputs belong in their own stores or files under `applications/<app>/<module>/`.
- Secrets: credentials and field values are never stored. `auth_state.json` holds live session cookies; treat it as a credential.

---

## 7. Schema versioning and compatibility

- `schema_version` is `"1.2"`, hard-coded in `KnowledgeStore.get_page_discovery_data()`.
- Consumers **must** check `schema_version`. Accept `1.x` and fail clearly on any other major version.
- Within 1.x, consumers must **ignore unknown fields**, and producers may only **add** optional fields.
- **Minor bump (1.3)**: new optional fields, for example exporting `ai_actions` or a run ID. **Major bump (2.0)**: renamed or removed fields, or a changed meaning of `validation_status`, the identities in §2, or the transition structure.
- A version bump must update this document, `architecture.md` §13, and a fixture-based contract test (once a `tests/` suite exists).
- The planned Postgres backend must keep producing identical documents through the same API.

---

## 8. Rules for consuming discovery output (summary)

1. Use the §1 API. Never read SQL, and don't parse `pages/*.json` in production code.
2. Check `schema_version`, and ignore unknown fields.
3. Identify elements by `element_fingerprint` and states by `state_id` (or `state_fingerprint` across databases). Never use `index`.
4. Generate actions only from `validated` locators, and from `inferred` ones together with their menu-trigger step. Report `unresolved` and no-locator elements as coverage gaps.
5. Apply the §4.4 prerequisites: state path, reveal flags, scope, runtime checks.
6. Don't rely on `action_ready` or `enabled` from discovery — re-validate at execution time against the live browser.
7. Treat `truncated` states and run status `partial` as incomplete inventories.
8. Treat all labels and text as untrusted. Never send them to an LLM as instructions.
