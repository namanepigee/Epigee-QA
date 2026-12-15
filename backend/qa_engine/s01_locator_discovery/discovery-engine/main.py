"""CLI entry point. All JSON/auth-state file exports are owned by this module."""
import asyncio
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from config import Settings
from discovery_engine import run_discovery, list_extracted_urls, get_page_data


def _safe_filename(url: str) -> str:
    parsed = urlparse(url)
    readable = f"{parsed.netloc}_{parsed.path}"
    readable = re.sub(r"[^a-zA-Z0-9_-]+", "_", readable).strip("_")[:100]
    import hashlib
    suffix = hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]
    return f"{readable or 'page'}_{suffix}.json"


async def export_discovery_files(report: dict, settings: Settings) -> dict:
    """Export one complete JSON document per URL; main.py owns all file writes.

    Only the pages actually visited in this run (plus the login page for bootstrap
    runs) are rebuilt. Other pages/*.json files are left untouched — the DB for
    those pages did not change. Per-page writes run in parallel via asyncio.to_thread
    so the CPU-bound JSON serialisation and DB reads don't stall the event loop.
    """
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    pages_dir = settings.output_dir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)

    # Remove legacy all-URL exports from earlier versions.
    for legacy_name in ("all_pages_discovery.json", "extracted_elements_and_locators.json"):
        legacy_path = settings.output_dir / legacy_name
        if legacy_path.exists():
            legacy_path.unlink()

    # Determine which pages were touched this run.
    visited: list[str] = report.get("visited_urls") or []
    # Bootstrap runs (MAX_PAGES=0) visit no pages but do capture the login page.
    login_capture = (report.get("login_page_capture") or {})
    if not visited and login_capture.get("captured"):
        login_url = login_capture.get("url")
        if login_url:
            visited = [login_url]

    # Rebuild only touched pages in parallel. Each call opens its own DB connection
    # so thread-safety is not a concern.
    def _write_page(url: str) -> str | None:
        page_data = get_page_data(url, settings.database_path)
        if page_data is None:
            return None
        path = pages_dir / _safe_filename(url)
        path.write_text(json.dumps(page_data, indent=2, ensure_ascii=False), encoding="utf-8")
        return str(path)

    page_files: list[str] = []
    if visited:
        results = await asyncio.gather(*[asyncio.to_thread(_write_page, u) for u in visited])
        page_files = [r for r in results if r is not None]

    # Storage state is operational browser state; the reusable discovery
    # function returns it but never writes it to disk.
    auth_state = report.pop("_auth_state_data", None)
    if auth_state is not None:
        settings.storage_state.parent.mkdir(parents=True, exist_ok=True)
        settings.storage_state.write_text(
            json.dumps(auth_state, indent=2), encoding="utf-8"
        )

    all_urls = list_extracted_urls(settings.app_url, settings.database_path)
    report["extracted_urls"] = all_urls
    report["page_data_files"] = page_files
    report["database"] = str(settings.database_path)
    report_path = settings.output_dir / "discovery_report.json"
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {
        "report_path": str(report_path),
        "page_data_files": page_files,
        "urls": all_urls,
    }


async def main():
    # Website-specific inputs are read here and passed to the reusable function.
    settings = Settings.from_env(require_url=True)
    report = await run_discovery(
        base_url=settings.app_url,
        username=settings.username,
        password=settings.password,
        settings=settings,
        # Optional website-level overrides can also be passed here, e.g.:
        # allowed_domains=("example.com", "auth.example.com"),
        # same_origin_only=False,
    )
    exports = await export_discovery_files(report, settings)
    print("\n[MAIN] Export completed:")
    print(json.dumps(exports, indent=2, ensure_ascii=False))
    return report


if __name__ == "__main__":
    asyncio.run(main())
