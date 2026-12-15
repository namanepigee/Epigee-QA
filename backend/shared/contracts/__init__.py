"""Contract v1: the shapes every stage agrees on. A breaking change goes in a new v2 module."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import pydantic

from .actions import ACTIONS, AssertionDefinition, LocatorDefinition  # noqa: F401
from .brd import Requirement, UploadedDocument  # noqa: F401
from .testcase import (  # noqa: F401
    TEST_CASE_STATUSES,
    TEST_CASE_TYPES,
    ConflictRecord,
    CoverageReport,
    ExecutionPrerequisites,
    QualityIssue,
    RequirementCoverageItem,
    TestCase,
    TestContractV1,
    TestDataItem,
    TestStep,
    contract_issues,
)


def pydantic_messages(err: pydantic.ValidationError) -> list[str]:
    out = []
    for e in err.errors():
        path = ".".join(str(p) for p in e.get("loc", ()))
        msg = e.get("msg", "Invalid value")
        out.append(f"[{path}] {msg}" if path else msg)
    return out


@dataclass
class ContractValidation:
    success: bool
    data: Optional[TestContractV1] = None
    errors: Optional[list[str]] = None


def validate_test_contract(value: Any) -> ContractValidation:
    """Validate any object against Test Contract v1: { success, data } or { success: False, errors: [...] }."""
    try:
        contract = TestContractV1.model_validate(value)
    except pydantic.ValidationError as e:
        return ContractValidation(False, errors=pydantic_messages(e))
    issues = contract_issues(contract)
    if issues:
        return ContractValidation(False, errors=issues)
    return ContractValidation(True, data=contract)
