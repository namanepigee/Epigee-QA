"""
Stage 05: run the feature's Playwright (pytest) project and keep the results.
The view validates the HTTP request; everything about starting, finding and reporting a run lives here.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

from qa_engine.s02_locator_registry import get_connection, load_login_secret, load_registry, origin_of
from qa_engine.s03_test_generation import build_step4_package
from qa_engine.s04_script_generation import bundle_dir_for, feature_name_of
from shared.utils.errors import NotFoundError, ValidationError

from .runner import cancel_run, get_run, is_running, list_runs, render_report_html, run_dir, start_run

RUN_ID = re.compile(r"^[A-Za-z0-9_-]+$")
START_ERRORS = re.compile(r"already in progress|No Playwright project|not installed")


def _require_run(project_id: str, run_id: str) -> dict[str, Any]:
    if not RUN_ID.match(run_id or ""):
        raise NotFoundError("Run")
    run = get_run(project_id, run_id)
    if not run:
        raise NotFoundError(f"Run '{run_id}'")
    return run


def start_test_run(project: dict[str, str], feature_id: Optional[str] = None) -> dict[str, Any]:
    if not feature_id:
        raise ValidationError("Choose a feature: each feature has its own application URL and login.")
    feature_name = feature_name_of(project["name"], feature_id)
    connection = get_connection(feature_id)
    registry = load_registry(feature_id)
    base_url = origin_of(connection.get("baseUrl") or (registry.application.baseUrl if registry else "") or "")
    if not base_url:
        raise ValidationError("No application URL is set for this feature. Add it on the feature setup page.")
    login = load_login_secret(feature_id)
    if not login:
        raise ValidationError("No test login with a saved password for this feature. Add one on the feature setup page.")
    # requirement -> cases, saved with the run so the report stays consistent
    try:
        pkg = build_step4_package(project["id"], feature_id)
        requirements = [{"requirementCode": r["requirementCode"], "summary": r["summary"], "priority": r["priority"],
                         "cases": [c["stableCode"] for c in r["cases"]]} for r in pkg["requirements"]]
    except Exception:  # noqa: BLE001
        requirements = []
    try:
        return start_run(project_id=project["id"], feature_id=feature_id, feature_name=feature_name,
                         bundle_dir=bundle_dir_for(project["id"], feature_name), base_url=base_url, login=login, requirements=requirements)
    except RuntimeError as e:
        # "already running", "no project built yet", "not installed" are user-fixable, not server errors
        if START_ERRORS.search(str(e)):
            raise ValidationError(str(e)) from None
        raise


def list_project_runs(project_id: str, feature_id: Optional[str] = None) -> dict[str, Any]:
    return {"running": is_running(project_id), "runs": list_runs(project_id, feature_id)}


def get_project_run(project_id: str, run_id: str) -> dict[str, Any]:
    return _require_run(project_id, run_id)


def cancel_project_run(project_id: str, run_id: str) -> dict[str, bool]:
    run = _require_run(project_id, run_id)
    return {"cancelled": run.get("status") == "running" and cancel_run(project_id)}


def render_project_run_report(project: dict[str, str], run_id: str) -> tuple[str, str]:
    """(file name, HTML) of one self-contained report."""
    run = _require_run(project["id"], run_id)
    return f"test-report-{run['id']}.html", render_report_html(run, project["name"])


def resolve_run_artifact(project_id: str, run_id: str, file: str) -> Path:
    """A screenshot, trace or log of one run. The path is checked to stay inside that run's folder."""
    if not RUN_ID.match(run_id or ""):
        raise NotFoundError("Run")
    base = run_dir(project_id, run_id).resolve()
    target = (base / file).resolve()
    if not str(target).startswith(str(base) + "/") or not re.search(r"\.(png|jpe?g|zip|log|json)$", str(target), re.I) or not target.exists():
        raise NotFoundError("File")
    return target
