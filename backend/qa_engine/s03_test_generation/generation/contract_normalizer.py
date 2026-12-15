"""
Maps near-miss enum values from the LLM (type "Functional", priority "High", action "Click") onto the strict Test
Contract v1 vocabulary, so one stray label does not fail an entire generation. Only enum-like fields are touched;
free text is never rewritten. Also fills the fields the compact output leaves to the system.
"""
from __future__ import annotations

import json
import re
from typing import Any

from .sources import apply_sources

TEST_TYPES = ["E2E", "Integration", "Unit", "API", "UI", "Security", "Regression", "Smoke"]

TYPE_ALIASES = {
    "e2e": "E2E", "end-to-end": "E2E", "end to end": "E2E", "endtoend": "E2E", "functional": "E2E", "positive": "E2E",
    "negative": "E2E", "boundary": "E2E", "boundary value": "E2E", "business rule": "E2E", "workflow": "E2E",
    "state transition": "E2E", "performance": "E2E", "reliability": "E2E", "data integrity": "E2E", "database": "E2E",
    "system": "E2E", "acceptance": "E2E", "uat": "E2E", "scenario": "E2E",
    "integration": "Integration",
    "unit": "Unit", "component": "Unit",
    "api": "API", "service": "API", "rest": "API",
    "ui": "UI", "user interface": "UI", "gui": "UI", "usability": "UI", "accessibility": "UI", "validation": "UI",
    "field validation": "UI", "ux": "UI", "visual": "UI", "compatibility": "UI",
    "security": "Security", "authorization": "Security", "authentication": "Security", "access control": "Security",
    "regression": "Regression", "sanity": "Smoke", "smoke": "Smoke",
}

PRIORITY_ALIASES = {
    "p0": "P0", "critical": "P0", "blocker": "P0", "highest": "P0", "0": "P0",
    "p1": "P1", "high": "P1", "major": "P1", "1": "P1",
    "p2": "P2", "medium": "P2", "normal": "P2", "moderate": "P2", "2": "P2",
    "p3": "P3", "low": "P3", "minor": "P3", "trivial": "P3", "lowest": "P3", "3": "P3",
}

REQ_PRIORITY_ALIASES = {
    "critical": "Critical", "blocker": "Critical", "p0": "Critical",
    "high": "High", "major": "High", "p1": "High",
    "medium": "Medium", "normal": "Medium", "moderate": "Medium", "p2": "Medium",
    "low": "Low", "minor": "Low", "p3": "Low",
}

ACTION_ALIASES = {
    "navigate": "navigate", "open": "navigate", "goto": "navigate", "go_to": "navigate", "visit": "navigate", "launch": "navigate",
    "click": "click", "tap": "click", "press": "click", "submit": "click", "double_click": "click", "select_button": "click",
    "fill": "fill", "type": "fill", "enter": "fill", "input": "fill", "write": "fill",
    "select": "select", "choose": "select", "pick": "select", "dropdown": "select",
    "check": "check", "tick": "check", "uncheck": "uncheck", "untick": "uncheck",
    "wait_for": "wait_for", "wait": "wait_for", "waitfor": "wait_for",
    "assert": "assert", "verify": "assert", "validate": "assert", "expect": "assert", "confirm": "assert", "observe": "assert", "see": "assert",
    "hover": "hover", "mouseover": "hover",
    "press_key": "press_key", "key": "press_key", "keypress": "press_key",
    "scroll": "scroll",
}

READINESS = ["REQUIRES_DISCOVERY", "READY_FOR_AUTOMATION", "AUTOMATED", "MANUAL_ONLY"]
DATA_TYPES = ["string", "number", "boolean", "json", "secret_ref"]


def _js_str(v: Any) -> str:
    """String(v ?? '') as JavaScript writes it (true -> "true", 1.0 -> "1")."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (dict, list)):
        return "[object Object]" if isinstance(v, dict) else ",".join(_js_str(x) for x in v)
    return str(v)


def _key(v: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[_]+", " ", _js_str(v).strip().lower()))


def _action_key(v: Any) -> str:
    return re.sub(r"[\s-]+", "_", _js_str(v).strip().lower())


def _nonblank_str(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


def normalize_contract_enums(root: Any, provided: list[str] | None = None, doc_text: str | None = None) -> None:
    if not isinstance(root, dict):
        return
    # sources + conflicts (see generation/sources.py); without the list of provided inputs the extras are simply dropped
    if provided:
        apply_sources(root, provided, doc_text)
    else:
        root.pop("conflicts", None)

    if isinstance(root.get("requirements"), list):
        for r in root["requirements"]:
            if isinstance(r, dict) and "priority" in r:
                r["priority"] = REQ_PRIORITY_ALIASES.get(_key(r["priority"]), "Medium")

    if not isinstance(root.get("testCases"), list):
        return
    req_codes: list[str] = []
    if isinstance(root.get("requirements"), list):
        for r in root["requirements"]:
            code = _js_str((r or {}).get("requirementCode") if isinstance(r, dict) else None)
            if code and code not in req_codes:
                req_codes.append(code)
    first_req = req_codes[0] if req_codes else None
    seen_codes: set[str] = set()
    case_index = 0
    for tc in root["testCases"]:
        if not isinstance(tc, dict):
            continue
        case_index += 1

        # Compact-output defaults: the model is told not to send boilerplate, the system fills it in
        if not tc.get("id"):
            tc["id"] = f"tc-{case_index:03d}"
        if not _nonblank_str(tc.get("stableCode")):
            tc["stableCode"] = f"TC-GEN-{case_index:03d}"
        code = str(tc["stableCode"])
        n = 2
        while code in seen_codes:
            code = f"{tc['stableCode']}-{n}"
            n += 1
        tc["stableCode"] = code
        seen_codes.add(code)

        # Keep traceability valid even if the model mistyped a requirement code
        if isinstance(tc.get("requirementCodes"), list) and req_codes:
            ok = [_js_str(c) for c in tc["requirementCodes"] if _js_str(c) in req_codes]
            tc["requirementCodes"] = ok if ok else [first_req]
        elif req_codes and not isinstance(tc.get("requirementCodes"), list):
            tc["requirementCodes"] = [first_req]

        if tc.get("type") not in TEST_TYPES:
            original = _js_str(tc.get("type"))
            tc["type"] = TYPE_ALIASES.get(_key(tc.get("type")), "E2E")
            # keep the model's own label as a tag so the scenario category isn't lost
            if original and not isinstance(tc.get("tags"), list):
                tc["tags"] = []
            if original and isinstance(tc.get("tags"), list) and original.lower() not in tc["tags"]:
                tc["tags"].append(original.lower())

        if _js_str(tc.get("priority")) not in ("P0", "P1", "P2", "P3"):
            tc["priority"] = PRIORITY_ALIASES.get(_key(tc.get("priority")), "P2")

        if "automationReadiness" in tc and (tc["automationReadiness"] is None or _js_str(tc["automationReadiness"]) not in READINESS):
            tc["automationReadiness"] = "REQUIRES_DISCOVERY"

        if isinstance(tc.get("testData"), list):
            for d in tc["testData"]:
                if isinstance(d, dict):
                    if "value" in d and d["value"] is not None and not isinstance(d["value"], str):
                        d["value"] = json.dumps(d["value"], separators=(",", ":"), ensure_ascii=False)
                    if _js_str(d.get("dataType")) not in DATA_TYPES:
                        d["dataType"] = "string"

        if isinstance(tc.get("steps"), list):
            n = 0
            for st in tc["steps"]:
                if not isinstance(st, dict):
                    continue
                n += 1
                st["stepNumber"] = n  # guarantee sequential numbering
                if not _nonblank_str(st.get("expectedResult")):
                    st["expectedResult"] = (
                        (st["description"].strip() if _nonblank_str(st.get("description")) else "")
                        or (tc["expectedResult"].strip() if _nonblank_str(tc.get("expectedResult")) else "")
                        or "Step completes as described"
                    )
                st["action"] = ACTION_ALIASES.get(_action_key(st.get("action")), "assert")

        # AUTOMATED is not allowed when any step still needs discovery
        if tc.get("automationReadiness") == "AUTOMATED" and isinstance(tc.get("steps"), list) and any(
            isinstance(s, dict) and s.get("requiresDiscovery") is True for s in tc["steps"]
        ):
            tc["automationReadiness"] = "REQUIRES_DISCOVERY"
