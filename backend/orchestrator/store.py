"""
Where pipeline runs are kept: ONE JSON file per run, next to the project's other data:
  storage/projects/<projectId>/pipeline/<runId>.json
The run file is the orchestrator's memory: it is what lets a paused run be resumed later, even after a restart (the
LangGraph checkpoint only holds the position of a run while this process lives). It holds no secrets and no copies of
the stage outputs.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _clean(v: Any) -> Any:
    """JSON.stringify drops undefined: here, keys whose value is None are dropped (null-valued fields are optional)."""
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [_clean(x) for x in v]
    return v


class RunStore:
    def __init__(self, projects_dir: Path):
        self.projects_dir = Path(projects_dir)
        self._lock = threading.Lock()

    def _dir(self, project_id: str) -> Path:
        if not SAFE_ID.match(project_id or ""):
            raise ValueError("Invalid project id")
        return self.projects_dir / project_id / "pipeline"

    def save(self, run: dict[str, Any]) -> None:
        run["updatedAt"] = now_iso()
        d = self._dir(run["projectId"])
        d.mkdir(parents=True, exist_ok=True)
        with self._lock:
            tmp = d / f"{run['id']}.json.tmp"
            tmp.write_text(json.dumps(_clean(run), indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(d / f"{run['id']}.json")

    def find(self, project_id: str, run_id: str) -> Optional[dict[str, Any]]:
        if not SAFE_ID.match(run_id or ""):
            return None
        try:
            return json.loads((self._dir(project_id) / f"{run_id}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def list(self, project_id: str, feature_id: Optional[str] = None) -> list[dict[str, Any]]:
        """Newest first."""
        d = self._dir(project_id)
        if not d.exists():
            return []
        runs = [r for r in (self.find(project_id, f.stem) for f in d.glob("*.json")) if r and (not feature_id or r.get("featureId") == feature_id)]
        return sorted(runs, key=lambda r: r.get("createdAt", ""), reverse=True)
