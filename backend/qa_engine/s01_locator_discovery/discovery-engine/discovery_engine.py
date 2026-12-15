import json
import re
from pathlib import Path

from config import Settings
from browser.manager import BrowserManager
from authentication.login import attempt_password_login
from discovery.controller import DiscoveryController
from discovery.dom import extract_dom
from knowledge.store import KnowledgeStore
from locator.candidates import candidates_for
from intelligence.providers import make_planner, make_locator_resolver
from locator.validator import validate_candidates
from browser.actions import classify_element


AUTH_SUCCESS_STATUSES = {"completed", "already_authenticated"}


async def _save_snapshot_with_locators(page, snapshot, store, settings, *, page_type=None, depth=0):
    """Persist a page snapshot and generate/validate locators for every element.

    Used for authentication pages as well as ordinary application pages, so
    login controls are represented in the same SQLite element/locator registry.
    Values are never read from form controls by this helper.
    """
    if page_type:
        snapshot["page_type"] = page_type
    for element in snapshot.get("elements", []):
        element["action_classification"] = classify_element(element)
        candidates = candidates_for(element)
        element["locator_candidates"] = candidates
        if candidates:
            element["locator_validation"] = await validate_candidates(
                page, candidates, require_enabled=False
            )
        else:
            element["locator_validation"] = {
                "selected_locator": None,
                "validation_status": "unresolved",
                "candidates": [],
            }

    unresolved = [
        e for e in snapshot.get("elements", [])
        if e.get("locator_validation", {}).get("selected_locator") is None
        and e.get("tag") != "table"
        and not e.get("sensitive")
    ]
    if unresolved and getattr(settings, "llm_locator_fallback", True):
        try:
            resolver = make_locator_resolver(settings)
            resolutions = await resolver.resolve(unresolved)
            for element in unresolved:
                resolution = resolutions.get(element.get("index"))
                if not resolution:
                    continue
                if resolution.get("logical_name"):
                    element["logical_name"] = resolution["logical_name"]
                    element["logical_name_source"] = "llm_contextual"
                merged = list(element.get("locator_candidates") or [])
                merged.extend(c for c in resolution.get("candidates", []) if c not in merged)
                if merged:
                    validation = await validate_candidates(
                        page, merged, require_enabled=False
                    )
                    validation["resolution_method"] = "llm_fallback"
                    element["locator_candidates"] = merged
                    element["locator_validation"] = validation
        except Exception as exc:
            store.event("login_llm_locator_resolution_failed", {
                "url": snapshot.get("url"),
                "error_type": type(exc).__name__,
                "error": repr(exc)[:300],
            })

    page_id = store.upsert_page(
        snapshot.get("url") or page.url,
        snapshot.get("title", ""),
        page_type=snapshot.get("page_type", page_type or "unknown"),
        status="discovered",
        depth=depth,
    )
    snapshot_fp, state_id, state_fp = store.save_snapshot(page_id, snapshot)
    for element in snapshot.get("elements", []):
        candidates = element.get("locator_candidates") or []
        validation = element.get("locator_validation") or {}
        if candidates:
            store.save_locator(
                page_id, store.element_fingerprint(element), validation,
                validation.get("validation_status", "unknown"), state_id
            )
    return page_id, snapshot_fp, state_id, state_fp


async def capture_anonymous_login_page(manager, settings, store):
    """
    Capture the unauthenticated login UI even when the main discovery context
    restores a previously authenticated storage_state.
    This context never receives credentials and is closed after read-only capture.
    """
    if not (settings.use_saved_auth and settings.storage_state.exists()):
        return None

    context = None
    try:
        context = await manager.browser.new_context()
        context.set_default_timeout(settings.action_timeout_ms)
        login_page = await context.new_page()
        await login_page.goto(
            settings.app_url,
            wait_until="domcontentloaded",
            timeout=settings.navigation_timeout_ms,
        )
        snapshot = await extract_dom(login_page, settings)
        is_login = bool(snapshot.get("is_authentication_page")) or snapshot.get("page_type") == "authentication"

        if not is_login:
            store.event("anonymous_login_page_not_detected", {
                "requested_url": settings.app_url,
                "actual_url": login_page.url,
                "diagnostics": snapshot.get("diagnostics", {}),
            })
            return {"captured": False, "reason": "unauthenticated_context_did_not_show_login"}

        login_url = login_page.url
        page_id, snapshot_fp, state_id, state_fp = await _save_snapshot_with_locators(
            login_page, snapshot, store, settings, page_type="authentication", depth=0
        )
        if not snapshot.get("elements"):
            store.event("login_page_snapshot_incomplete", {
                "url": login_url,
                "diagnostics": snapshot.get("diagnostics", {}),
                "extraction": snapshot.get("extraction", {}),
            })
        store.event("login_page_captured", {
            "url": login_url,
            "page_id": page_id,
            "state_id": state_id,
            "state_fingerprint": state_fp,
            "snapshot_fingerprint": snapshot_fp,
            "stage": "anonymous_context_before_authentication",
        })

        # Capture a collapsed password-login form as a second UI state, without
        # submitting credentials or changing application data.
        password_visible = await login_page.locator('input[type="password"]:visible').count() > 0
        if not password_visible:
            choice = login_page.get_by_role(
                "button",
                name=re.compile(r"login with password|log in with password|sign in with password", re.I),
            )
            if await choice.count() == 0:
                choice = login_page.get_by_role(
                    "link",
                    name=re.compile(r"login with password|log in with password|sign in with password", re.I),
                )
            if await choice.count() == 1 and await choice.is_visible() and await choice.is_enabled():
                await choice.click(timeout=settings.action_timeout_ms)
                await login_page.wait_for_function(
                    """() => { const e=document.querySelector('input[type="password"]');
                    if(!e)return false; const r=e.getBoundingClientRect(); return r.width>0&&r.height>0; }""",
                    timeout=12000,
                )
                expanded = await extract_dom(login_page, settings)
                expanded_id, efp, expanded_state_id, expanded_state_fp = await _save_snapshot_with_locators(
                    login_page, expanded, store, settings, page_type="authentication", depth=0
                )
                store.transition(
                    page_id, login_url,
                    {
                        "action": "click",
                        "element_name": "Login with password",
                        "source_state_id": state_id,
                        "trigger_type": "password_login_expansion"
                    },
                    {"status": "executed", "result_type": "authentication_form_expanded"},
                    state_id, expanded_state_id
                )
                store.event("login_page_state_captured", {
                    "url": login_url,
                    "page_id": expanded_id,
                    "state_id": expanded_state_id,
                    "state_fingerprint": expanded_state_fp,
                    "snapshot_fingerprint": efp,
                    "stage": "password_form_expanded",
                })

        print(f"[AUTH] Captured unauthenticated login page: {login_url}", flush=True)
        return {"captured": True, "url": login_url}
    except Exception as exc:
        store.event("anonymous_login_capture_failed", {
            "error_type": type(exc).__name__,
            "error": repr(exc)[:400],
        })
        print(f"[AUTH] Could not capture anonymous login page: {type(exc).__name__}: {exc!r}", flush=True)
        return {"captured": False, "reason": type(exc).__name__}
    finally:
        if context:
            await context.close()



async def run_discovery(
    base_url,
    username=None,
    password=None,
    *,
    settings=None,
    **website_overrides,
):
    """Run the complete discovery workflow and persist its knowledge in SQLite.

    Website-specific inputs are function arguments. Shared limits/model/browser
    settings come from config.py/.env and can be overridden when useful.
    This function deliberately does not export JSON/files; main.py owns exports.
    """
    if not base_url:
        raise ValueError("base_url is required")
    settings = settings or Settings.from_env()
    overrides = dict(website_overrides)
    overrides.update({"app_url": base_url, "username": username, "password": password})
    settings = settings.with_overrides(**overrides)
    if not settings.app_url:
        raise ValueError("A base_url is required")

    manager = BrowserManager(settings)
    store = KnowledgeStore(settings.database_path)

    try:
        page = await manager.start()

        # If a saved authenticated session is restored, separately inspect the
        # unauthenticated application entry in a clean context so the login page
        # is still represented in the page-document output.
        anonymous_login_capture = await capture_anonymous_login_page(
            manager, settings, store
        )
        login_capture_result = anonymous_login_capture

        await page.goto(
            settings.app_url,
            wait_until="domcontentloaded",
            timeout=settings.navigation_timeout_ms,
        )

        print("[MAIN] Waiting for application UI...", flush=True)

        # Wait for the client-rendered app before attempting authentication.
        try:
            await page.wait_for_function(
                """() => {
                    const selectors = [
                        'button', 'a[href]', 'input',
                        '[role="button"]', '[role="link"]'
                    ];
                    return selectors.some(selector =>
                        [...document.querySelectorAll(selector)].some(el => {
                            const r = el.getBoundingClientRect();
                            const s = getComputedStyle(el);
                            return r.width > 0 && r.height > 0 &&
                                   s.display !== 'none' &&
                                   s.visibility !== 'hidden';
                        })
                    );
                }""",
                timeout=15000,
            )
            print("[MAIN] Application UI is ready.", flush=True)
        except Exception:
            print(
                "[MAIN] Timed out waiting for interactive UI; "
                "authentication will inspect the current page.",
                flush=True,
            )

        # Capture the authentication interface BEFORE credentials are entered.
        # If the password form is collapsed behind a "Login with password" option,
        # preserve both the initial choice screen and the expanded password form.
        pre_auth_snapshot = await extract_dom(page, settings)
        login_choice = page.get_by_role(
            "button",
            name=re.compile(r"login with password|log in with password|sign in with password", re.I),
        )
        if await login_choice.count() == 0:
            login_choice = page.get_by_role(
                "link",
                name=re.compile(r"login with password|log in with password|sign in with password", re.I),
            )
        password_visible = await page.locator('input[type="password"]:visible').count() > 0
        looks_like_login = bool(pre_auth_snapshot.get("is_authentication_page")) or pre_auth_snapshot.get("page_type") == "authentication"
        if looks_like_login:
            login_url = page.url
            login_page_id, fp, state_id, state_fp = await _save_snapshot_with_locators(
                page, pre_auth_snapshot, store, settings, page_type="authentication", depth=0
            )
            if not pre_auth_snapshot.get("elements"):
                store.event("login_page_snapshot_incomplete", {
                    "url": login_url,
                    "diagnostics": pre_auth_snapshot.get("diagnostics", {}),
                    "extraction": pre_auth_snapshot.get("extraction", {}),
                })
            store.event("login_page_captured", {
                "url": login_url,
                "page_id": login_page_id,
                "state_id": state_id,
                "state_fingerprint": state_fp,
                "snapshot_fingerprint": fp,
                "stage": "before_authentication",
            })
            login_capture_result = {"captured": True, "url": login_url, "source": "active_context"}
            print(f"[AUTH] Captured login page: {login_url}", flush=True)

            if not password_visible:
                try:
                    if await login_choice.count() == 1 and await login_choice.is_visible() and await login_choice.is_enabled():
                        await login_choice.click(timeout=settings.action_timeout_ms)
                        await page.wait_for_function(
                            """() => { const e=document.querySelector('input[type=\"password\"]');
                            if(!e)return false; const r=e.getBoundingClientRect(); return r.width>0&&r.height>0; }""",
                            timeout=12000,
                        )
                        expanded_snapshot = await extract_dom(page, settings)
                        expanded_page_id, efp, expanded_state_id, expanded_state_fp = await _save_snapshot_with_locators(
                            page, expanded_snapshot, store, settings, page_type="authentication", depth=0
                        )
                        store.transition(
                            login_page_id, login_url,
                            {
                                "action": "click",
                                "element_name": "Login with password",
                                "source_state_id": state_id,
                                "trigger_type": "password_login_expansion"
                            },
                            {"status": "executed", "result_type": "authentication_form_expanded"},
                            state_id, expanded_state_id
                        )
                        if not expanded_snapshot.get("elements"):
                            store.event("login_expanded_snapshot_incomplete", {
                                "url": login_url,
                                "diagnostics": expanded_snapshot.get("diagnostics", {}),
                                "extraction": expanded_snapshot.get("extraction", {}),
                            })
                        store.event("login_page_state_captured", {
                            "url": login_url,
                            "page_id": expanded_page_id,
                            "state_id": expanded_state_id,
                            "state_fingerprint": expanded_state_fp,
                            "snapshot_fingerprint": efp,
                            "stage": "password_form_expanded",
                        })
                        print("[AUTH] Captured expanded password-login state.", flush=True)
                except Exception as exc:
                    store.event("login_form_expansion_not_captured", {
                        "url": login_url,
                        "error_type": type(exc).__name__,
                        "error": repr(exc)[:300],
                    })

        auth = await attempt_password_login(page, settings)
        store.event("authentication", auth)

        report = {
            "status": None,
            "pages_discovered": 0,
            "visited_urls": [],
            "remaining_queue": 0,
            "authentication": auth,
            "login_page_capture": login_capture_result,
            "start_url": settings.app_url,
            "database": str(settings.database_path),
        }
        if auth.get("status") not in AUTH_SUCCESS_STATUSES:
            # Capture the login page for diagnostics, but DO NOT crawl its links.
            # This prevents unauthenticated visits to app routes linked by the
            # logo or other public-page anchors.
            snapshot = await extract_dom(page, settings)
            current_url = page.url
            page_id, snapshot_fingerprint, state_id, state_fingerprint = await _save_snapshot_with_locators(
                page, snapshot, store, settings, page_type="authentication", depth=0
            )
            store.set_page_status(page_id, "authentication_required")
            store.event(
                "authentication_blocked_discovery",
                {
                    "url": current_url,
                    "page_id": page_id,
                    "snapshot_fingerprint": snapshot_fingerprint,
                    "state_id": state_id,
                    "state_fingerprint": state_fingerprint,
                    "authentication_status": auth.get("status"),
                },
            )

            report.update(
                {
                    "status": "authentication_required",
                    "pages_discovered": 1,
                    "visited_urls": [current_url],
                    "reason": (
                        "Authenticated discovery was not started because "
                        "login was not confirmed. Only the login page was captured."
                    ),
                }
            )

            print(json.dumps(report, indent=2, ensure_ascii=False))
            return report

        # Persist browser cookies/local storage only after confirmed login.
        auth_state_data = await manager.get_storage_state()

        planner = make_planner(settings)
        controller = DiscoveryController(
            page, settings, store, planner
        )
        report = await controller.run(page.url)

        report["authentication"] = auth
        report["login_page_capture"] = login_capture_result
        report["start_url"] = settings.app_url
        report["database"] = str(settings.database_path)

        # main.py writes this data to the configured storage-state file.
        report["_auth_state_data"] = auth_state_data
        print(json.dumps({k: v for k, v in report.items() if k != "_auth_state_data"}, indent=2, ensure_ascii=False))
        return report

    finally:
        store.close()
        await manager.close()


def get_page_data(page_url, database_path=None):
    """Return all stored discovery data (states, elements, locators) for one URL."""
    settings = Settings.from_env()
    db_path = Path(database_path) if database_path else settings.database_path
    if not db_path.exists():
        raise FileNotFoundError(f"Discovery database not found: {db_path}")
    store = KnowledgeStore(db_path)
    try:
        return store.get_page_discovery_data(page_url)
    finally:
        store.close()


def get_page_elements(page_url, database_path=None, state_id=None):
    """Return extracted element records for a page, optionally for one UI state."""
    page_data = get_page_data(page_url, database_path)
    if page_data is None:
        return None
    collected = []
    for state in page_data.get("states", []):
        if state_id is not None and state.get("state_id") != state_id:
            continue
        for record in state.get("elements", []):
            collected.append({"state_id": state.get("state_id"), **record})
    return collected


def list_extracted_urls(base_url, database_path=None):
    """Return all discovered URLs for the application origin in SQLite."""
    settings = Settings.from_env()
    db_path = Path(database_path) if database_path else settings.database_path
    if not db_path.exists():
        raise FileNotFoundError(f"Discovery database not found: {db_path}")
    store = KnowledgeStore(db_path)
    try:
        return store.list_page_urls(base_url)
    finally:
        store.close()
