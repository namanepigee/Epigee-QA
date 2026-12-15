"""
Runs the pytest-playwright project built by stage 04 and keeps the result of every run.

 - pytest runs as a child process. The saved test login is passed through its environment only; it is never written
   to a file, to the run record or to the log.
 - Each run lives in storage/projects/<projectId>/runs/<runId>/ (run.json, results.json, run.log, artifacts/).
 - No AI is used here.
"""
from __future__ import annotations

import base64
import html
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from qa_engine.s02_locator_registry import project_dir
from qa_engine.s04_script_generation import test_files_dir
from shared.utils.logger import logger

ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _ms_between(a: str, b: str) -> int:
    pa = datetime.fromisoformat(a.replace("Z", "+00:00"))
    pb = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return int((pb - pa).total_seconds() * 1000)


# ---------------------------------------------------------------- storage

def runs_dir(project_id: str) -> Path:
    return project_dir(project_id) / "runs"


def run_dir(project_id: str, run_id: str) -> Path:
    if not ID_RE.match(run_id or ""):
        raise ValueError("Invalid run id")
    return runs_dir(project_id) / run_id


def _read_run(project_id: str, run_id: str) -> Optional[dict[str, Any]]:
    try:
        return json.loads((run_dir(project_id, run_id) / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


_write_lock = threading.Lock()


def _write_run(r: dict[str, Any]) -> None:
    d = run_dir(r["projectId"], r["id"])
    d.mkdir(parents=True, exist_ok=True)
    with _write_lock:
        tmp = d / "run.json.tmp"
        tmp.write_text(json.dumps({k: v for k, v in r.items() if v is not None}, indent=2), encoding="utf-8")
        tmp.replace(d / "run.json")


_active: dict[str, dict[str, Any]] = {}


def _settle_stale(r: dict[str, Any]) -> dict[str, Any]:
    """A run saved as "running" that no live process owns (the server restarted) is closed as an error."""
    if r.get("status") != "running" or (_active.get(r["projectId"]) or {}).get("runId") == r["id"]:
        return r
    fixed = {**r, "status": "error", "finishedAt": r.get("finishedAt") or _now(), "message": "The server restarted while this run was in progress."}
    _write_run(fixed)
    return fixed


def get_run(project_id: str, run_id: str) -> Optional[dict[str, Any]]:
    r = _read_run(project_id, run_id)
    return _settle_stale(r) if r else None


def list_runs(project_id: str, feature_id: Optional[str] = None) -> list[dict[str, Any]]:
    """Newest first; the cases list is left out (use get_run for the detail)."""
    d = runs_dir(project_id)
    if not d.exists():
        return []
    out = []
    for child in d.iterdir():
        if not ID_RE.match(child.name):
            continue
        r = get_run(project_id, child.name)
        if r and (not feature_id or r.get("featureId") == feature_id):
            out.append(r)
    out.sort(key=lambda r: r.get("startedAt", ""), reverse=True)
    return [{k: v for k, v in r.items() if k not in ("cases", "requirements")} for r in out]


def is_running(project_id: str) -> bool:
    return project_id in _active


# ---------------------------------------------------------------- reading the results

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _first_lines(s: str, n: int = 6, max_len: int = 700) -> str:
    return "\n".join(ANSI.sub("", s).replace("\r", "").strip().split("\n")[:n])[:max_len]


def _slugify(text: str) -> str:
    """pytest-playwright's artifact folder name for a test (python-slugify of the node id)."""
    try:
        from slugify import slugify

        return slugify(text)
    except ImportError:
        return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _artifacts_for(nodeid: str, artifacts: Path) -> tuple[Optional[Path], Optional[Path]]:
    folder = artifacts / _slugify(nodeid)
    if not folder.exists():
        return None, None
    shots = sorted(folder.glob("*.png"))
    traces = sorted(folder.glob("*.zip"))
    return (shots[-1] if shots else None), (traces[-1] if traces else None)


# ---------------------------------------------------------------- who is at fault: the label of a result
# A result is "failed" ONLY when the test ran, found the element it checks exactly once, and the application's value
# differed from the expected one. Everything the pipeline could not do is "blocked" (shown as "Not executed") with a category:
#   cause "application"  the application showed something other than expected  (status failed)
#   cause "test"         the test case, its data, its script or its locator is at fault
#   cause "environment"  sign-in, missing test file, server
CATEGORY_LABEL = {
    "app_mismatch": "Application differs from the expected result",
    "missing_element": "Element not known to the locator registry",
    "locator_not_found": "Element not found on the screen",
    "ambiguous_locator": "Locator matches more than one element",
    "check_unreliable": "Check read the wrong part of the page",
    "invalid_test_data": "Test data not on the screen",
    "element_disabled": "Control stayed disabled",
    "script_error": "Script error",
    "unsupported_check": "Check not supported yet",
    "environment": "Environment",
    "unknown": "Could not run",
}
_BLOCK_PATTERNS = [
    (re.compile(r"Sign-in failed|sign-in", re.I), "environment"),
    (re.compile(r"was not provided|Files for upload tests", re.I), "environment"),
    (re.compile(r"No test data for|the dropdown does not offer", re.I), "invalid_test_data"),
    (re.compile(r"No element in the registry|No screen in the registry|No element or grid in the registry|has no locator yet", re.I), "missing_element"),
    (re.compile(r"needs a rule for|not supported", re.I), "unsupported_check"),
    (re.compile(r"on the screen but disabled", re.I), "element_disabled"),
    (re.compile(r"could not find .* on the screen", re.I), "locator_not_found"),
]
_EXPLAIN = {
    "app_mismatch": "The test ran and the application showed something different from the expected result. Check whether the application or the test case is right.",
    "missing_element": "Discovery has not recorded this control, so the script cannot find it. Nothing was checked in the application. Run discovery again or add the control.",
    "locator_not_found": "The script could not find this element on the screen. Nothing was verified in the application.",
    "ambiguous_locator": "The locator matches more than one element, so the script cannot tell which one to use. This is a locator problem, not an application problem.",
    "check_unreliable": "The check compared text against a large part of the page, not the specific control. The script, not the application, is probably wrong. Nothing was reliably verified.",
    "invalid_test_data": "The test case uses a value the screen does not offer. This is a test case problem, not an application problem.",
    "element_disabled": "A control needed by the test stayed disabled because an earlier step did not do what the test assumed. Nothing was verified in the application.",
    "script_error": "The generated script has an error. This is a pipeline problem, not an application problem.",
    "unsupported_check": "The pipeline cannot verify this kind of check yet. Nothing was verified in the application.",
    "environment": "The environment stopped the test (sign-in, missing test file or server). Nothing was verified in the application.",
    "unknown": "The test could not run. Nothing was verified in the application.",
}


def classify_result(status: str, message: str, reason: Optional[str]) -> tuple[str, Optional[str], Optional[str]]:
    """(status, category, cause) for one case. `status` is what the script reported (passed / failed / blocked)."""
    if status == "passed":
        return "passed", None, None
    plain = ANSI.sub("", message or "")
    text = f"{reason or ''} {plain}"
    if status == "blocked":
        for rx, cat in _BLOCK_PATTERNS:
            if rx.search(text):
                return "blocked", cat, "environment" if cat == "environment" else "test"
        return "blocked", "unknown", "test"
    # a failure: genuine only when an assertion compared a value on an element that was found exactly once
    if re.search(r"strict mode violation", plain):
        return "blocked", "ambiguous_locator", "test"
    if re.search(r"NameError|AttributeError|TypeError|SyntaxError|ImportError|ModuleNotFoundError|UnboundLocalError", plain):
        return "blocked", "script_error", "test"
    if "AssertionError" in plain or re.search(r"expect\(locator\)", plain):
        if re.search(r"element\(s\) not found|Actual value:\s*None|waiting for .* to be visible", plain):
            return "blocked", "locator_not_found", "test"
        m = re.search(r"Actual value:\s*([^\n]+)", plain)
        if m and len(m.group(1).strip()) > 400:
            return "blocked", "check_unreliable", "test"
        return "failed", "app_mismatch", "application"
    if re.search(r"Timeout|Test timeout", plain):
        return "blocked", "locator_not_found", "test"
    return "blocked", "script_error", "test"


def parse_results(report: dict[str, Any], run_folder: Path) -> dict[str, Any]:
    """Turns the bundle's results.json into the run's small shape. Paths are made relative to the run folder."""
    setup = report.get("setup") or {"status": "not-run"}
    artifacts = run_folder / "artifacts"

    def rel(p: Optional[Path]) -> Optional[str]:
        if p is None:
            return None
        try:
            return p.resolve().relative_to(run_folder.resolve()).as_posix()
        except ValueError:
            return None

    cases = []
    for c in report.get("cases") or []:
        outcome = c.get("outcome")
        message = c.get("message") or ""
        status = "passed" if outcome == "passed" else "blocked" if outcome == "skipped" else "failed"
        reason = message if status == "blocked" else None
        # the script could not find (or pick) an element to act on: the locator needs fixing; the app is not shown to be wrong
        if status == "failed":
            plain = ANSI.sub("", message)
            if re.search(r"Locator\.\w+: (Timeout|Test timeout)", plain) or re.search(r"Locator\.\w+: Error: strict mode violation", plain):
                what_m = re.search(r"waiting for (get_by_\w+\((?:[^()]|\([^()]*\))*\)|locator\((?:[^()]|\([^()]*\))*\))", plain) \
                    or re.search(r"strict mode violation: (get_by_\w+\((?:[^()]|\([^()]*\))*\)|locator\((?:[^()]|\([^()]*\))*\))", plain)
                what = what_m.group(1) if what_m else None
                step = c.get("failedStep")
                short = (what[:67] + "..." if len(what) > 70 else what) if what else "an element"
                prefix = ("Step " + re.sub(r"^(\d+)\..*", r"\1", step) + ": ") if step else ""
                if "element is not enabled" in plain:
                    reason = f"{prefix}{short} is on the screen but disabled. An earlier step (a selection or entry) did not enable it."
                elif what and (om := re.search(r"get_by_role\(['\"]option['\"],\s*name=['\"]([^'\"]+)['\"]", what)):
                    # the dropdown opened but does not offer this value: the test case named a value the screen does not have
                    reason = (f"{prefix}the dropdown does not offer \"{om.group(1)}\". The test case names a value that is not on the screen "
                              "(test data), so this is not a locator problem.")
                else:
                    reason = f"{prefix}could not find {short} on the screen. The locator needs updating."
                status = "blocked"
        shot, trace = _artifacts_for(c.get("nodeid", ""), artifacts)
        was_failed = status == "failed"
        status, category, cause = classify_result(status, message, reason)
        if was_failed and status == "blocked" and not reason:
            reason = _first_lines(message, 2, 300).split("\n")[0] if message else "The test could not run."
        entry: dict[str, Any] = {"stableCode": c.get("stableCode", ""), "title": c.get("title", ""), "status": status,
                                 "durationMs": int(c.get("durationMs") or 0)}
        if category:
            entry["category"] = category
            entry["cause"] = cause
            entry["categoryLabel"] = CATEGORY_LABEL[category]
            entry["explain"] = _EXPLAIN[category]
        if status == "failed":
            entry["error"] = _first_lines(message) if message else "The test failed."
            if c.get("failedStep"):
                entry["failedStep"] = c["failedStep"]
            if rel(trace):
                entry["trace"] = rel(trace)
        if status == "blocked":
            entry["reason"] = (reason or "Could not run").replace("Skipped: ", "")
        # a screenshot of the final screen is kept for every case that opened the app
        if rel(shot):
            entry["screenshot"] = rel(shot)
        cases.append(entry)
    cases.sort(key=lambda x: x["stableCode"])
    return {"setup": setup, "cases": cases}


def totals_of(cases: list[dict[str, Any]]) -> dict[str, int]:
    passed = sum(1 for c in cases if c["status"] == "passed")
    failed = sum(1 for c in cases if c["status"] == "failed")
    blocked = sum(1 for c in cases if c["status"] == "blocked")
    return {"cases": len(cases), "passed": passed, "failed": failed, "blocked": blocked,
            # executed = the test ran to its checks; applicationDefects = failed; testIssues / environmentIssues = not executed, by cause
            "executed": passed + failed, "applicationDefects": failed,
            "testIssues": sum(1 for c in cases if c["status"] == "blocked" and c.get("cause") != "environment"),
            "environmentIssues": sum(1 for c in cases if c["status"] == "blocked" and c.get("cause") == "environment")}


def requirement_result(codes: list[str], by_code: dict[str, str]) -> str:
    ran = [by_code[c] for c in codes if c in by_code]
    if not ran:
        return "not-run"
    if "failed" in ran:
        return "failed"
    if all(s == "passed" for s in ran) and len(ran) == len(codes):
        return "passed"
    return "partial" if "passed" in ran else "not-run"


# ---------------------------------------------------------------- running

def _scrub(text: str, secret_values: list[str]) -> str:
    for s in secret_values:
        if s and len(s) >= 3:
            text = text.replace(s, "***")
    return text


def _playwright_ready() -> None:
    try:
        import pytest_playwright  # noqa: F401
    except ImportError:
        raise RuntimeError('pytest-playwright is not installed on the server. Run "pip install -r requirements.txt" in the backend folder, '
                           'then "playwright install chromium", and restart the backend.') from None


def start_run(*, project_id: str, feature_name: str, bundle_dir: Path, base_url: str, login: dict[str, str],
              requirements: list[dict[str, Any]], feature_id: Optional[str] = None, timeout_minutes: int = 20) -> dict[str, Any]:
    """Starts a run and returns at once with status "running". Only one run per project at a time."""
    if project_id in _active:
        raise RuntimeError("A run is already in progress for this project. Wait for it to finish or cancel it.")
    if not (bundle_dir / "pytest.ini").exists():
        raise RuntimeError("No Playwright project has been built yet. Build it on the Playwright scripts screen first.")
    _playwright_ready()

    run_id = f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(3)}"
    d = run_dir(project_id, run_id)
    (d / "artifacts").mkdir(parents=True, exist_ok=True)
    record: dict[str, Any] = {
        "id": run_id, "projectId": project_id, "featureId": feature_id, "featureName": feature_name, "baseUrl": base_url,
        "status": "running", "startedAt": _now(), "setup": {"status": "not-run"},
        "totals": {"cases": 0, "passed": 0, "failed": 0, "blocked": 0, "executed": 0, "applicationDefects": 0, "testIssues": 0, "environmentIssues": 0}, "cases": [], "requirements": requirements,
    }
    _write_run(record)
    state: dict[str, Any] = {"runId": run_id, "proc": None, "cancelled": False}
    _active[project_id] = state

    secret_values = [login["password"], login["username"]]
    env = {**os.environ, "BASE_URL": base_url, "APP_USERNAME": login["username"], "APP_PASSWORD": login["password"],
           "EPIGEE_RESULTS": str(d / "results.json"), "EPIGEE_FILES_DIR": str(test_files_dir(project_id)), "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", "CI": "1"}
    cmd = [sys.executable, "-m", "pytest", "-c", str(bundle_dir / "pytest.ini"), "--rootdir", str(bundle_dir),
           "--output", str(d / "artifacts"), "-q", "-p", "no:cacheprovider", str(bundle_dir / "tests")]

    def work() -> None:
        log = ""
        live: list[dict[str, Any]] = []
        total = 0
        exit_error: Optional[str] = None
        try:
            proc = subprocess.Popen(cmd, cwd=bundle_dir, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    encoding="utf-8", errors="replace", bufsize=1)
            state["proc"] = proc
            timer = threading.Timer(timeout_minutes * 60, lambda: (state.update(cancelled=True, timedOut=True), proc.kill()))
            timer.start()
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = _scrub(raw_line, secret_values)
                log = (log + line)[-60000:]
                try:
                    if line.startswith("##epigee total "):
                        total = int(line.split()[2])
                        record["progress"] = {"done": 0, "total": total}
                        _write_run(record)
                    elif line.startswith("##epigee setup "):
                        record["setup"] = {"status": line.split()[2]}
                        _write_run(record)
                    elif line.startswith("##epigee case "):
                        _, _, outcome, ms, rest = line.rstrip("\n").split(" ", 4)
                        code, _, title = rest.partition("|")
                        status = "passed" if outcome == "passed" else "blocked" if outcome == "skipped" else "failed"
                        entry: dict[str, Any] = {"stableCode": code, "title": title, "status": status, "durationMs": int(ms)}
                        if status == "blocked":
                            entry["reason"] = "Blocked: a step has no locator yet"
                            entry.update(category="test", categoryLabel="Test issue", explain="The test could not run to the point of checking the application.")
                        if status == "failed":
                            entry["error"] = "Failed. Details appear when the run ends."
                        live.append(entry)
                        record["cases"] = list(live)
                        record["totals"] = totals_of(live)
                        record["progress"] = {"done": len(live), "total": max(total, len(live))}
                        _write_run(record)
                except (ValueError, IndexError):
                    pass  # progress is best effort
            proc.wait()
            timer.cancel()
        except Exception as e:  # noqa: BLE001
            exit_error = str(e)
        finally:
            _finish(record, d, bundle_dir, log, state, exit_error)
            _active.pop(project_id, None)

    threading.Thread(target=work, name=f"run-{run_id}", daemon=True).start()
    return dict(record)


def _finish(record: dict[str, Any], d: Path, bundle_dir: Path, log: str, state: dict[str, Any], exit_error: Optional[str]) -> None:
    finished = _now()
    done = {**record, "progress": None, "finishedAt": finished, "durationMs": _ms_between(record["startedAt"], finished)}
    if state.get("timedOut"):
        log += "\nStopped: the run took longer than the time limit."
    try:
        (d / "run.log").write_text(log, encoding="utf-8")
        shutil.rmtree(bundle_dir / ".auth", ignore_errors=True)  # a saved session must not stay on disk
        parsed = None
        try:
            parsed = parse_results(json.loads((d / "results.json").read_text(encoding="utf-8")), d)
        except (OSError, ValueError):
            parsed = None
        if state.get("cancelled") and not parsed:
            done.update(status="cancelled", message="The run was stopped.")
        elif not parsed:
            no_browser = bool(re.search(r"Executable doesn't exist|playwright install", log, re.I))
            done.update(status="error", message=(f"Playwright could not start: {exit_error}" if exit_error else
                                                 'The browser is not installed on the server. Run "playwright install chromium" in the backend folder and try again.'
                                                 if no_browser else "Playwright finished without a result. See the log for details."))
        else:
            cases = parsed["cases"]
            message = None
            if parsed["setup"].get("status") == "failed":
                message = f"Sign-in failed, so no test was run. {parsed['setup'].get('error') or ''}".strip()
                cases = [{**c, "status": "blocked", "reason": "Sign-in failed", "category": "environment", "cause": "environment",
                          "categoryLabel": CATEGORY_LABEL["environment"], "explain": _EXPLAIN["environment"]} for c in cases]
            totals = totals_of(cases)
            if message is None and not state.get("cancelled") and totals["passed"] == 0 and totals["failed"] == 0 and totals["blocked"] > 0:
                message = ("Sign-in worked, but no case could run: every case is blocked. The reason is shown on each case. "
                           "Run discovery on the Application screen, then run again.")
            if state.get("cancelled"):
                status = "cancelled"
            elif parsed["setup"].get("status") == "failed":
                status = "error"
            elif totals["failed"] > 0:
                status = "failed"
            elif totals["passed"] == 0 and totals["blocked"] > 0:
                status = "error"
            else:
                status = "passed"
            done.update(setup=parsed["setup"], cases=cases, totals=totals, message=message, status=status)
    except Exception as e:  # noqa: BLE001
        done.update(status="error", message=str(e) or "Could not read the run result.")
    _write_run(done)
    logger.info("Playwright run finished", {"runId": done["id"], "status": done["status"], "totals": done.get("totals")})


def cancel_run(project_id: str) -> bool:
    a = _active.get(project_id)
    if not a or not a.get("proc"):
        return False
    a["cancelled"] = True
    a["proc"].terminate()
    return True


# ---------------------------------------------------------------- report

def _esc(s: Any) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def _dur(n: int) -> str:
    return f"{n / 60000:.1f} min" if n >= 60000 else f"{n / 1000:.1f} s"


def render_report_html(r: dict[str, Any], project_name: str) -> str:
    """One self-contained HTML file: numbers, every case, the requirement matrix and the failure screenshots."""
    by_code = {c["stableCode"]: c["status"] for c in r.get("cases", [])}

    def shot(c: dict) -> str:
        if not c.get("screenshot"):
            return ""
        try:
            data = (run_dir(r["projectId"], r["id"]) / c["screenshot"]).read_bytes()
            if len(data) > 900_000:
                return ""
            return (f'<br><img alt="Screenshot of {_esc(c["stableCode"])}" src="data:image/png;base64,{base64.b64encode(data).decode()}" '
                    'style="max-width:420px;border:1px solid #ccc;margin-top:6px">')
        except OSError:
            return ""

    def pill(s: str) -> str:
        return f'<span class="pill {_esc(s)}">{_esc(s.replace("-", " ", 1))}</span>'

    rows = "".join(
        f"<tr><td>{_esc(c['stableCode'])}</td><td>{_esc(c['title'])}</td><td>{pill(c['status'])}</td><td>{_dur(c.get('durationMs', 0))}</td><td>"
        + (f"<strong>{_esc(c.get('failedStep', ''))}</strong><pre>{_esc(c.get('error'))}</pre>{shot(c)}" if c["status"] == "failed" else _esc((c.get("categoryLabel") + ": " if c.get("categoryLabel") else "") + (c.get("reason") or "")))
        + "</td></tr>"
        for c in r.get("cases", [])
    )
    reqs = r.get("requirements") or []
    rtm = "".join(f"<tr><td>{_esc(q['requirementCode'])}</td><td>{_esc(q['summary'])}</td><td>{_esc(', '.join(q['cases']))}</td>"
                  f"<td>{pill(requirement_result(q['cases'], by_code))}</td></tr>" for q in reqs)
    covered = sum(1 for q in reqs if requirement_result(q["cases"], by_code) != "not-run")
    t = r.get("totals", {})
    dur = f" · {_dur(r['durationMs'])}" if r.get("durationMs") else ""
    msg = f"<p><strong>{_esc(r['message'])}</strong></p>" if r.get("message") else ""
    rtm_block = (f"<h2>Requirement traceability</h2><table><thead><tr><th>Requirement</th><th>Summary</th><th>Test cases</th><th>Result</th></tr></thead>"
                 f"<tbody>{rtm}</tbody></table>") if rtm else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Test report: {_esc(r.get('featureName'))}</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;margin:32px auto;max-width:1100px;padding:0 16px;color:#1b1f24}}h1{{margin:0 0 4px}}h2{{margin-top:32px}}
.muted{{color:#5b6570}}.cards{{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}}.card{{border:1px solid #d5dae0;border-radius:8px;padding:12px 16px;min-width:120px}}.card b{{display:block;font-size:26px}}
table{{border-collapse:collapse;width:100%}}th,td{{border-bottom:1px solid #e3e7ec;padding:8px;text-align:left;vertical-align:top}}th{{background:#f3f5f8}}
.pill{{padding:2px 8px;border-radius:10px;font-size:12px;background:#eee}}.pill.passed{{background:#d9f2e0;color:#0d5c28}}.pill.failed{{background:#fbdada;color:#8a1212}}.pill.blocked,.pill.not-run,.pill.partial{{background:#fdf0cf;color:#6b4a00}}
pre{{white-space:pre-wrap;background:#f6f7f9;padding:8px;border-radius:6px;margin:6px 0;font-size:12px}}</style></head><body>
<h1>Test report: {_esc(r.get('featureName'))}</h1>
<p class="muted">{_esc(project_name)} · {_esc(r.get('baseUrl'))} · started {_esc(r.get('startedAt'))}{dur} · overall {pill(r.get('status', ''))}</p>
{msg}
<div class="cards"><div class="card"><b>{t.get('cases', 0)}</b>cases</div><div class="card"><b>{t.get('passed', 0)}</b>passed</div><div class="card"><b>{t.get('failed', 0)}</b>failed</div><div class="card"><b>{t.get('blocked', 0)}</b>blocked</div><div class="card"><b>{f'{covered}/{len(reqs)}' if reqs else '-'}</b>requirements run</div></div>
<h2>Test cases</h2><table><thead><tr><th>Case</th><th>Title</th><th>Result</th><th>Time</th><th>Details</th></tr></thead><tbody>{rows}</tbody></table>
{rtm_block}
</body></html>"""
