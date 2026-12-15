"""
Stage 01 adapter around the discovery engine (discovery-engine/, a teammate's code, kept unchanged).

The engine's rules are kept:
 - every discovery run goes through its own entry point, main.py, as a FRESH PROCESS (its config is read at import time);
 - settings are passed as environment variables, one run at a time per project;
 - results are read back through its public API (read_pages.py -> list_extracted_urls / get_page_data);
 - it never fills, submits or saves anything in the application (its safety rules, not changed here).

Per project, the engine's working folder is storage/projects/<projectId>/discovery/:
  knowledge.db (the history, accumulates), auth_state.json (a live session: SECRET, never served),
  discovery_report.json (last run), pages/*.json (exports), run.log (password removed).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from shared.config import env
from shared.utils.logger import logger

HERE = Path(__file__).resolve().parent
ENGINE_DIR = HERE / "discovery-engine"
MAIN = ENGINE_DIR / "main.py"
READER = HERE / "read_pages.py"
SCHEMA_MAJOR = "1."


class DiscoveryError(Exception):
    """A discovery run could not produce a result (login failed, browser missing, timeout...)."""


class DiscoveryTimeout(DiscoveryError):
    """The engine was stopped by the time limit. What it had already saved in knowledge.db is still usable."""


@dataclass
class DiscoveryResult:
    status: str  # completed | partial | authentication_required
    report: dict[str, Any]
    pages: dict[str, dict[str, Any]] = field(default_factory=dict)  # url -> schema 1.2 page document
    notes: list[str] = field(default_factory=list)


def work_dir(project_dir: Path) -> Path:
    return project_dir / "discovery"


def _engine_env(*, app_url: str, username: str, password: str, max_pages: int, use_saved_auth: bool) -> dict[str, str]:
    """Every setting the engine reads is pinned here, so no .env file it might find can change a run."""
    keep = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "SYSTEMROOT", "TEMP", "TMP", "LANG", "LC_ALL", "PLAYWRIGHT_BROWSERS_PATH", "VIRTUAL_ENV")}
    return {
        **keep,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
        "APP_URL": app_url,
        "APP_USERNAME": username,
        "APP_PASSWORD": password,
        "ALLOWED_DOMAINS": "",
        "SAME_ORIGIN_ONLY": "true",
        "USE_SAVED_AUTH": "true" if use_saved_auth else "false",
        "STORAGE_STATE": "auth_state.json",
        "OUTPUT_DIR": ".",
        "DATABASE_PATH": "knowledge.db",
        "HEADLESS": "true" if env.DISCOVERY_HEADLESS else "false",
        "BROWSER": "chromium",
        "MAX_PAGES": str(max_pages),
        "MAX_DEPTH": "10",
        "MAX_ACTIONS_PER_PAGE": str(env.DISCOVERY_MAX_ACTIONS_PER_PAGE),
        "NAVIGATION_TIMEOUT_MS": "30000",
        "ACTION_TIMEOUT_MS": "10000",
        "DOM_MAX_ELEMENTS": "1000",
        "DOM_MAX_TEXT": "300",
        # "none" (the default): no LLM is called while generating locators. "ollama" / "gemini" turn the engine's
        # action planner and locator fallback back on.
        "LLM_PROVIDER": env.DISCOVERY_LLM_PROVIDER,
        "OLLAMA_URL": env.OLLAMA_URL,
        "OLLAMA_MODEL": env.OLLAMA_MODEL,
        "OLLAMA_TIMEOUT": "180",
        "GEMINI_API_KEY": env.GEMINI_API_KEY if env.DISCOVERY_LLM_PROVIDER == "gemini" else "",
        "GEMINI_MODEL": env.DISCOVERY_GEMINI_MODEL,
        "LLM_LOCATOR_FALLBACK": "false" if env.DISCOVERY_LLM_PROVIDER == "none" else "true",
        "LLM_LOCATOR_MAX_ELEMENTS": "12",
    }


def _scrub(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if s and len(s) >= 3:
            text = text.replace(s, "***")
    return text


def _run_main(cwd: Path, engine_env: dict[str, str], timeout_s: int) -> dict[str, Any]:
    """One discovery run = one process of the engine's main.py. Returns its discovery_report.json."""
    report_file = cwd / "discovery_report.json"
    report_file.unlink(missing_ok=True)
    secrets = [engine_env.get("APP_PASSWORD", "")]
    # Run the engine and stream its output: to run.log as it happens (so progress can be watched with `tail -f`) and,
    # for its status lines, to the backend log.
    log_path = cwd / "run.log"
    lines: list[str] = []
    proc = subprocess.Popen([sys.executable, str(MAIN)], cwd=cwd, env={**engine_env, "PYTHONUNBUFFERED": "1"},
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")

    def pump() -> None:
        with log_path.open("w", encoding="utf-8") as f:
            for raw in proc.stdout:  # type: ignore[union-attr]
                line = _scrub(raw, secrets)
                lines.append(line)
                f.write(line)
                f.flush()
                if line.startswith(("[PAGE", "[AUTH]", "[MAIN]")):
                    logger.info("[discovery] " + line.strip()[:300])

    reader = threading.Thread(target=pump, name="discovery-log", daemon=True)
    reader.start()
    try:
        proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        reader.join(5)
        raise DiscoveryTimeout(f"The discovery run took longer than {timeout_s // 60} minutes and was stopped.") from None
    reader.join(10)
    log = "".join(lines)
    if not report_file.exists():
        tail = " ".join(log.strip().splitlines()[-4:])[-400:]
        if "Executable doesn't exist" in log or "playwright install" in log:
            raise DiscoveryError('The browser is not installed on the server. Run "playwright install chromium" and try again.')
        raise DiscoveryError(f"The discovery engine finished without a report. {tail}".strip())
    return json.loads(report_file.read_text(encoding="utf-8"))


def read_pages(project_dir: Path, base_url: str, urls: Optional[list[str]] = None) -> dict[str, Any]:
    """{urls, pages}: page documents straight from the engine's database, through its public API."""
    cwd = work_dir(project_dir)
    proc = subprocess.run(
        [sys.executable, str(READER), str(ENGINE_DIR), str(cwd / "knowledge.db"), base_url, *(urls or [])],
        cwd=cwd if cwd.exists() else None, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    if proc.returncode != 0:
        raise DiscoveryError(f"Could not read the discovery database: {proc.stderr.strip()[-300:]}")
    out = json.loads(proc.stdout or "{}")
    for url, doc in list(out.get("pages", {}).items()):
        if not str(doc.get("schema_version", "")).startswith(SCHEMA_MAJOR):
            raise DiscoveryError(f"Unsupported discovery schema {doc.get('schema_version')} for {url} (expected 1.x).")
    return out


def _origin(url: str) -> str:
    u = urlparse(url)
    return f"{u.scheme}://{u.netloc}"


def discover(project_dir: Path, *, start_url: str, username: str, password: str, max_pages: int = 1) -> DiscoveryResult:
    """
    The engine's recommended procedure:
      1. sign-in bootstrap (MAX_PAGES=0, USE_SAVED_AUTH=false) when there is no saved session yet;
      2. the discovery run itself (MAX_PAGES=max_pages, USE_SAVED_AUTH=true) starting at start_url.
    A failed sign-in with a saved session is retried once with a fresh login.
    """
    if not start_url.lower().startswith(("http://", "https://")):
        raise DiscoveryError("The address to discover must start with http:// or https://.")
    cwd = work_dir(project_dir)
    cwd.mkdir(parents=True, exist_ok=True)
    timeout_s = env.DISCOVERY_TIMEOUT_MINUTES * 60
    notes: list[str] = []
    base = _origin(start_url)
    session = cwd / "auth_state.json"

    login_urls: list[str] = []

    def note_login(r: dict[str, Any]) -> None:
        url = (r.get("login_page_capture") or {}).get("url")
        if url and url not in login_urls:
            login_urls.append(url)

    def bootstrap() -> None:
        r = _run_main(cwd, _engine_env(app_url=start_url, username=username, password=password, max_pages=0, use_saved_auth=False), timeout_s)
        note_login(r)
        if r.get("status") == "authentication_required":
            raise DiscoveryError(f"Sign-in failed: {r.get('reason') or (r.get('authentication') or {}).get('reason') or 'check the test login on the Connect screen.'}")
        notes.append("Signed in and saved the session for the discovery runs.")

    if not session.exists() or session.stat().st_size < 5:
        bootstrap()
    try:
        report = _run_main(cwd, _engine_env(app_url=start_url, username=username, password=password, max_pages=max_pages, use_saved_auth=True), timeout_s)
    except DiscoveryTimeout as e:
        # The pages captured before the time limit are already in the database: use them instead of throwing the work away.
        saved = read_pages(project_dir, base, None)
        app_pages = {u: d for u, d in saved["pages"].items() if (d.get("page") or {}).get("page_type") != "authentication"}
        if not app_pages:
            raise
        notes.append(f"{e} The {len(app_pages)} page(s) captured so far are kept; raise DISCOVERY_TIMEOUT_MINUTES or lower DISCOVERY_MAX_PAGES for a complete run.")
        return DiscoveryResult(status="partial", report={"status": "partial", "visited_urls": list(app_pages)}, pages=saved["pages"], notes=notes)
    if report.get("status") == "authentication_required":
        notes.append("The saved session had expired; signed in again.")
        bootstrap()
        report = _run_main(cwd, _engine_env(app_url=start_url, username=username, password=password, max_pages=max_pages, use_saved_auth=True), timeout_s)
    if report.get("status") == "authentication_required":
        raise DiscoveryError(f"Sign-in failed: {report.get('reason') or 'check the test login on the Connect screen.'}")

    note_login(report)
    visited = list(report.get("visited_urls") or [])
    # the login page the engine captured on the way is kept too, so generated tests sign in with its real locators
    wanted = visited + [u for u in login_urls if u not in visited]
    pages = read_pages(project_dir, base, wanted or None)["pages"]
    incomplete = report.get("incomplete_pages") or []
    if incomplete:
        notes.append(f"{len(incomplete)} page(s) were only partly explored (limits reached); their element lists may be incomplete.")
    if report.get("status") == "partial" and report.get("remaining_queue"):
        notes.append(f"{report['remaining_queue']} more page(s) were found but not visited (page limit {max_pages}).")
    return DiscoveryResult(status=report.get("status", "completed"), report=report, pages=pages, notes=notes)
