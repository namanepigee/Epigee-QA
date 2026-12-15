"""
Files the user provides for tests that attach a file (an upload screen). They live in storage/projects/<id>/test-files/ and
are shared by every feature of the project. The generated tests read them by name (support.upload_file), so a step such as
"Select file statement.xlsx in the dialog" attaches exactly that file.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from qa_engine.s02_locator_registry import project_dir
from shared.utils.errors import NotFoundError, ValidationError
from shared.utils.logger import logger

MAX_FILE_MB = 25
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.()\-]{0,150}$")


def test_files_dir(project_id: str) -> Path:
    return project_dir(project_id) / "test-files"


def _clean(name: str) -> str:
    base = (name or "").replace("\\", "/").split("/")[-1].strip()
    if not _SAFE_NAME.match(base) or ".." in base:
        raise ValidationError("The file name may only use letters, digits, spaces and _ . ( ) -")
    return base


def list_test_files(project_id: str) -> list[dict[str, Any]]:
    d = test_files_dir(project_id)
    if not d.is_dir():
        return []
    return [{"name": f.name, "size": f.stat().st_size} for f in sorted(d.iterdir()) if f.is_file()]


def save_test_file(project_id: str, name: str, data: bytes) -> dict[str, Any]:
    name = _clean(name)
    if not data:
        raise ValidationError("The file is empty.")
    if len(data) > MAX_FILE_MB * 1024 * 1024:
        raise ValidationError(f"The file is larger than {MAX_FILE_MB} MB.")
    d = test_files_dir(project_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(data)
    logger.info("Test file saved", {"projectId": project_id, "name": name, "size": len(data)})
    return {"name": name, "size": len(data)}


def delete_test_file(project_id: str, name: str) -> dict[str, Any]:
    target = test_files_dir(project_id) / _clean(name)
    if not target.is_file():
        raise NotFoundError(f"File '{name}'")
    target.unlink()
    return {"deleted": name}
