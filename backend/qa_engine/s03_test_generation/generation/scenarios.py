"""
The "test scenarios": the AI's list of every atomic testable item in the BRD (rule, role, column, filter, ...).
Each test case is tagged "item:<id>" with the scenario(s) it covers. They are kept with the BRD version for review.
"""
from __future__ import annotations

import re
from typing import Any


def normalize_scenarios(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        statement = str(r.get("statement") if r.get("statement") is not None else "").strip()
        if not statement:
            continue
        sid = str(r.get("id") if r.get("id") is not None else "").strip().upper()
        if not re.match(r"^I-\d+$", sid) or sid in seen:
            sid = f"I-{len(out) + 1:02d}"
        while sid in seen:
            sid = f"I-{int(sid[2:]) + 1:02d}"
        seen.add(sid)
        out.append({
            "id": sid,
            "requirementCode": str(r.get("requirementCode") if r.get("requirementCode") is not None else "").strip(),
            "kind": str(r.get("kind") if r.get("kind") is not None else "rule").strip().lower() or "rule",
            "statement": statement[:400],
        })
    return out
