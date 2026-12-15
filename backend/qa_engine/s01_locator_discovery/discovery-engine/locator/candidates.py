"""Generate DOM-derived locator candidates, including row-scoped action locators."""
import re as _re

def candidates_for(element):
    out = []

    def add(strategy, value, priority, **extra):
        if value is not None and str(value).strip():
            out.append({"strategy": strategy, "value": str(value), "priority": priority, **extra})

    scope = None
    ctx = element.get("parent_context") or {}
    if ctx.get("type") == "table_row" and isinstance(ctx.get("table_index"), int) and isinstance(ctx.get("row_index"), int):
        scope = {"type": "table_row", "table_index": ctx["table_index"], "row_index": ctx["row_index"]}
    elif ctx.get("type") == "dialog" and ctx.get("name"):
        scope = {"type": "dialog", "name": str(ctx["name"])}

    add("test_id", element.get("test_id"), 1, scope=scope) if scope else add("test_id", element.get("test_id"), 1)
    role = element.get("role")
    tag = (element.get("tag") or "").lower()

    if not role:
        role = {"button": "button", "a": "link", "textarea": "textbox", "select": "combobox"}.get(tag)
        if tag == "input":
            role = {"checkbox": "checkbox", "radio": "radio", "search": "searchbox",
                    "number": "spinbutton", "submit": "button", "button": "button"}.get(
                        element.get("type"), "textbox")
    name = element.get("accessible_name") or element.get("text")
    aria_label = element.get("aria_label")
    # Purely numeric names (e.g. pagination page-number buttons "1", "51", "799") are
    # volatile — the number changes with data. Suppress all text/name-based candidates
    # for them so we never produce a locator that breaks when the data changes.
    # Such elements remain unresolved until a positional strategy is added.
    _name_is_numeric = bool(name and _re.match(r'^\d+$', str(name).strip()))
    if role and name and not _name_is_numeric:
        add("role", role, 2, name=name, **({"scope": scope} if scope else {}))

    # Pagination page-number buttons: numeric name inside a pagination container.
    # Standard text candidates are suppressed (name is numeric, would break when data changes).
    # `pagination_container` and `pagination_role` are set by dom.py and are not part of
    # the element fingerprint.
    if _name_is_numeric and element.get("interaction_kind") == "pagination_number":
        container = element.get("pagination_container") or ""
        if container:
            if element.get("pagination_role") == "total":
                # Total-pages indicator (layout: [input:number] "of" [THIS BUTTON]).
                # Located structurally — independent of the button's current numeric value
                # so the locator survives row-count changes.
                # Priority 5: XPath following-sibling — most specific (first button with
                # no aria-label that follows input[type=number] in the pagination area).
                add("xpath_pagination_total", "total", 5, container=container)
                # Priority 6: CSS general-sibling — wider fallback when XPath fails
                # (e.g. different DOM nesting where XPath sibling axis doesn't reach).
                add("css_pagination_total", "total", 6, container=container)
            else:
                # Navigable page button (e.g. "2", "3"): value IS the target — intentionally
                # data-dependent. Uses :text-is() (exact) not :has-text() (substring) so
                # "1" does not match "10", "11", etc.
                add("css_pagination", name, 5, container=container)

    # Listbox options (e.g. "Rows per page" dropdown items): numeric names suppress all
    # text-based strategies above, but options inside a known listbox can be located by
    # scoping to that listbox's id (stable React useId) and matching by role+name or
    # CSS :text-is(). parent_listbox_id is set by dom.py from the option's ul[role=listbox]
    # ancestor. Generated even for numeric names — the listbox id provides the uniqueness.
    if (element.get("role") or "").lower() == "option" and element.get("parent_listbox_id") and name:
        lb_id = element["parent_listbox_id"]
        add("listbox_option", name, 3, listbox_id=lb_id)
        add("css_listbox_option", name, 4, listbox_id=lb_id)

    # For column headers, a CSS has-text selector is more stable than a row-index-scoped
    # role locator, which goes stale whenever the table re-renders.
    if (element.get("role") or "").lower() == "columnheader" and name:
        add("columnheader_css", name, 2)

    if element.get("label"):
        add("label", element["label"], 3, **({"scope": scope} if scope else {}))
        # Partial-label fallback: when the label ends with ": <value>" (e.g. "Rows per page: 25")
        # the value part is dynamic and will change. Strip it and try an exact=False match so
        # the locator survives value changes (e.g. switching to 10 rows per page).
        _lp = _re.match(r'^(.+):\s+\S+$', element["label"])
        if _lp:
            add("label_partial", _lp.group(1), 4, **({"scope": scope} if scope else {}))
    # Framework-generated IDs are useful for diagnostics but poor persistent
    # selectors. Only promote IDs explicitly classified as stable by extraction.
    if element.get("id") and element.get("id_stable", True):
        add("id", element["id"], 4)
    # React useId() IDs (e.g. ":r2:", ":r7:") are deterministic — same component
    # tree position always produces the same ID — but can change if the component
    # structure is reorganised. Promoted at lower priority than a stable id so they
    # are only tried when no better strategy resolves first.
    elif element.get("id") and _re.match(r'^:r[\w-]+:$', element["id"]):
        add("react_id", element["id"], 5)
    element_name = element.get("name")
    if element_name and not str(element_name).strip().isdigit():
        add("name", element_name, 5, **({"scope": scope} if scope else {}))
    if element.get("placeholder"):
        add("placeholder", element["placeholder"], 6, **({"scope": scope} if scope else {}))
    if element.get("title"):
        add("title", element["title"], 7, **({"scope": scope} if scope else {}))

    href_for_selector = element.get("href_raw") or element.get("href")
    if href_for_selector:
        # Scoped nav candidates resolve duplicated links (top-nav + sidebar pattern).
        # Tried in order: aside, header, nav — first returning count=1 wins.
        for container in ("aside", "header", "nav"):
            add("href_nav", href_for_selector, 7, container=container)
        add("href", href_for_selector, 8)

    # CSS :has-text() fallback for buttons and links. This bypasses aria-modal traps:
    # when a dialog is open, get_by_role returns count=0 for elements outside the modal,
    # but CSS selectors operate on the raw DOM and are unaffected.
    if name and not _name_is_numeric and (tag in {"button", "a"} or role in {"button", "link"}):
        add("css_text", name, 9, tag=tag or "button", **({"scope": scope} if scope else {}))
        # Disambiguation variant: when the element has no aria-label of its own (name from
        # text content), a sibling element may carry aria-label=same-text (e.g. the combobox
        # "Clear ×" button has aria-label="Clear" while the toolbar "Clear" button has only
        # text). :not([aria-label]) narrows to count=1 in that case.
        if not aria_label:
            add("css_text_no_aria", name, 10, tag=tag or "button",
                **({"scope": scope} if scope else {}))
    # When accessible_name was derived from imgAlt+text concatenation (or any ARIA
    # source not in innerText), has-text() on the full name fails because it only
    # matches innerText. Add a second css_text candidate using the raw text field
    # so the innerText alone is also tried as a fallback.
    raw_text = element.get("text") or ""
    if raw_text and name and raw_text != name and not _name_is_numeric and (tag in {"button", "a"} or role in {"button", "link"}):
        add("css_text", raw_text, 9, tag=tag or "button", **({"scope": scope} if scope else {}))

    # aria-label CSS fallback for elements whose aria-label was not promoted to
    # accessible_name (e.g., icon buttons where the accessible tree is suppressed).
    if aria_label and not name:
        add("aria_label_css", aria_label, 9)

    # CSS fallback for input[type=checkbox]: MUI DataGrid hides row-selection checkboxes
    # with aria-hidden="true", so get_by_role("checkbox") returns count=0 for them.
    # DOM attribute CSS selectors bypass the accessibility tree and find them directly.
    # - Named checkbox (unique label): input[type=checkbox][aria-label="X"] → count=1
    # - Row-scoped (multiple "Select row"): css_type scoped to the table_row → count=1
    if tag == "input" and (element.get("type") or "") == "checkbox":
        cb_aria = aria_label or name or ""
        if cb_aria:
            add("css_type", f"input[type='checkbox'][aria-label='{cb_aria}']", 3,
                **({"scope": scope} if scope else {}))
        if scope and scope.get("type") == "table_row":
            add("css_type", "input[type='checkbox']", 4, scope=scope)

    # Role-without-name fallback for ARIA container elements (grid, table, listbox,
    # combobox) whose extracted label came from a visual <label> element rather than
    # aria-label/aria-labelledby. Playwright's get_by_role(name=...) uses the ARIA
    # computed name algorithm and returns count=0 when only a visual label exists.
    # Always added as a priority-9 fallback — if the named role strategy (priority 2)
    # succeeds, role_no_name is never reached. If name= fails (heuristic label),
    # role_no_name succeeds when exactly one element of that role exists.
    container_roles = {"grid", "table", "listbox", "combobox", "tree", "treegrid"}
    el_role = (element.get("role") or "").lower()
    if el_role in container_roles:
        add("role_no_name", el_role, 9)

    # CSS attribute fallback for container and popup roles whose ARIA accessibility
    # tree representation is suppressed by the framework (MUI DataGrid wraps the grid
    # in aria-hidden ancestors; Popper-based menus render outside the ARIA modal scope).
    # page.locator('[role="X"]') queries the raw DOM attribute and is unaffected by
    # aria-hidden, so it finds elements that get_by_role() misses.
    # css_role_named: scopes by aria-label as well — tried first when available.
    # css_role: role attribute only — valid when exactly one such element is in the DOM.
    _css_role_fallback = container_roles | {"menu", "menubar"}
    if el_role in _css_role_fallback:
        aria_label_val = element.get("aria_label") or ""
        if aria_label_val:
            add("css_role_named", el_role, 9, aria_label=aria_label_val)
        add("css_role", el_role, 10)

    # aria-controls CSS fallback for unnamed container elements (combobox, listbox, etc.)
    # whose accessible name is empty or non-informative. Each element's aria-controls
    # value points to its own unique popup/listbox, so [aria-controls="X"] is a 1:1
    # relationship and count==1 is guaranteed when the element is present.
    # Lower priority than css_role so a single-instance role match wins first.
    # Strip zero-width / invisible characters before the "no name" check — a name of
    # U+200B (zero-width space) is truthy in Python but conveys no identity to Playwright.
    _visible_name = (name or "").strip("​‌‍﻿­ ")
    aria_controls_val = element.get("aria_controls") or ""
    if aria_controls_val and el_role in _css_role_fallback and not _visible_name:
        add("css_aria_controls", aria_controls_val, 11)

    # Unnamed row-action trigger button (the ⋮ / "..." button that opens the
    # Edit/Delete/View/Audit dropdown). It is always the last button in the row cell —
    # a consistent pattern in MUI, AG Grid, and similar table frameworks.
    if tag == "button" and not name and not aria_label and ctx.get("type") == "table_row":
        add("row_last_button", "button", 10, scope=scope)

    # Unnamed spinbuttons (type=number) have no accessible name. Use the type selector
    # as a last resort — only valid when count=1 (single numeric input on the page).
    if tag == "input" and (element.get("type") or "").lower() == "number" and not name:
        add("css_type", "input[type='number']", 10, **({"scope": scope} if scope else {}))
        # Sibling-scoped fallback: when a named sibling precedes this input in the DOM,
        # a CSS general-sibling combinator gives count=1 even when multiple inputs of the
        # same type exist (e.g. a "Go to page" number input after the "Rows per page"
        # combobox in a pagination bar). Only generated when not already in a table/dialog
        # scope, since those already provide sufficient scoping.
        prec_id = element.get("preceding_sibling_id")
        prec_level = element.get("preceding_sibling_level") or 0
        if prec_id and not scope:
            # level=0:  direct DOM sibling  → CSS ~ combinator
            # level=1-2: cousin             → CSS :has() scope
            # level=10: role-based anchor   → CSS :has() scope + :not([id]) to exclude id'd siblings
            css_target = "input[type='number']:not([id])" if prec_level == 10 else "input[type='number']"
            add("css_sibling_id", css_target, 10,
                sibling_id=prec_id, sibling_level=prec_level)

    # Named button (e.g. "Open") inside a dialog with multiple identically-named buttons
    # (e.g. several MUI DatePicker open-buttons in an edit form). When preceding_sibling_id
    # is set, scope within the dialog using :has() to reach the specific button adjacent to
    # a known input — count=1 even when 7 "Open" buttons exist in the same dialog.
    btn_prec_id = element.get("preceding_sibling_id")
    btn_prec_level = element.get("preceding_sibling_level") or 0
    btn_title = element.get("title") or ""
    if (btn_prec_id and btn_title and tag == "button" and scope
            and scope.get("type") == "dialog"):
        add("css_sibling_id", f"button[title='{btn_title}']", 8,
            sibling_id=btn_prec_id, sibling_level=btn_prec_level, scope=scope)

    # Sibling trigger: "Open"/"Clear"/"Close" button that belongs to a specific form control.
    # MUI/Ant Design render these as siblings inside a shared wrapper div. Without scoping,
    # multiple "Open" buttons on one page are indistinguishable by name alone.
    sibling_trigger_for = element.get("sibling_trigger_for")
    sibling_aria_label = element.get("sibling_aria_label")
    if sibling_trigger_for:
        trigger_title = element.get("title") or element.get("accessible_name") or ""
        if trigger_title:
            if sibling_aria_label:
                # CSS general-sibling combinator: input[aria-label=X] ~ button[title=Y]
                add("sibling_trigger_css", trigger_title, 7, sibling_aria_label=sibling_aria_label)
            # get_by_label parent traversal: works even when aria-label is on a wrapper
            add("sibling_trigger_label", trigger_title, 8, sibling_label=sibling_trigger_for)

    # Unnamed column header cell: when the element IS a columnheader with no accessible name
    # but has a known column_index from parent_context, locate it by position within the
    # scoped header row. row_index=0 is the header row in MUI DataGrid / standard tables.
    # Only valid when count=1 (the standard rule), so it is safe even though positional.
    if (el_role == "columnheader" and not name and scope
            and isinstance(ctx.get("column_index"), int)):
        add("css_column_header_nth", str(ctx["column_index"]), 10, scope=scope)

    # Column-header-scoped button: when an element is inside a [role="columnheader"] / th cell
    # (dom.py sets column_header_name from the cell's aria-label), scope by both the column
    # header identity and the button's title so it is unique even when identically-named
    # buttons appear in every column header (e.g. "Menu" / "Sort" in MUI DataGrid).
    # column_header_name is a top-level element field (not inside parent_context) so that
    # element_fingerprint() stays stable across states where the name is or isn't captured.
    column_header_name = element.get("column_header_name")
    if column_header_name and element.get("title"):
        add("css_column_header_button", element["title"], 8, column_header=column_header_name)

    # Icon class fallback: FontAwesome/Bootstrap/Material icon class on a child element.
    # Only generated when the button has no accessible name — this is a last resort since
    # class names can change with library upgrades, but they're more stable than position.
    icon_class = element.get("icon_class")
    if icon_class and not name and not aria_label:
        add("css_icon_class", icon_class, 10, tag=tag or "button", **({"scope": scope} if scope else {}))

    # SVG data-testid fallback: MUI stamps data-testid on SVG icons (e.g. "FilterListIcon").
    # More stable than CSS class names; only used when no accessible name is available.
    svg_test_id = element.get("svg_test_id")
    if svg_test_id and not name and not aria_label:
        add("css_svg_testid", svg_test_id, 10, tag=tag or "button", **({"scope": scope} if scope else {}))

    # Anonymous button adjacent to a named href sibling (level=20 set by dom.py when a
    # preceding <a href="..."> link is the only available anchor). The CSS ~ combinator
    # scopes the selector to buttons that are DOM siblings of that specific link, giving
    # count=1 when exactly one anonymous button follows it in the same parent.
    if (tag == "button" and not name and not aria_label and not element.get("title")
            and btn_prec_id and btn_prec_level == 20):
        add("css_sibling_id",
            "button:not([aria-label]):not([title]):not([aria-labelledby])", 10,
            sibling_id=btn_prec_id, sibling_level=20)

    # Last-resort for buttons with zero identifying attributes: generate a negative-attribute
    # selector that matches only buttons with none of the standard identity attributes.
    # Validated only when count == 1 (the standard rule), so it's safe — it just means
    # "the only completely anonymous button on this page".
    if (tag in ("button", "a") and not name and not aria_label and not element.get("title")
            and not element.get("test_id") and not element.get("id_stable")
            and not icon_class and not svg_test_id and not element.get("href")):
        add("css_no_name_button", f"{tag or 'button'}:not([aria-label]):not([title]):not([aria-labelledby]):not([data-testid])", 11)

    # Last-resort for text inputs with zero identifying attributes on the page (not in a dialog).
    # Only generated when no placeholder, label, aria-label, role, test_id, or field_name exists.
    # Validated only when count == 1.
    el_type = element.get("type") or ""
    # Note: role is INFERRED as "textbox" for input[type=text] earlier in this function,
    # so checking `not role` would never fire for text inputs. Check the DOM role instead.
    dom_role = element.get("role") or ""
    if (tag == "input" and el_type == "text" and not name and not aria_label
            and not element.get("placeholder") and not element.get("label")
            and not element.get("field_name") and not element.get("test_id")
            and not dom_role and not ctx.get("type")):
        add("css_no_name_input",
            "input[type='text']:not([role]):not([aria-label]):not([placeholder]):not([data-testid])", 11)

    # XPath exact-text last resort for buttons and links.
    # Generated when visible text exists and no higher-priority strategy has resolved the
    # element. xpath=//tag[normalize-space(.)='text'] is an exact full-text match —
    # more precise than css :has-text() (substring) and stable against attribute changes.
    # The validator's count==1 rule ensures it is only accepted when unique on the page.
    # XPath full-text last-resort for label-text-only elements (e.g. "Save", "Add Transaction").
    # Numeric names are excluded: page-number buttons like "51" are volatile and must not
    # be located by their current number.
    _xpath_text = (element.get("text") or "").strip()
    _xpath_tag = tag if tag in ("button", "a") else ("button" if role == "button" else ("a" if role == "link" else None))
    if _xpath_text and _xpath_tag and not element.get("test_id") and not _re.match(r'^\d+$', _xpath_text):
        add("xpath_text", f"xpath=//{_xpath_tag}[normalize-space(.)='{_xpath_text}']", 99,
            **({"scope": scope} if scope else {}))

    # Positional fallback for inputs inside a named dialog with no identifying attributes.
    # Uses :nth-of-type scoped to the dialog's aria-label so position is stable within
    # that specific dialog. Only generated when parent_context.type == "dialog" and the
    # input has no accessible name, placeholder, label, or test_id.
    dialog_name = ctx.get("name") if ctx.get("type") == "dialog" else None
    if (tag == "input" and dialog_name and not name and not aria_label
            and not element.get("placeholder") and not element.get("label")
            and not element.get("field_name") and not element.get("test_id")):
        # Generate one candidate per position (1 and 2) scoped by input type.
        # The validator tries count==1; only the correct nth will match uniquely.
        for nth in (1, 2, 3):
            add("css_dialog_input_nth", f"{el_type or 'text'}:{nth}", 11,
                dialog=dialog_name)

    return out
