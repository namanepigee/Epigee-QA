"""
Generate the locators of the running application (of ONE FEATURE: each feature has its own URL, login and screens) with the stage-01 discovery engine and store them in the database.
This is the ONLY way locators get into a feature (no upload, no sample).

 - start_discovery(): the Application screen's "Discover" button, in the background; poll get_discovery().
   No screen path -> the whole application from its start page (up to DISCOVERY_MAX_PAGES pages); a path -> that one screen.
 - discover_application(): the same, blocking (the Locator agent of the pipeline).
Every run is a row in discovery_runs. Each discovered page becomes one screen (replacing the screen with the same path);
screens of other pages are kept. The login page is kept too, so generated tests sign in with its real locators.
Afterwards unresolved test steps are re-checked against the new locators (no AI).
"""
from __future__ import annotations

import threading
from typing import Any, Optional
from urllib.parse import urljoin

from django.db import close_old_connections
from django.utils import timezone as djtz

from qa_engine import s01_locator_discovery as stage01
from shared.config import env
from shared.utils.errors import ValidationError
from shared.utils.logger import logger

from .crawl_import import crawl_to_screen_with_stats, normalize_crawl, only_seen_since
from .registry import LocatorRegistry, feature_dir, load_connection, load_login_secret, load_registry, now_iso, save_registry
from .remap import remap_feature
from .url import origin_of

_active: set[str] = set()  # features with a discovery running in THIS process
_lock = threading.Lock()


def _credentials(feature_id: str) -> tuple[str, dict[str, str]]:
    base = origin_of(load_connection(feature_id).get("baseUrl") or "")
    if not base:
        raise ValidationError("No application URL is set for this feature. Add it on the feature setup page first.")
    login = load_login_secret(feature_id)
    if not login:
        raise ValidationError("No test login with a saved password for this feature. Add one on the feature setup page first.")
    return base, login


def _start_url(feature_id: str) -> str:
    """The saved application URL as entered (it may point at a sub-path such as /app/login)."""
    return (load_connection(feature_id).get("baseUrl") or "").strip()


def merge_pages(feature_id: str, pages: dict[str, dict], *, screen_name: Optional[str] = None, base_url: str = "",
                run_id: Optional[str] = None, since: Optional[str] = None, replace: bool = False) -> dict[str, Any]:
    """Every page document becomes a screen (replacing a screen with the same path or name). replace=True: the registry
    holds ONLY these pages (a whole-application run), so screens from older, wider crawls do not linger. Returns counts."""
    current = load_registry(feature_id)
    screens = [] if replace else [s.dump() for s in (current.screens if current else [])]
    added: list[dict[str, Any]] = []
    totals = {"validated": 0, "inferred": 0, "skippedUnresolved": 0}
    named_once = False
    for doc in pages.values():
        screen, stats = crawl_to_screen_with_stats(only_seen_since(normalize_crawl(doc), since))
        for k in totals:
            totals[k] += stats[k]
        s = screen.dump()
        # the name the user typed goes to the screen they asked for, not to the login page captured on the way
        if screen_name and not named_once and s.get("pageType") != "authentication":
            s["name"] = screen_name
            named_once = True
        if not s["elements"]:
            continue
        screens = [x for x in screens if x["path"] != s["path"] and x["name"].lower() != s["name"].lower()]
        screens.append(s)
        added.append({"name": s["name"], "path": s["path"], "elements": len(s["elements"])})
    if not screens:
        raise ValidationError("The discovery found no page with usable elements.")
    registry = LocatorRegistry.model_validate({
        "version": 1, "application": {"name": "", "baseUrl": base_url}, "source": "discovery", "generatedAt": now_iso(), "screens": screens,
    })
    save_registry(feature_id, registry, discovery_run_id=run_id, changed_paths={a["path"] for a in added})
    remapped = remap_feature(feature_id, load_registry(feature_id) or registry)
    return {"screens": added, "elements": sum(a["elements"] for a in added), "stats": totals, "remapped": remapped}


def _run_row(run: Any) -> dict[str, Any]:
    from shared.db.serialize import iso
    status = run.status
    message = run.message
    # a run left "running" by a server that stopped is not running any more
    if status == "running" and run.feature_id not in _active:
        status, message = "error", message or "The server stopped while this discovery was running. Run it again."
    return {"id": run.id, "status": status, "scope": run.scope, "screenName": run.screen_name, "startUrl": run.start_url,
            "engineStatus": run.engine_status, "pages": run.pages, "elements": run.elements, "validated": run.validated,
            "inferred": run.inferred, "skippedUnresolved": run.skipped_unresolved, "notes": list(run.notes or []),
            "message": message, "startedAt": iso(run.started_at), "finishedAt": iso(run.finished_at)}


def _execute(feature_id: str, run_id: str, start_url: str, base: str, login: dict[str, str], max_pages: int, screen_name: Optional[str], replace: bool = False) -> dict[str, Any]:
    from shared.db.models import DiscoveryRun
    run = DiscoveryRun.objects.get(id=run_id)
    since = run.started_at.isoformat()
    try:
        result = stage01.discover(feature_dir(feature_id), start_url=start_url, username=login["username"], password=login["password"],
                                  max_pages=max_pages)
        merged = merge_pages(feature_id, result.pages, screen_name=screen_name, base_url=base, run_id=run_id, since=since, replace=replace)
        run.status, run.engine_status = "done", result.status
        run.pages, run.elements = len(merged["screens"]), merged["elements"]
        run.validated, run.inferred, run.skipped_unresolved = merged["stats"]["validated"], merged["stats"]["inferred"], merged["stats"]["skippedUnresolved"]
        run.notes = list(result.notes)
        return {**merged, "status": result.status, "notes": result.notes, "runId": run_id}
    except Exception as e:  # noqa: BLE001 - the message is shown to the user
        logger.warn("Discovery failed", {"featureId": feature_id, "error": str(e)[:300]})
        run.status, run.message = "error", (str(e) or "The discovery did not finish.")[:1000]
        raise
    finally:
        run.finished_at = djtz.now()
        run.save()


def _begin(feature_id: str, scope: str, start_url: str, screen_name: Optional[str]) -> str:
    from shared.db.models import DiscoveryRun
    with _lock:
        if feature_id in _active:
            raise ValidationError("A discovery is already running for this feature.")
        _active.add(feature_id)
    try:
        return DiscoveryRun.objects.create(feature_id=feature_id, scope=scope, start_url=start_url, screen_name=screen_name).id
    except Exception:
        _active.discard(feature_id)
        raise


def discover_application(feature_id: str, *, max_pages: Optional[int] = None) -> dict[str, Any]:
    """Crawl the whole application from its start page (blocking). Used by the Locator agent."""
    base, login = _credentials(feature_id)
    start = _start_url(feature_id) or base
    run_id = _begin(feature_id, "application", start, None)
    try:
        return _execute(feature_id, run_id, start, base, login, max_pages or env.DISCOVERY_MAX_PAGES, None, replace=True)
    finally:
        _active.discard(feature_id)


def start_discovery(feature_id: str, data: dict[str, Any]) -> dict[str, Any]:
    """In the background. data: {} for the whole application, or {screenPath, screenName} for one screen. Poll get_discovery()."""
    from shared.db.models import DiscoveryRun
    base, login = _credentials(feature_id)
    path = (data.get("screenPath") or "").strip()
    name = (data.get("screenName") or "").strip() or None
    if path:
        url = path if path.lower().startswith(("http://", "https://")) else urljoin(base + "/", path.lstrip("/"))
        scope, max_pages = "screen", 1
    else:
        url, scope, max_pages = _start_url(feature_id) or base, "application", env.DISCOVERY_MAX_PAGES
    run_id = _begin(feature_id, scope, url, name)

    def work() -> None:
        try:
            _execute(feature_id, run_id, url, base, login, max_pages, name, replace=(scope == "application"))
        except Exception:  # noqa: BLE001 - recorded on the run row
            pass
        finally:
            _active.discard(feature_id)
            close_old_connections()

    threading.Thread(target=work, name=f"discovery-{feature_id}", daemon=True).start()
    return _run_row(DiscoveryRun.objects.get(id=run_id))


def get_discovery(feature_id: str) -> Optional[dict[str, Any]]:
    """The latest discovery run of the feature (or None)."""
    from shared.db.models import DiscoveryRun
    run = DiscoveryRun.objects.filter(feature_id=feature_id).order_by("-started_at").first()
    return _run_row(run) if run else None


def list_discoveries(feature_id: str, limit: int = 20) -> list[dict[str, Any]]:
    from shared.db.models import DiscoveryRun
    return [_run_row(r) for r in DiscoveryRun.objects.filter(feature_id=feature_id).order_by("-started_at")[:limit]]
