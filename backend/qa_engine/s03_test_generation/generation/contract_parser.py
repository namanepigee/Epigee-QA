"""Parses a raw model reply into a validated Test Contract v1 (with optional step-to-element mapping)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from qa_engine.s02_locator_registry import LocatorRegistry, apply_step_mapping
from shared.contracts import TestContractV1, validate_test_contract

from .contract_normalizer import normalize_contract_enums


@dataclass
class ParsedContract:
    success: bool
    contract: Optional[TestContractV1] = None
    # True when the reply was cut off and only the complete test cases before the cut were kept
    salvaged: bool = False
    # the model's own list of testable items (planning aid); not part of the contract
    inventory: Optional[list] = None
    # raw 'impacted' list (incremental generation only)
    impacted: Any = None
    errors: Optional[list[str]] = None
    # how many steps were matched to registry elements (only when a registry was supplied)
    mapping: Optional[dict[str, int]] = None
    token_usage: Optional[dict] = None


def extract_json_text(raw_text: str) -> str:
    """Pulls the JSON object out of a model reply: strips markdown fences and prose before/after the object."""
    import re

    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*```\s*$", "", cleaned)
    if not cleaned.startswith("{"):
        first, last = cleaned.find("{"), cleaned.rfind("}")
        if first != -1 and last > first:
            cleaned = cleaned[first:last + 1]
    return cleaned


def salvage_truncated_json(text: str) -> Optional[str]:
    """When a reply is cut off (token limit), keep everything up to the last COMPLETE top-level array element and close
    the document. Only valid once the "testCases" array has started."""
    in_string = escaped = False
    stack: list[str] = []
    last_good = -1
    for i, c in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                in_string = False
            continue
        if c == '"':
            in_string = True
        elif c in "{[":
            stack.append(c)
        elif c in "}]":
            if stack:
                stack.pop()
            if c == "}" and len(stack) == 2 and stack[0] == "{" and stack[1] == "[":
                last_good = i
    if last_good < 0 or text.rfind('"testCases"', 0, last_good + 1) == -1:
        return None
    return text[:last_good + 1] + "]}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_contract_response(raw_text: str, ids: dict[str, str], model_name: str,
                            registry: Optional[LocatorRegistry] = None, provided: Optional[list[str]] = None, doc_text: Optional[str] = None) -> ParsedContract:
    """Parses a raw model reply, stamps metadata, normalizes enum drift and validates against Test Contract v1."""
    salvaged = False
    inventory = None
    impacted = None
    json_text = extract_json_text(raw_text)
    try:
        parsed: Any = json.loads(json_text)
    except ValueError as json_err:
        repaired = salvage_truncated_json(json_text)
        try:
            if not repaired:
                raise json_err
            parsed = json.loads(repaired)
            salvaged = True
        except ValueError:
            return ParsedContract(False, errors=[f"JSON syntax parse error: {json_err}"])

    if isinstance(parsed, dict):
        parsed["schema_version"] = "1.0.0"
        if isinstance(parsed.get("inventory"), list):
            inventory = parsed["inventory"]
        parsed.pop("inventory", None)
        impacted = parsed.pop("impacted", None)
        if not isinstance(parsed.get("metadata"), dict):
            parsed["metadata"] = {}
        meta = parsed["metadata"]
        meta["projectId"] = meta.get("projectId") or ids["projectId"]
        meta["documentId"] = meta.get("documentId") or ids["documentId"]
        meta["generatedAt"] = meta.get("generatedAt") or _now()
        meta["aiModel"] = meta.get("aiModel") or model_name
        if not isinstance(parsed.get("requirements"), list):
            parsed["requirements"] = []
        if not isinstance(parsed.get("testCases"), list):
            parsed["testCases"] = []
        meta["totalRequirements"] = len(parsed["requirements"])
        meta["totalCases"] = len(parsed["testCases"])

    normalize_contract_enums(parsed, provided, doc_text)
    mapping = apply_step_mapping(parsed, registry) if registry is not None and len(registry.screens) > 0 else None
    v = validate_test_contract(parsed)
    if not v.success:
        return ParsedContract(False, errors=v.errors)
    return ParsedContract(True, contract=v.data, salvaged=salvaged, inventory=inventory, impacted=impacted, mapping=mapping)
