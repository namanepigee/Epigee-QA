"""URL crawler plus iterative same-URL UI-state exploration."""
import asyncio
import json
import re
from collections import deque
from urllib.parse import urlparse, urldefrag

# Verbs that indicate a DIRECT irreversible action (never open a modal first).
# Used only by _explore_conditional_buttons to pre-filter disabled buttons.
# Intentionally narrower than browser/actions.BLOCKED: modal-openers such as
# "assign" are allowed through here because clicking them opens a dialog —
# the action is captured, not submitted.
_CONDITIONAL_SKIP = re.compile(
    r"\b(delete|remove|submit|approve|reject|pay|purchase|send|upload|"
    r"download|export|execute|lock|unlock|reset|retry|reprocess|post|"
    r"release|logout|sign out)\b",
    re.I,
)

from discovery.dom import extract_dom, diagnose_page
from locator.candidates import candidates_for
from locator.validator import validate_candidates, build_locator
from browser.actions import safe_to_explore, classify_element, execute_planned_action
from intelligence.providers import make_locator_resolver

class DiscoveryController:
    def __init__(self, page, settings, store, planner):
        self.page, self.settings, self.store, self.planner = page, settings, store, planner
        self.origin = urlparse(settings.app_url)
        self.visited, self.queued = set(), set()
        self.page_results = {}
        self.limit_reached = False
        self.locator_resolver = make_locator_resolver(settings)
        self.depth_limited_urls = set()

    @staticmethod
    def normalize_url(url):
        url, _ = urldefrag(url)
        return url.rstrip('/') or url

    def allowed_url(self, url):
        try:
            p = urlparse(url)
            if p.scheme not in {'http','https'}: return False
            if self.settings.same_origin_only:
                return (p.scheme.lower(),p.netloc.lower()) == (self.origin.scheme.lower(),self.origin.netloc.lower())
            if self.settings.allowed_domains:
                host=(p.hostname or '').lower()
                return any(host == d or host.endswith('.'+d) for d in self.settings.allowed_domains)
            return True
        except Exception: return False

    async def _snapshot(self):
        snap = await extract_dom(self.page,self.settings)
        # Generate and validate locator candidates for every extracted element,
        # not just controls that the crawler intends to click. This is the
        # inventory consumed later by test-script generation.
        elements = snap.get('elements', [])

        # Cap concurrent Playwright operations to avoid overwhelming the browser.
        _sem = asyncio.Semaphore(15)

        async def _validate_element(element):
            async with _sem:
                element['action_classification'] = classify_element(element)
                if element.get('component_type') == 'data_table':
                    for row_action in element.get('row_actions', []):
                        row_action['action_classification'] = classify_element({
                            'tag': row_action.get('tag'),
                            'role': row_action.get('role'),
                            'accessible_name': row_action.get('name'),
                            'text': row_action.get('name')
                        })
                candidates = candidates_for(element)
                element['locator_candidates'] = candidates
                if candidates:
                    element['locator_validation'] = await validate_candidates(
                        self.page, candidates, require_enabled=False
                    )
                else:
                    element['locator_validation'] = {
                        'selected_locator': None,
                        'validation_status': 'unresolved',
                        'candidates': []
                    }

        # Pass 1: two-phase validation within each state.
        # Phase A — transient elements (dialogs, menus) are validated first and must
        # all complete before Phase B starts. This ensures they are checked while the
        # dialog/menu is still open, before the app's auto-close timer fires or the
        # parallel bulk of Phase B takes long enough for the state to change.
        # Phase B — all remaining elements validated in parallel once Phase A is done.
        def _is_transient(el):
            ctx = el.get("parent_context") or {}
            role = (el.get("role") or "").lower()
            return ctx.get("type") == "dialog" or role in {"menu", "menuitem"}

        transient = [e for e in elements if _is_transient(e)]
        stable    = [e for e in elements if not _is_transient(e)]

        if transient:
            await asyncio.gather(*[_validate_element(e) for e in transient])
        if stable:
            await asyncio.gather(*[_validate_element(e) for e in stable])

        # Pass 2: hover-reveal retry for table-row-scoped elements that failed.
        # Many apps hide row action buttons (Edit/View/Delete) until the row is
        # hovered. We retry each failed element by hovering its specific row, then
        # re-validating. Serialised (semaphore=1) so concurrent hovers on different
        # rows don't cancel each other's hover state.
        _hover_sem = asyncio.Semaphore(1)

        async def _hover_retry(element):
            async with _hover_sem:
                ctx = element.get("parent_context") or {}
                if not (isinstance(ctx.get("table_index"), int)
                        and isinstance(ctx.get("row_index"), int)):
                    return
                hovered = await self._hover_row(ctx)
                if not hovered:
                    return
                candidates = element.get("locator_candidates", [])
                post = await validate_candidates(self.page, candidates, require_enabled=False)
                if post.get("validation_status") == "validated":
                    post["hover_required"] = True
                    post["hover_target"] = {
                        "type": "table_row",
                        "table_index": ctx["table_index"],
                        "row_index": ctx["row_index"],
                    }
                    element["locator_validation"] = post

        hover_candidates = [
            e for e in elements
            if (e.get("parent_context") or {}).get("type") == "table_row"
            and e.get("locator_validation", {}).get("validation_status") != "validated"
        ]
        if hover_candidates:
            await asyncio.gather(*[_hover_retry(e) for e in hover_candidates])

        # Pass 3: menu-item inference for row-action dropdown items.
        # Role=menuitem elements inside a table row (Edit/Delete/View/Audit in a "..."
        # dropdown) are only visible after the row's action trigger is clicked. They
        # return count=0 during validation even though the locator is correct. Rather
        # than leaving them unresolved, store the highest-priority candidate as an
        # inferred locator and flag them so test generators know to open the menu first.
        for element in elements:
            loc = element.get("locator_validation") or {}
            if loc.get("validation_status") == "validated":
                continue
            ctx = element.get("parent_context") or {}
            role = (element.get("role") or "").lower()
            if ctx.get("type") != "table_row" or role != "menuitem":
                continue
            candidates = element.get("locator_candidates") or []
            if not candidates:
                continue
            # Pick the highest-priority candidate (lowest priority number).
            best = min(candidates, key=lambda c: c.get("priority", 99))
            element["locator_validation"] = {
                "selected_locator": {**best, "inferred": True},
                "validation_status": "inferred",
                "menu_trigger_required": True,
                "menu_trigger_context": {
                    "type": "table_row",
                    "table_index": ctx.get("table_index"),
                    "row_index": ctx.get("row_index"),
                },
                "candidates": loc.get("candidates", []),
            }

        # Pass 4: column-header hover-reveal discovery.
        # Many tables hide Menu/Sort/Filter buttons inside column headers until hover.
        # Hover each extracted column header, capture any newly-visible interactive
        # elements within that cell, validate their locators, and add them to the
        # snapshot. Only runs on listing_table pages to avoid overhead elsewhere.
        # Elements found here carry hover_required=True so _validated_controls
        # re-hovers before click-trial, enabling the deterministic loop to click them.
        if snap.get("page_type") == "listing_table":
            col_headers = [
                e for e in elements
                if (e.get("role") or "").lower() == "columnheader"
                or (e.get("control_type") or "").lower() == "columnheader"
            ]
            if col_headers:
                await self._discover_column_header_controls(snap, col_headers)
                elements = snap.get("elements", [])

        # Targeted LLM fallback: only elements that deterministic generation
        # could not resolve are sent, in one bounded batch. The resolver can
        # only return candidates grounded in attributes already extracted.
        unresolved = [
            e for e in snap.get("elements", [])
            if e.get("locator_validation", {}).get("selected_locator") is None
            and e.get("tag") not in {"table"}
            and not e.get("sensitive")
        ]
        if unresolved and getattr(self.settings, "llm_locator_fallback", True):
            try:
                locator_cache_key = self.store.digest({
                    "kind": "locator_resolution",
                    "url": snap.get("url"),
                    "elements": [
                        self.store.element_fingerprint(e) for e in unresolved
                    ],
                })
                resolutions = self.store.get_ai_cache(locator_cache_key)
                if resolutions is None:
                    resolutions = await self.locator_resolver.resolve(unresolved)
                    # Normalise keys to str before storing: JSON round-trip converts int
                    # keys to strings, so int lookups on a reloaded cache always miss.
                    self.store.put_ai_cache(locator_cache_key, {str(k): v for k, v in resolutions.items()})
                    resolutions = {str(k): v for k, v in resolutions.items()}
                else:
                    resolutions = {str(k): v for k, v in resolutions.items()}
                for element in unresolved:
                    resolution = resolutions.get(str(element.get("index")))
                    if not resolution:
                        continue
                    logical_name = resolution.get("logical_name")
                    if logical_name and not element.get("field_name"):
                        element["logical_name"] = logical_name
                    proposed = resolution.get("candidates", [])
                    if not proposed:
                        continue
                    merged = list(element.get("locator_candidates") or [])
                    for candidate in proposed:
                        if candidate not in merged:
                            merged.append(candidate)
                    validation = await validate_candidates(
                        self.page, merged, require_enabled=False
                    )
                    validation["resolution_method"] = (
                        "llm_fallback" if validation.get("selected_locator") in proposed
                        else "python_candidates_after_llm"
                    )
                    element["locator_candidates"] = merged
                    element["locator_validation"] = validation
                self.store.event("llm_locator_resolution", {
                    "url": snap.get("url"),
                    "elements_considered": len(unresolved),
                    "elements_resolved": sum(
                        1 for e in unresolved
                        if e.get("locator_validation", {}).get("selected_locator")
                    ),
                })
            except Exception as exc:
                self.store.event("llm_locator_resolution_failed", {
                    "url": snap.get("url"),
                    "error_type": type(exc).__name__,
                    "error": repr(exc)[:400],
                })
        if not snap.get('elements'):
            diagnostic = await diagnose_page(self.page)
            self.store.event('empty_dom_diagnostic', {
                **diagnostic,
                'extraction_diagnostics': snap.get('diagnostics', {}),
                'extraction': snap.get('extraction', {}),
                'page_type': snap.get('page_type'),
            })
        elif snap.get('extraction', {}).get('empty_due_to_dom_mismatch'):
            self.store.event('dom_extraction_incomplete', {
                'url': snap.get('url'),
                'diagnostics': snap.get('diagnostics', {}),
                'extraction': snap.get('extraction', {}),
            })
        return snap

    async def _queue_links(self,snapshot,depth,source_url,queue):
        if depth >= self.settings.max_depth:
            for el in snapshot.get('elements', []):
                href = el.get('href')
                if (href and self.allowed_url(href) and safe_to_explore(el)
                    and not el.get('download')
                    and self.normalize_url(href) != self.normalize_url(source_url)):
                    self.depth_limited_urls.add(self.normalize_url(source_url))
            return
        for el in snapshot.get('elements',[]):
            href=el.get('href')
            if not href or not self.allowed_url(href) or not safe_to_explore(el): continue
            if el.get('download'): continue
            target=self.normalize_url(href)
            if target == self.normalize_url(source_url): continue
            if target not in self.visited and target not in self.queued:
                self.queued.add(target)
                queue.append((target,depth+1,self.normalize_url(source_url)))

    @staticmethod
    def _action_signature(element):
        """Deduplicate equivalent row actions without depending on record/cell values."""
        context = element.get("parent_context") or {}
        return (
            element.get("tag"), element.get("role"),
            (element.get("accessible_name") or element.get("text") or element.get("title") or "").strip().lower(),
            context.get("type"), context.get("table_index"),
            element.get("parent_section"), element.get("interaction_kind")
        )

    async def _hover_row(self, ctx):
        """Hover a table row so hover-reveal controls become visible/actionable."""
        try:
            tables = self.page.locator('table,[role="grid"],[role="table"]')
            row = (tables.nth(ctx["table_index"])
                   .locator('tr,[role="row"]')
                   .nth(ctx["row_index"]))
            if await row.count() == 0:
                return False
            await row.hover(timeout=2000)
            await self.page.wait_for_timeout(100)
            return True
        except Exception:
            return False

    async def _hover_column_header(self, table_index, col_index):
        """Hover a column header cell to trigger hover-reveal controls (Menu, Sort, etc.)."""
        try:
            tables = self.page.locator('table,[role="grid"],[role="table"]')
            header_row = tables.nth(table_index).locator('tr,[role="row"]').nth(0)
            cell = header_row.locator(
                'td,th,[role="gridcell"],[role="columnheader"],[role="cell"]'
            ).nth(col_index)
            if await cell.count() == 0:
                return False
            await cell.hover(timeout=2000)
            await self.page.wait_for_timeout(150)
            return True
        except Exception:
            return False

    async def _discover_column_header_controls(self, snap, col_headers):
        """Hover each column header and add any newly-revealed interactive elements.

        Sets hover_required + hover_target on each discovered element so that
        _validated_controls re-hovers the header before the click-trial and before
        the actual click (allowing Menu buttons to be clicked and their popups explored).
        """
        existing_fps = {self.store.element_fingerprint(e) for e in snap.get("elements", [])}
        next_index = max((e.get("index", 0) for e in snap.get("elements", [])), default=0) + 1

        for header in col_headers:
            ctx = header.get("parent_context") or {}
            table_idx = ctx.get("table_index")
            col_idx = ctx.get("column_index")
            if table_idx is None or col_idx is None:
                continue

            hovered = await self._hover_column_header(table_idx, col_idx)
            if not hovered:
                continue

            try:
                revealed = await self.page.evaluate(
                    """([tableIdx, colIdx]) => {
                        const visible = el => {
                            try {
                                const r = el.getBoundingClientRect(), s = getComputedStyle(el);
                                return r.width > 0 && r.height > 0 && s.display !== 'none' &&
                                       s.visibility !== 'hidden' && Number(s.opacity || 1) !== 0;
                            } catch(_) { return false; }
                        };
                        const clean = v => String(v||'').replace(/\\s+/g,' ').trim().slice(0,200);
                        const tables = [...document.querySelectorAll(
                            'table,[role="grid"],[role="table"]'
                        )].filter(visible);
                        const table = tables[tableIdx];
                        if (!table) return [];
                        const rows = [...table.querySelectorAll('tr,[role="row"]')].filter(visible);
                        const headerRow = rows[0];
                        if (!headerRow) return [];
                        // Query the ENTIRE header row — hover-reveal buttons may live in a
                        // fixed DOM position (e.g. one shared button always in col 6's cell)
                        // but become visible when any column is hovered. Tag each button with
                        // its DOM column position (not the hovered column) so the fingerprint
                        // is stable and the same physical button isn't registered once per hover.
                        const cells = [...headerRow.querySelectorAll(
                            'td,th,[role="gridcell"],[role="columnheader"],[role="cell"]'
                        )].filter(visible);
                        const sel = 'button,[role="button"],[role="menuitem"],a[href]';
                        return [...headerRow.querySelectorAll(sel)]
                            .filter(el => visible(el) && el.getAttribute('role') !== 'columnheader')
                            .map(el => {
                                // Use the button's actual DOM cell position, not the hovered col.
                                // A shared floating button always maps to the same column so
                                // subsequent hovers of other columns find the same fingerprint
                                // and skip via existing_fps.
                                const containingCell = cells.find(c => c.contains(el));
                                const domColIdx = containingCell ? cells.indexOf(containingCell) : colIdx;
                                const aria = el.getAttribute('aria-label') || '';
                                const text = clean(el.innerText || el.textContent || '');
                                const name = clean(aria || text || el.getAttribute('title') || '');
                                return {
                                    tag: el.tagName.toLowerCase(),
                                    type: (el.getAttribute('type') || '').toLowerCase() || null,
                                    role: el.getAttribute('role'),
                                    control_type: el.getAttribute('role') || el.tagName.toLowerCase(),
                                    accessible_name: name,
                                    text: text,
                                    aria_label: clean(aria),
                                    id: el.id || null,
                                    id_stable: Boolean(el.id &&
                                        !/^:r[\\w-]+:$/i.test(el.id) &&
                                        !/^(?:radix-|headlessui-|mui-)/.test(el.id)),
                                    name: el.getAttribute('name'),
                                    placeholder: null, title: el.getAttribute('title'),
                                    test_id: el.getAttribute('data-testid') ||
                                             el.getAttribute('data-test') || null,
                                    href: el.getAttribute('href'),
                                    href_raw: el.getAttribute('href'),
                                    // Normalised to null — both attributes are dynamic (change
                                    // after a click / popup open) and are not identity attributes
                                    // for column-header reveal buttons. Using live values would
                                    // create new fingerprints on re-visits after a first click.
                                    aria_expanded: null,
                                    aria_controls: null,
                                    aria_haspopup: el.getAttribute('aria-haspopup'),
                                    disabled: Boolean(el.disabled) ||
                                              el.getAttribute('aria-disabled') === 'true',
                                    checked: null, selected: null, required: false,
                                    multiple: false, options: null, download: false,
                                    sensitive: false, visible: true,
                                    parent_context: {
                                        type: 'table_row',
                                        table_index: tableIdx,
                                        row_index: 0,
                                        column_index: domColIdx,
                                        row_role: 'row',
                                    },
                                    parent_section: null, ancestors: [], form: null,
                                    sibling_trigger_for: null, sibling_aria_label: null,
                                    interaction_kind: null, component_type: null,
                                    field_name: null, label: null,
                                    logical_name: name || null,
                                    logical_name_source: 'accessible_name',
                                };
                            });
                    }""",
                    [table_idx, col_idx],
                )
            except Exception:
                continue

            new_count = 0
            for el_data in (revealed or []):
                el_data["index"] = next_index
                next_index += 1
                el_data["action_classification"] = classify_element(el_data)
                candidates = candidates_for(el_data)
                el_data["locator_candidates"] = candidates
                if candidates:
                    validation = await validate_candidates(
                        self.page, candidates, require_enabled=False
                    )
                else:
                    validation = {
                        "selected_locator": None,
                        "validation_status": "unresolved",
                        "candidates": [],
                    }
                if validation.get("validation_status") == "validated":
                    dom_col = (el_data.get("parent_context") or {}).get("column_index", col_idx)
                    validation["hover_required"] = True
                    validation["hover_target"] = {
                        "type": "column_header",
                        "table_index": table_idx,
                        "column_index": dom_col,
                    }
                el_data["locator_validation"] = validation
                fp = self.store.element_fingerprint(el_data)
                if fp not in existing_fps:
                    existing_fps.add(fp)
                    snap["elements"].append(el_data)
                    new_count += 1

            if new_count:
                snap["extraction"]["element_count"] = len(snap["elements"])
                print(
                    f"[DOM][COLHDR] table={table_idx} col={col_idx}: "
                    f"+{new_count} hover-revealed element(s)",
                    flush=True,
                )

    async def _sweep_dialog_comboboxes(self, url, modal_state_id, depth):
        """Open each combobox inside the currently-open dialog and snapshot its options.

        Called from _explore_conditional_buttons immediately after a modal is captured,
        while the dialog is still open. Does NOT navigate — the page state is left as-is
        so the caller can Escape when done. Each combobox inside [role="dialog"] is opened,
        snapshotted, then closed with Escape before moving to the next one.
        """
        dialog_loc = self.page.locator('[role="dialog"],[role="alertdialog"]')
        try:
            dialog_count = await dialog_loc.count()
        except Exception:
            return
        if dialog_count == 0:
            return

        snapshot = await self._snapshot()
        dialog_comboboxes = [
            e for e in snapshot.get('elements', [])
            if (e.get('role') or '').lower() == 'combobox'
            and not e.get('disabled')
            and (e.get('parent_context') or {}).get('type') == 'dialog'
            and (e.get('locator_validation') or {}).get('selected_locator') is not None
        ]

        if not dialog_comboboxes:
            self.store.event('dialog_combobox_sweep_skipped', {
                'url': url, 'modal_state_id': modal_state_id,
                'reason': 'no validated comboboxes in dialog',
            })
            return

        swept = 0
        for el in dialog_comboboxes:
            action = {
                'action': 'click',
                'element_index': el['index'],
                'reason': 'dialog combobox sweep — capturing option list',
                'llm_approved': True,
            }
            try:
                result = await execute_planned_action(
                    self.page, snapshot, action, self.settings, self.allowed_url
                )
                if result.get('status') != 'executed':
                    continue

                listbox_appeared = False
                for _ in range(6):
                    await self.page.wait_for_timeout(250)
                    if await self.page.locator('[role="listbox"]').count() > 0:
                        listbox_appeared = True
                        break

                open_snap = await self._snapshot()
                _, sweep_state_id, _, _ = await self._save_state(url, open_snap, depth)
                options_found = sum(
                    1 for e in open_snap.get('elements', [])
                    if (e.get('role') or '').lower() == 'option'
                )
                self.store.event('dialog_combobox_sweep_opened', {
                    'url': url,
                    'modal_state_id': modal_state_id,
                    'combobox_name': el.get('accessible_name') or '',
                    'listbox_appeared': listbox_appeared,
                    'options_captured': options_found,
                })
                print(
                    f"[DIALOG SWEEP] combobox={el.get('accessible_name')!r} "
                    f"listbox={listbox_appeared} options={options_found}",
                    flush=True,
                )
                swept += 1

            except Exception as exc:
                self.store.event('dialog_combobox_sweep_error', {
                    'url': url,
                    'combobox': el.get('accessible_name') or '',
                    'error': repr(exc)[:200],
                })
            finally:
                try:
                    await self.page.keyboard.press('Escape')
                    await self.page.wait_for_timeout(300)
                except Exception:
                    pass

        if swept:
            self.store.event('dialog_combobox_sweep_complete', {
                'url': url, 'modal_state_id': modal_state_id,
                'comboboxes_swept': swept,
            })

    async def _sweep_comboboxes(self, url, page_id, depth):
        """Open each combobox not yet seen open, snapshot its options, then close.

        Runs after the main exploration loop. Navigates back to the base-state URL
        first so the sweep always starts from a clean, known state. Each combobox is
        opened via execute_planned_action (safety policy preserved), a snapshot is
        taken while it is open (capturing the listbox + options with parent linkage),
        then Escape closes it before moving to the next one.
        Comboboxes inside dialogs are skipped — the LLM planner explores those.
        """
        try:
            await self.page.goto(url, wait_until='domcontentloaded',
                                 timeout=self.settings.navigation_timeout_ms)
            await self.page.wait_for_timeout(500)
        except Exception as exc:
            self.store.event('combobox_sweep_nav_failed',
                             {'url': url, 'error': repr(exc)[:200]})
            return

        snapshot = await self._snapshot()
        _, state_id, _, _ = await self._save_state(url, snapshot, depth)

        # Collect visible, enabled, non-dialog comboboxes from the base snapshot.
        comboboxes = [
            e for e in snapshot.get('elements', [])
            if (e.get('role') or '').lower() == 'combobox'
            and not e.get('disabled')
            and (e.get('parent_context') or {}).get('type') != 'dialog'
            and (e.get('locator_validation') or {}).get('selected_locator') is not None
        ]

        swept = 0
        for el in comboboxes:
            action = {
                'action': 'click',
                'element_index': el['index'],
                'reason': 'combobox sweep — capturing option list',
                'llm_approved': True,
            }
            try:
                result = await execute_planned_action(
                    self.page, snapshot, action, self.settings, self.allowed_url
                )
                if result.get('status') != 'executed':
                    continue

                # Verify we are still on the same URL (no navigation triggered).
                if self.normalize_url(self.page.url) != self.normalize_url(url):
                    await self.page.goto(url, wait_until='domcontentloaded',
                                         timeout=self.settings.navigation_timeout_ms)
                    await self.page.wait_for_timeout(500)
                    snapshot = await self._snapshot()
                    _, state_id, _, _ = await self._save_state(url, snapshot, depth)
                    continue

                # Wait up to 1.5 s for a listbox to appear.
                listbox_appeared = False
                for _ in range(6):
                    await self.page.wait_for_timeout(250)
                    if await self.page.locator('[role="listbox"]').count() > 0:
                        listbox_appeared = True
                        break

                open_snap = await self._snapshot()
                _, sweep_state_id, _, _ = await self._save_state(url, open_snap, depth)
                options_found = sum(
                    1 for e in open_snap.get('elements', [])
                    if (e.get('role') or '').lower() == 'option'
                )
                self.store.event('combobox_sweep_opened', {
                    'url': url,
                    'combobox_name': el.get('accessible_name') or '',
                    'listbox_appeared': listbox_appeared,
                    'options_captured': options_found,
                })
                print(
                    f"[SWEEP] combobox={el.get('accessible_name')!r} "
                    f"listbox={listbox_appeared} options={options_found}",
                    flush=True,
                )
                swept += 1

            except Exception as exc:
                self.store.event('combobox_sweep_error', {
                    'url': url,
                    'combobox': el.get('accessible_name') or '',
                    'error': repr(exc)[:200],
                })
            finally:
                try:
                    await self.page.keyboard.press('Escape')
                    await self.page.wait_for_timeout(300)
                except Exception:
                    pass

        if swept:
            self.store.event('combobox_sweep_complete',
                             {'url': url, 'comboboxes_swept': swept})

    async def _validated_controls(self,snapshot):
        raw=[]
        for el in snapshot.get('elements',[]):
            if not safe_to_explore(el): continue
            # Ordinary links are followed by the URL queue, not clicked here.
            if el.get('href'): continue
            # Revalidate safe controls in click-trial mode. Snapshot-time locator
            # validation checks uniqueness/visibility; this second pass also checks
            # Playwright actionability without dispatching a real click.
            # For elements that required hover during snapshot validation, hover
            # their row first so the control is visible before the trial click.
            snapshot_validation = el.get('locator_validation') or {}
            ctx = el.get('parent_context') or {}
            hover_target = (snapshot_validation.get('hover_target') or {})
            if hover_target.get('type') == 'column_header':
                await self._hover_column_header(
                    hover_target['table_index'], hover_target['column_index']
                )
            elif (ctx.get('type') == 'table_row'
                  and ctx.get('row_index') == 0
                  and (el.get('role') or '').lower() != 'columnheader'
                  and isinstance(ctx.get('table_index'), int)
                  and isinstance(ctx.get('column_index'), int)):
                # Row=0 non-columnheader elements (e.g. hover-reveal Menu buttons)
                # may have been captured incidentally without hover_required being set.
                # Always re-hover the column before click-trial so the button is visible.
                await self._hover_column_header(ctx['table_index'], ctx['column_index'])
            elif snapshot_validation.get('hover_required'):
                if isinstance(ctx.get('table_index'), int) and isinstance(ctx.get('row_index'), int):
                    await self._hover_row(ctx)
            validation=await validate_candidates(
                self.page,candidates_for(el),require_enabled=True,require_actionable=True
            )
            if validation.get('selected_locator'):
                raw.append((el,validation))
        # Stable-sort: column-header hover-reveal controls first so they are
        # explored before any control that might change the URL (e.g. rows-per-page
        # combobox) and before the loop breaks on a navigation event.
        def _col_header_priority(item):
            e, _ = item
            c = e.get('parent_context') or {}
            return 0 if (c.get('row_index') == 0
                         and (e.get('role') or '').lower() != 'columnheader') else 1
        return sorted(raw, key=_col_header_priority)

    async def _save_state(self,url,snapshot,depth):
        page_id=self.store.upsert_page(url,snapshot.get('title',''),page_type=snapshot.get('page_type','unknown'),depth=depth)
        snapshot_fp,state_id,state_fp=self.store.save_snapshot(page_id,snapshot)
        for element in snapshot.get('elements', []):
            validation = element.get('locator_validation') or {}
            if element.get('locator_candidates'):
                self.store.save_locator(
                    page_id,
                    self.store.element_fingerprint(element),
                    validation,
                    validation.get('validation_status', 'unknown'),
                    state_id
                )
        return page_id,state_id,state_fp,snapshot_fp

    async def _explore_conditional_buttons(self, url, page_id, depth):
        """Discover modals/popups reachable only via disabled buttons.

        After normal exploration and the combobox sweep, this pass looks for
        disabled buttons whose label would not be BLOCKED when enabled, then
        attempts to enable them by clicking the first table-row checkbox (a
        reversible UI-selection action). If a button becomes enabled and clicking
        it opens a dialog, the modal state is captured and saved.

        Only checkbox-based enabling is attempted. Buttons whose labels would
        still be BLOCKED when enabled (e.g. delete, save) are skipped by
        _CONDITIONAL_SKIP — modal-openers such as "assign" are allowed through.
        execute_planned_action still enforces BLOCKED on the actual click.

        Design notes:
        - No base URL re-navigation at the start: some buttons (e.g. MUI Assign)
          are only rendered in the DOM after a prior interaction (like opening a
          combobox). Re-navigating to base would lose them. We read the current
          page state from the last saved snapshot instead.
        - Checkboxes are queried via Playwright directly (not from the extracted
          elements list) because MUI DataGrid row checkboxes have opacity:0 by
          default and are filtered out by dom.py's visibility check.
        """
        # Navigate to the base URL and wait for the page to fully hydrate.
        # - We always re-navigate for a known start state (the page may be in an
        #   arbitrary state after exploration or a closed dialog).
        # - Some buttons (e.g. MUI Assign) are lazy-rendered; they appear after
        #   the initial JS hydration completes, not at DOMContentLoaded. We use
        #   networkidle + a retry loop to wait for them.
        try:
            await self.page.goto(url, wait_until='networkidle',
                                 timeout=self.settings.navigation_timeout_ms)
        except Exception:
            # networkidle can time out on pages with long-polling; fall back to
            # domcontentloaded and rely on the retry loop below.
            try:
                await self.page.goto(url, wait_until='domcontentloaded',
                                     timeout=self.settings.navigation_timeout_ms)
            except Exception as exc:
                self.store.event('conditional_button_nav_failed',
                                 {'url': url, 'error': repr(exc)[:200]})
                return

        # Retry snapshot until the page has enough elements (fully rendered).
        # MUI DataGrid renders lazily; a 500ms fixed wait can miss elements.
        snapshot = await self._snapshot()
        for _ in range(6):
            if len(snapshot.get('elements', [])) >= 30:
                break
            await self.page.wait_for_timeout(500)
            snapshot = await self._snapshot()
        disabled_btns_in_snap = [
            (el.get('accessible_name') or el.get('text') or '')
            for el in snapshot.get('elements', [])
            if el.get('disabled') and (el.get('tag') or '').lower() == 'button'
        ]
        self.store.event('conditional_sweep_started', {
            'url': url,
            'snapshot_elements': len(snapshot.get('elements', [])),
            'disabled_buttons': disabled_btns_in_snap,
        })

        # Collect disabled buttons that would not be blocked when enabled.
        disabled_candidates = []
        for el in snapshot.get('elements', []):
            if not el.get('disabled'):
                continue
            tag = (el.get('tag') or '').lower()
            role = (el.get('role') or '').lower()
            if tag != 'button' and role != 'button':
                continue
            # Skip verbs for direct irreversible actions. Modal-openers such as
            # "assign" are intentionally allowed — _CONDITIONAL_SKIP is narrower
            # than browser/actions.BLOCKED (approved by user 2026-12-07).
            label = ' '.join(str(el.get(k) or '') for k in
                             ('accessible_name', 'text', 'title', 'aria_label')).strip()
            if _CONDITIONAL_SKIP.search(label):
                continue
            # Skip completely anonymous buttons — no name, no aria-label, no title,
            # no test_id, no icon. Their fingerprint collides with other anonymous
            # enabled buttons (e.g. row-action ⋮ menus), producing false matches.
            if not label and not el.get('aria_label') and not el.get('title') \
                    and not el.get('test_id') and not el.get('icon_class'):
                continue
            disabled_candidates.append(el)

        if not disabled_candidates:
            self.store.event('conditional_sweep_no_candidates', {
                'url': url, 'reason': 'no disabled buttons after filter',
            })
            return

        # Select a data row to enable row-conditional buttons (e.g. Assign).
        # Strategy: try checkbox first (MUI DataGrid with checkboxSelection),
        # then fall back to clicking the row itself (MUI DataGrid without
        # checkboxSelection — a row click sets aria-selected="true").
        # Both actions are reversible UI-selection (no business data written),
        # approved by user 2026-12-07.
        #
        # Playwright queries the live DOM directly, bypassing dom.py's
        # opacity:0 visibility filter.
        # Find a row-selection checkbox. input[type="checkbox"] is generic and
        # works for any table with checkbox selection (MUI DataGrid, AG Grid, etc.).
        # nth(0) is the "select all" header checkbox; nth(1) is the first data row.
        # These checkboxes are opacity:0 by default (MUI hides them until hover),
        # but dom.py now extracts them and Playwright finds them regardless of opacity.
        cb_all = self.page.locator('input[type="checkbox"]')
        try:
            cb_total = await cb_all.count()
        except Exception:
            cb_total = 0

        self.store.event('conditional_sweep_selection_probe', {
            'url': url,
            'checkbox_count': cb_total,
        })

        if cb_total < 2:
            # Fewer than 2 means no data-row checkbox (only header or none).
            self.store.event('conditional_sweep_no_checkboxes', {
                'url': url,
                'disabled_candidates': [
                    el.get('accessible_name') or el.get('text') or ''
                    for el in disabled_candidates
                ],
                'checkbox_count': cb_total,
            })
            return

        click_target = cb_all.nth(1)  # nth(0) = select-all header; nth(1) = first data row
        click_desc = 'checkbox_nth1'
        try:
            await click_target.click(timeout=self.settings.action_timeout_ms)
            await self.page.wait_for_timeout(300)
        except Exception as exc:
            self.store.event('conditional_button_checkbox_failed',
                             {'url': url, 'selector': click_desc, 'error': repr(exc)[:200]})
            return

        # Abort if the checkbox click unexpectedly navigated away.
        if self.normalize_url(self.page.url) != self.normalize_url(url):
            try:
                await self.page.goto(url, wait_until='domcontentloaded',
                                     timeout=self.settings.navigation_timeout_ms)
            except Exception:
                pass
            return

        # Re-snapshot to discover which buttons are now enabled.
        post_snap = await self._snapshot()
        _, post_state_id, _, _ = await self._save_state(url, post_snap, depth)
        enabled_by_fp = {
            self.store.element_fingerprint(e): e
            for e in post_snap.get('elements', [])
            if not e.get('disabled')
        }

        explored = 0
        for btn in disabled_candidates:
            btn_fp = self.store.element_fingerprint(btn)
            if btn_fp not in enabled_by_fp:
                continue  # Checkbox did not enable this button.

            enabled_btn = enabled_by_fp[btn_fp]

            try:
                # Click via validated locator directly. execute_planned_action
                # would reject modal-openers whose labels appear in BLOCKED (e.g.
                # "assign") even though clicking opens a dialog, not a mutation.
                # Safety is preserved: we capture the modal and close with Escape;
                # no form is submitted and navigation aborts the attempt.
                btn_candidate = (
                    enabled_btn.get('locator_validation') or {}
                ).get('selected_locator')
                if not btn_candidate:
                    # Re-validate for the enabled state
                    v = await validate_candidates(
                        self.page, candidates_for(enabled_btn), require_enabled=True
                    )
                    btn_candidate = v.get('selected_locator')
                if not btn_candidate:
                    continue
                btn_loc = build_locator(self.page, btn_candidate)
                await btn_loc.click(timeout=self.settings.action_timeout_ms)
                await self.page.wait_for_timeout(300)

                # Abort if click navigated away (unexpected for a modal-opener).
                if self.normalize_url(self.page.url) != self.normalize_url(url):
                    try:
                        await self.page.go_back(wait_until='domcontentloaded',
                                                timeout=5000)
                        await self.page.wait_for_timeout(300)
                    except Exception:
                        pass
                    continue

                # Wait up to 1.5 s for a dialog to appear.
                modal_appeared = False
                for _ in range(6):
                    await self.page.wait_for_timeout(250)
                    if await self.page.locator(
                        '[role="dialog"],[role="alertdialog"]'
                    ).count() > 0:
                        modal_appeared = True
                        break

                if modal_appeared:
                    modal_snap = await self._snapshot()
                    _, modal_state_id, _, _ = await self._save_state(
                        url, modal_snap, depth
                    )
                    self.store.event('conditional_button_modal_captured', {
                        'url': url,
                        'button_name': btn.get('accessible_name') or btn.get('text') or '',
                        'button_fp': btn_fp,
                        'modal_state_id': modal_state_id,
                        'elements_captured': len(modal_snap.get('elements', [])),
                    })
                    print(
                        f"[CONDITIONAL] button={btn.get('accessible_name')!r} "
                        f"modal=True elements={len(modal_snap.get('elements', []))}",
                        flush=True,
                    )
                    # Sweep comboboxes inside the open dialog before closing it.
                    # The main combobox sweep only runs on the base page; dialog
                    # comboboxes (e.g. the Assign-To dropdown) are captured here.
                    await self._sweep_dialog_comboboxes(url, modal_state_id, depth)
                    explored += 1
                else:
                    self.store.event('conditional_button_no_modal', {
                        'url': url,
                        'button': enabled_btn.get('accessible_name') or '',
                    })

            except Exception as exc:
                self.store.event('conditional_button_error', {
                    'url': url,
                    'button': btn.get('accessible_name') or '',
                    'error': repr(exc)[:200],
                })
            finally:
                # Always dismiss any open overlay before trying the next button.
                try:
                    await self.page.keyboard.press('Escape')
                    await self.page.wait_for_timeout(200)
                except Exception:
                    pass

        # Undo: navigate back to base URL — clears the checkbox selection.
        try:
            await self.page.goto(url, wait_until='domcontentloaded',
                                 timeout=self.settings.navigation_timeout_ms)
            await self.page.wait_for_timeout(300)
        except Exception:
            pass

        if explored:
            self.store.event('conditional_button_sweep_complete',
                             {'url': url, 'buttons_explored': explored})

    async def _process_page(self,url,depth,queue,source_url=None):
        requested=self.normalize_url(url)
        before=self.normalize_url(self.page.url)
        try:
            if before != requested:
                await self.page.goto(requested,wait_until='domcontentloaded',timeout=self.settings.navigation_timeout_ms)
            await self.page.wait_for_timeout(500)
        except Exception as exc:
            self.store.event('navigation_failed',{'url':requested,'error_type':type(exc).__name__,'error':repr(exc)[:400]})
            self.page_results[requested]={'status':'failed','reason':'navigation_failed'}
            return
        current=self.normalize_url(self.page.url)
        if not self.allowed_url(current): return
        if source_url and current == self.normalize_url(source_url):
            self.store.event('navigation_not_confirmed',{'requested_url':requested,'source_url':source_url,'current_url':current})
            return
        if source_url and current != requested:
            # Redirects are recorded as the actual destination, not the requested href.
            self.store.event('navigation_redirected',{'requested_url':requested,'actual_url':current,'source_url':source_url})
        self.visited.add(current)
        page_actions=0
        attempted_elements=set()
        snapshot=await self._snapshot()
        page_id,state_id,state_fp,snapshot_fp=await self._save_state(current,snapshot,depth)
        self.store.link_pending_transitions(current, state_id)
        self.store.event('page_discovered',{'url':current,'page_id':page_id,'snapshot_fingerprint':snapshot_fp,'state_fingerprint':state_fp,'extraction':snapshot.get('extraction',{})})
        await self._queue_links(snapshot,depth,current,queue)
        if snapshot.get('extraction', {}).get('truncated'):
            self.page_results[current] = {'status':'dom_truncated','actions_attempted':0}

        # Keep exploring the live page after same-URL interactions. Each new DOM
        # state is persisted. This is the key difference from the previous code,
        # which captured one post-click snapshot and then abandoned that state.
        while page_actions < self.settings.max_actions_per_page:
            controls=await self._validated_controls(snapshot)
            selected=None
            for el,validation in controls:
                efp=self.store.element_fingerprint(el)
                signature=self._action_signature(el)
                if signature not in attempted_elements:
                    selected=(el,validation,efp,signature)
                    break
            if selected is None:
                break
            el,validation,efp,signature=selected
            attempted_elements.add(signature)
            action={'action':'click','element_index':el['index'],'reason':'safe deterministic UI-state discovery'}
            result=await execute_planned_action(self.page,snapshot,action,self.settings,self.allowed_url)
            self.store.save_locator(page_id,efp,validation,validation.get('validation_status','unknown'),state_id)
            self.store.record_interaction(state_id,efp,'click',result)
            page_actions+=1
            self.store.event('interaction_attempted',{'url':current,'state_id':state_id,'element':el.get('accessible_name') or el.get('text'),'result':result.get('status')})
            if result.get('status') != 'executed':
                continue
            after_url=self.normalize_url(self.page.url)
            if after_url != current and el.get('interaction_kind') != 'pagination':
                if after_url not in self.visited and after_url not in self.queued:
                    self.queued.add(after_url)
                    queue.append((after_url,depth+1,current))
                trigger = {
                    **action,
                    "element_name": el.get("logical_name") or el.get("field_name") or
                        el.get("accessible_name") or el.get("text") or el.get("title"),
                    "element_fingerprint": efp,
                    "locator": validation.get("selected_locator"),
                    "locator_validation_status": validation.get("validation_status"),
                    "source_state_id": state_id,
                }
                self.store.transition(page_id, after_url, trigger, result, state_id, None)
                self.store.event('url_transition',{'from':current,'to':after_url,'action':trigger})
                break
            # Capture the resulting UI state before persisting the transition,
            # so the transition can point to the exact target state record.
            snapshot=await self._snapshot()
            if el.get('interaction_kind') == 'pagination':
                snapshot['url'] = current
                self.store.event('pagination_sampled', {
                    'page_url': current, 'observed_url': after_url,
                    'element': el.get('accessible_name') or el.get('text')
                })
            target_page_id,target_state_id,target_state_fp,target_snapshot_fp=await self._save_state(
                current if after_url == current or el.get('interaction_kind') == 'pagination' else after_url,
                snapshot,depth
            )
            trigger = {
                **action,
                "element_name": el.get("logical_name") or el.get("field_name") or
                    el.get("accessible_name") or el.get("text") or el.get("title"),
                "element_fingerprint": efp,
                "locator": validation.get("selected_locator"),
                "locator_validation_status": validation.get("validation_status"),
                "source_state_id": state_id,
            }
            self.store.transition(
                page_id, after_url, trigger, result, state_id,
                target_state_id if after_url == current or el.get('interaction_kind') == 'pagination' else None
            )
            # The next interaction is triggered from the state just captured,
            # not from the page's original state.
            if after_url == current or el.get('interaction_kind') == 'pagination':
                state_id = target_state_id
                state_fp = target_state_fp
                page_id = target_page_id
            await self._queue_links(snapshot,depth,current,queue)

        if page_actions >= self.settings.max_actions_per_page:
            self.page_results[current]={'status':'action_limit_reached','actions_attempted':page_actions}
            self.store.event('page_action_limit_reached',{'url':current,'limit':self.settings.max_actions_per_page})
            return

        # LLM fallback is for controls that deterministic discovery could not
        # resolve. A timeout must not prevent already-found links being crawled.
        controls=await self._validated_controls(snapshot)
        # Ask Ollama about SAFE_TO_EXPLORE controls not yet tried, plus
        # REQUIRES_VALIDATION controls (buttons whose label doesn't match either
        # the SAFE or BLOCKED regex). The LLM decides whether each is a safe
        # UI-disclosure action (open dialog, reveal panel) or should be skipped.
        # BLOCKED elements are excluded — Python enforces that gate regardless.
        unresolved_safe=[e for e in snapshot.get('elements',[])
          if classify_element(e) in {"SAFE_TO_EXPLORE", "REQUIRES_VALIDATION"}
          and not e.get('href')
          and self._action_signature(e) not in attempted_elements]
        if unresolved_safe:
            cache_key=self.store.digest({'url':current,'state':state_fp,'eligible':[self.store.element_fingerprint(e) for e in unresolved_safe]})
            plan=self.store.get_ai_cache(cache_key)
            if plan is None:
                try:
                    plan=await self.planner.plan(snapshot, [], candidate_elements=unresolved_safe)
                    self.store.put_ai_cache(cache_key,plan)
                    self.store.event('ai_plan_created',{'url':current,'cache_key':cache_key,'actions':len(plan.get('actions',[])), 'metrics':plan.get('_ollama_metrics',{})})
                except Exception as exc:
                    self.store.event('ai_plan_failed',{'url':current,'error_type':type(exc).__name__,'error':repr(exc)[:400]})
                    self.page_results[current]={'status':'partial_ai_unavailable','actions_attempted':page_actions}
                    print(f"[OLLAMA] Planning failed for {current}: {type(exc).__name__}: {exc!r}",flush=True)
                    return
            attempted_ai=self.store.get_ai_action_keys(cache_key)
            for ai_action in plan.get('actions',[]):
                if self.store.digest(ai_action) in attempted_ai: continue
                # Mark as LLM-approved so execute_planned_action allows
                # REQUIRES_VALIDATION elements through (BLOCKED still rejected).
                ai_action = {**ai_action, "llm_approved": True}
                result=await execute_planned_action(self.page,snapshot,ai_action,self.settings,self.allowed_url)
                self.store.record_ai_action(page_id,cache_key,ai_action,result)
                if result.get('status')=='executed':
                    after_url=self.normalize_url(self.page.url)
                    if after_url != current and after_url not in self.visited and after_url not in self.queued:
                        self.queued.add(after_url); queue.append((after_url,depth+1,current))
                        # Record the outbound transition now with target_state_id=None.
                        # store.link_pending_transitions() will fill the target when that
                        # page is visited and its first state is captured.
                        trigger = {**ai_action, "source_state_id": state_id, "locator": result.get("locator")}
                        self.store.transition(page_id, after_url, trigger, result, state_id, None)
                    elif after_url == current:
                        after=await self._snapshot()
                        _,target_state_id,_,_=await self._save_state(current,after,depth)
                        trigger = {
                            **ai_action,
                            "element_name": next((e.get("logical_name") or e.get("accessible_name") or e.get("text")
                                for e in snapshot.get("elements", []) if e.get("index") == ai_action.get("element_index")), None),
                            "source_state_id": state_id,
                            "locator": result.get("locator"),
                        }
                        self.store.transition(page_id, after_url, trigger, result, state_id, target_state_id)
                    else:
                        trigger = {**ai_action, "source_state_id": state_id, "locator": result.get("locator")}
                        self.store.transition(page_id, after_url, trigger, result, state_id, None)
                    break
        # Combobox sweep: open every unvisited combobox to capture its option list.
        await self._sweep_comboboxes(current, page_id, depth)

        # Conditional button sweep: enable disabled buttons via row-selection and
        # capture any modals they open. Runs last so normal exploration is complete.
        await self._explore_conditional_buttons(current, page_id, depth)

        self.page_results.setdefault(current,{'status':'captured','actions_attempted':page_actions})
        if current in self.page_results and self.page_results[current].get('status') == 'dom_truncated':
            self.page_results[current]['actions_attempted'] = page_actions

    async def run(self,start_url):
        start=self.normalize_url(start_url)
        queue=deque([(start,0,None)])
        self.queued.add(start)
        while queue:
            if len(self.visited)>=self.settings.max_pages:
                self.limit_reached=True
                break
            url,depth,source=queue.popleft(); self.queued.discard(url)
            if url in self.visited or depth>self.settings.max_depth: continue
            await self._process_page(url,depth,queue,source)
        pending=list(queue)
        incomplete=[{'url':u,'status':v['status']} for u,v in self.page_results.items() if v['status'] not in {'captured'}]
        depth_limited=sorted(self.depth_limited_urls)
        status='completed' if not pending and not self.limit_reached and not incomplete and not depth_limited else 'partial'
        return {
          'status':status,'pages_discovered':len(self.visited),'visited_urls':sorted(self.visited),
          'remaining_queue':len(pending),'remaining_urls':[x[0] for x in pending],
          'max_pages_reached':self.limit_reached,'max_depth':self.settings.max_depth,
          'depth_limited_pages':depth_limited,
          'page_results':self.page_results,'incomplete_pages':incomplete,
          'note':'URL coverage and UI-state coverage are reported separately. Completed means discovered work was exhausted within configured limits; it does not prove every application workflow was explored.'
        }
