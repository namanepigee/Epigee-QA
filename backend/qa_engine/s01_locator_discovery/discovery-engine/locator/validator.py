import json

def _scope_locator(page, scope):
    if not scope:
        return page
    if scope.get("type") == "table_row":
        tables = page.locator('table,[role="grid"],[role="table"]')
        table = tables.nth(scope["table_index"])
        rows = table.locator('tr,[role="row"]')
        return rows.nth(scope["row_index"])
    if scope.get("type") == "dialog":
        # Use exact=False to tolerate minor accessible-name variations (whitespace,
        # aria-labelledby indirection vs innerText) that cause silent count=0 failures.
        return page.get_by_role("dialog", name=scope.get("name"), exact=False)
    return page

def build_locator(page, candidate):
    s, v = candidate["strategy"], candidate["value"]
    root = _scope_locator(page, candidate.get("scope"))
    loc = None
    if s == "test_id":
        loc = root.get_by_test_id(v)
    elif s == "role":
        loc = root.get_by_role(v, name=candidate.get("name"), exact=True)
    elif s == "label":
        loc = root.get_by_label(v, exact=True)
    elif s == "label_partial":
        # Prefix of a dynamic label (e.g. "Rows per page" for "Rows per page: 25").
        # exact=False matches any label that contains the prefix.
        loc = root.get_by_label(v, exact=False)
    elif s == "id":
        loc = page.locator(f"[id={json.dumps(v)}]")
    elif s == "react_id":
        # React useId() deterministic ID — scoped to page (IDs are unique by spec).
        loc = page.locator(f"[id={json.dumps(v)}]")
    elif s == "css_aria_controls":
        # aria-controls value uniquely identifies the controlling element (each combobox
        # controls its own listbox). Used as a last-resort for unnamed container elements
        # (e.g. a combobox whose accessible name is a zero-width space).
        loc = page.locator(f"[aria-controls={json.dumps(v)}]")
    elif s == "name":
        loc = root.locator(f"[name={json.dumps(v)}]")
    elif s == "placeholder":
        loc = root.get_by_placeholder(v, exact=True)
    elif s == "title":
        loc = root.get_by_title(v, exact=True)
    elif s == "href":
        loc = page.locator(f"a[href={json.dumps(v)}]")
    elif s == "href_nav":
        # Scope to a specific nav container to resolve apps that duplicate links
        # across top-nav and sidebar. container is one of: aside, header, nav.
        container = candidate.get("container", "nav")
        loc = page.locator(f"{container} a[href={json.dumps(v)}]")
    elif s == "css_text":
        # CSS :has-text() bypasses aria-modal traps that block get_by_role.
        el_tag = candidate.get("tag", "button")
        loc = root.locator(f"{el_tag}:has-text({json.dumps(v)})")
    elif s == "css_text_no_aria":
        # Like css_text but excludes elements that carry an aria-label attribute.
        # Disambiguates text-only buttons (name from innerText) from same-named
        # aria-label buttons (e.g. combobox "Clear ×" vs toolbar "Clear").
        el_tag = candidate.get("tag", "button")
        loc = root.locator(f"{el_tag}:not([aria-label]):has-text({json.dumps(v)})")
    elif s == "css_pagination":
        # Pagination page-number button scoped to its pagination container.
        # `container` is a CSS selector for the nearest pagination ancestor
        # (e.g. `nav` or `:has([aria-label="Go to previous page"])`) set by dom.py.
        # Uses :text-is() (exact full-text match) rather than :has-text() (substring)
        # because numeric page labels like "1" are substrings of "10", "11", etc.
        container = candidate.get("container", "nav")
        loc = page.locator(f"{container} button:text-is({json.dumps(v)})")
    elif s == "xpath_pagination_total":
        # Total-pages indicator button located by structure, not value.
        # Finds the first button with no aria-label that follows input[type=number]
        # as a DOM sibling — layout: [<<] [<] [input:number] "of" [THIS BUTTON] [>] [>>]
        # Uses locator chaining: page.locator(container) scopes the root, then XPath
        # navigates from input[type=number] to its first no-aria-label following sibling.
        # Actionability check is handled by require_enabled=False at the call site;
        # the button is intentionally disabled when current page == total pages.
        container = candidate.get("container", "nav")
        loc = page.locator(container).locator(
            "xpath=.//input[@type='number']"
            "/following-sibling::button[not(@aria-label)][1]"
        )
    elif s == "css_pagination_total":
        # Structural fallback: CSS general-sibling combinator from the page-number input
        # to the total-pages button. Scoped to the full page (no container) because
        # :has() containers can be broad and return count>1; input[type='number'] in a
        # pagination bar is typically unique on the page. button:not([aria-label]):not([title])
        # excludes the arrow buttons which carry either aria-label or title attributes.
        loc = page.locator(
            "input[type='number'] ~ button:not([aria-label]):not([title])"
        )
    elif s == "listbox_option":
        # get_by_role scoped to the listbox by its id — stable React useId ties the
        # option to its specific listbox even when multiple listboxes exist on the page.
        lb_id = candidate.get("listbox_id", "")
        loc = page.locator(f"[id={json.dumps(lb_id)}]").get_by_role("option", name=v, exact=True)
    elif s == "css_listbox_option":
        # CSS :text-is() fallback — avoids ARIA tree restrictions that can suppress
        # get_by_role() inside aria-hidden ancestors or Popper-rendered portals.
        lb_id = candidate.get("listbox_id", "")
        loc = page.locator(f"[id={json.dumps(lb_id)}] [role='option']:text-is({json.dumps(v)})")
    elif s == "columnheader_css":
        loc = page.locator(f"[role='columnheader']:has-text({json.dumps(v)})")
    elif s == "aria_label_css":
        loc = page.locator(f"[aria-label={json.dumps(v)}]")
    elif s == "css_type":
        # Use root (row/dialog scope when present) so a type-selector inside a scoped
        # row gives count=1 instead of matching all instances on the page.
        loc = root.locator(v)
    elif s == "css_sibling_id":
        sid = json.dumps(candidate["sibling_id"])
        level = candidate.get("sibling_level", 0)
        # root is page when unscoped, or the dialog/row locator when parent_context is set.
        # Using root here means dialog-scoped css_sibling_id stays inside the dialog.
        if level == 0:
            # Direct DOM siblings: CSS general-sibling combinator gives count=1 when only
            # one matching element follows the anchor within the same parent.
            loc = root.locator(f"[id={sid}] ~ {v}")
        elif level == 10:
            # Role-based anchor (e.g. [role="grid"]): sibling_id is already a full CSS
            # attribute selector, not an id value — use as-is in the :has() scope.
            loc = root.locator(f":has({candidate['sibling_id']}) {v}")
        elif level == 20:
            # Href-based anchor: sibling_id is a CSS selector for a breadcrumb link.
            # The button and the link are NOT direct CSS siblings (they're in separate
            # nested containers), so CSS ~ combinator gives count=0. Use XPath
            # following:: axis to find the first anonymous button after the link in
            # document order, regardless of DOM nesting.
            xp = (
                "xpath=following::button"
                "[(not(@aria-label) or @aria-label='')]"
                "[(not(@title) or @title='')]"
                "[not(@aria-labelledby)][1]"
            )
            loc = page.locator(candidate['sibling_id']).first.locator(xp)
        else:
            # Cousins: anchor is a direct preceding sibling of the button's parent (level=1)
            # or the button's grandparent's preceding sibling (level=2).
            # [id=X] ~ * {v} finds the target inside a sibling that follows the anchor
            # within the same parent — uniquely scoped since IDs are unique by spec.
            loc = root.locator(f"[id={sid}] ~ * {v}")
    elif s == "role_no_name":
        # get_by_role without a name filter — used when the element's extracted label
        # came from a visual <label> rather than aria-label/aria-labelledby, so
        # Playwright's ARIA name algorithm returns a different (or empty) name.
        loc = root.get_by_role(v)
    elif s == "row_last_button":
        # Last button in the row — locates the ⋮/actions trigger that has no label.
        loc = root.locator("button").last
    elif s == "css_icon_class":
        # Icon identified by CSS class on a child SVG/icon element (FontAwesome, Bootstrap, etc.)
        el_tag = candidate.get("tag", "button")
        loc = root.locator(f"{el_tag}:has([class*={json.dumps(v)}])")
    elif s == "css_column_header_nth":
        # Unnamed column header cell located by its column_index within the scoped header row.
        # root is the header row (table_row scope, row_index=0); v is the 0-based column index.
        loc = root.locator('[role="columnheader"]').nth(int(v))
    elif s == "css_column_header_button":
        # Scopes a button inside a column header to that specific column, using the
        # column's aria-label (set by MUI DataGrid and standard tables on [role="columnheader"]).
        ch = candidate.get("column_header", "")
        loc = page.locator(
            f'[role="columnheader"][aria-label={json.dumps(ch)}] button[title={json.dumps(v)}],'
            f'th[aria-label={json.dumps(ch)}] button[title={json.dumps(v)}]'
        )
    elif s == "css_svg_testid":
        # MUI SVG icon identified by its data-testid attribute (e.g. "FilterListIcon").
        el_tag = candidate.get("tag", "button")
        loc = root.locator(f"{el_tag}:has(svg[data-testid={json.dumps(v)}])")
    elif s == "css_no_name_button":
        # Last-resort: the value IS the full CSS selector. Valid only when count == 1.
        loc = page.locator(v)
    elif s == "css_no_name_input":
        # Last-resort for unlabelled text inputs: value IS the full CSS selector.
        loc = page.locator(v)
    elif s == "css_dialog_input_nth":
        # Positional: input inside a named dialog, scoped by aria-label + nth-of-type.
        # value is "type:nth" e.g. "text:1" or "number:2"; dialog name in candidate["dialog"].
        dl = candidate.get("dialog", "")
        parts = v.split(":", 1)
        itype, nth_str = parts[0], parts[1] if len(parts) > 1 else "1"
        # Use Playwright's get_by_role name-matching so both aria-label and aria-labelledby
        # dialogs are found, then chain to the nth input of the given type.
        # nth is 1-based in the candidate value; Playwright .nth() is 0-based.
        loc = (page.get_by_role("dialog", name=dl, exact=False)
               .locator(f"input[type={json.dumps(itype)}]")
               .nth(int(nth_str) - 1))
    elif s == "sibling_trigger_css":
        # CSS general-sibling: input[aria-label=X] ~ button[title=Y]
        # Scopes an "Open"/"Clear" trigger to the specific form control it belongs to.
        sal = candidate.get("sibling_aria_label", "")
        loc = root.locator(f"[aria-label={json.dumps(sal)}] ~ button[title={json.dumps(v)}]")
    elif s == "sibling_trigger_label":
        # get_by_label(X) → parent wrapper → button[title=Y]
        # Works when the control is labeled via <label for="id"> or aria-labelledby,
        # not just aria-label attribute — broader than the CSS sibling approach.
        sibling_label = candidate.get("sibling_label", "")
        loc = root.get_by_label(sibling_label).locator("xpath=..").locator(
            f"button[title={json.dumps(v)}]"
        )
    elif s == "css_role_named":
        # CSS [role][aria-label] selector — bypasses ARIA tree visibility restrictions.
        # Used when get_by_role() returns count=0 due to aria-hidden ancestors or
        # Popper/portal rendering that moves the element outside the accessible scope.
        al = candidate.get("aria_label", "")
        loc = page.locator(f'[role={json.dumps(v)}][aria-label={json.dumps(al)}]')
    elif s == "css_role":
        # Raw role attribute selector — last resort when the named variant also fails.
        # Valid only when exactly one element of this role exists in the DOM (count=1).
        loc = page.locator(f'[role={json.dumps(v)}]')
    elif s == "xpath_text":
        # XPath exact full-text match — absolute last resort. Value is the full
        # xpath= expression (e.g. xpath=//button[normalize-space(.)='Save']).
        # More precise than css :has-text() (substring); validated only when count==1.
        loc = root.locator(v)
    else:
        raise ValueError(f"Unsupported locator strategy: {s}")
    # first_of_duplicates is set by the secondary validation pass for elements
    # that intentionally appear multiple times (e.g., top-nav + sidebar links).
    if candidate.get("first_of_duplicates"):
        return loc.first
    return loc

async def validate_candidates(page, candidates, require_enabled=False, require_actionable=False):
    """Validate uniqueness/visibility/enabled state and optionally Playwright actionability.

    Actionability uses click(trial=True), which runs Playwright's actionability
    checks without dispatching a real click or changing the application state.
    """
    results = []
    for c in sorted(candidates, key=lambda x: x.get("priority", 99)):
        try:
            loc = build_locator(page, c)
            count = await loc.count()
            visible = count == 1 and await loc.is_visible()
            enabled = count == 1 and await loc.is_enabled()
            actionable = None
            if require_actionable and count == 1 and visible and enabled:
                try:
                    await loc.click(trial=True, timeout=1500)
                    actionable = True
                except Exception:
                    actionable = False
            valid = (count == 1 and visible and (enabled or not require_enabled)
                     and (actionable is True or not require_actionable))
            results.append({"candidate": c, "count": count, "unique": count == 1,
                            "visible": visible, "enabled": enabled, "actionable": actionable,
                            "valid": valid})
            if valid:
                break  # highest-priority valid candidate found; skip lower-priority ones
        except Exception as e:
            results.append({"candidate": c, "valid": False, "error": str(e)[:300]})

    selected_result = next((x for x in results if x.get("valid")), None)
    selected = selected_result.get("candidate") if selected_result else None

    # Secondary pass: elements that appear more than once with identical attributes.
    # For nav links (href/href_nav) all instances go to the same URL, so .first is correct.
    # For named interactive elements (role/title/css_text) with count=2, .first locates
    # the first occurrence — recorded as first_of_duplicates so test generation knows.
    # Restricted to count==2: three or more identical elements are too ambiguous to guess.
    # NOTE: 'visible' in results is always False when count>1 (set as `count==1 and
    # is_visible()`), so we cannot use that field here — we check .first directly.
    _dup_strategies = {"href", "href_nav", "role", "title", "css_text"}
    if not selected:
        for r in results:
            c = r.get("candidate", {})
            count = r.get("count", 0)
            strategy = c.get("strategy", "")
            # href/href_nav: any count > 1 (sidebar + top-nav pattern can be 2+)
            # role/title/css_text: only exactly count=2 to avoid ambiguous multi-matches
            eligible = (strategy in {"href", "href_nav"} and count > 1) or \
                       (strategy in {"role", "title", "css_text"} and count == 2)
            if eligible:
                try:
                    visible = await build_locator(page, c).first.is_visible()
                    if visible:
                        dup_candidate = {**c, "first_of_duplicates": True}
                        selected_result = {**r, "valid": True, "first_of_duplicates": True,
                                           "candidate": dup_candidate}
                        selected = dup_candidate
                except Exception:
                    pass
                if selected:
                    break

    return {
        "selected_locator": selected,
        "validation_status": "validated" if selected else "unresolved",
        "identification_status": "unique_visible" if selected else "unresolved",
        "action_ready": bool(selected_result and selected_result.get("enabled")
                             and selected_result.get("actionable") is True),
        "actionability_status": (
            "passed" if selected_result and selected_result.get("actionable") is True
            else "failed" if selected_result and selected_result.get("actionable") is False
            else "not_checked"
        ),
        "selected_candidate_validation": selected_result,
        "candidates": results
    }

async def validate_one(page, candidate, require_enabled=True):
    result = await validate_candidates(page, [candidate], require_enabled=require_enabled)
    return result["validation_status"] == "validated"
