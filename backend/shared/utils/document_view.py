"""
Screen design images are stored as base64 data URLs inside document.metadata so they can be sent to the vision model.
They must never be shipped to the browser on list/detail calls (multi-MB payloads): replace them with a `hasImage` flag.
"""
from __future__ import annotations

from typing import Any


def sanitize_document(doc: dict[str, Any]) -> dict[str, Any]:
    meta = doc.get("metadata")
    if not isinstance(meta, dict) or not isinstance(meta.get("screenDesigns"), list):
        return doc
    screens = []
    for s in meta["screenDesigns"]:
        if not isinstance(s, dict):
            continue
        rest = {k: v for k, v in s.items() if k != "dataUrl"}
        rest["hasImage"] = isinstance(s.get("dataUrl"), str) and len(s["dataUrl"]) > 0
        screens.append(rest)
    return {**doc, "metadata": {**meta, "screenDesigns": screens}}


def without_raw_content(doc: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in doc.items() if k != "rawContent"}
