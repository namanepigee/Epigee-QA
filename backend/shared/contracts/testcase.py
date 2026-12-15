"""Test cases, coverage report and the full Test Contract v1 (schemas/testcase.v1.json)."""
from __future__ import annotations

from typing import Any, Literal, Optional, Union

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr

from .actions import ActionVocabulary, AssertionDefinition, LocatorDefinition
from .base import ZModel, opt
from .brd import Requirement, UploadedDocument

TestCaseType = Literal["E2E", "Integration", "Unit", "API", "UI", "Security", "Regression", "Smoke"]
TEST_CASE_TYPES = ["E2E", "Integration", "Unit", "API", "UI", "Security", "Regression", "Smoke"]
TestCasePriority = Literal["P0", "P1", "P2", "P3"]
ScenarioCategory = Literal[
    "POSITIVE_FUNCTIONAL", "NEGATIVE_FUNCTIONAL", "BOUNDARY_VALUE", "EQUIVALENCE_PARTITION", "FIELD_VALIDATION",
    "BUSINESS_RULE", "AUTHENTICATION_AUTHORIZATION", "ROLES_PERMISSIONS", "WORKFLOW_STATE_TRANSITION",
    "INTEGRATION_API", "DATA_INTEGRITY", "ACCESSIBILITY_USABILITY", "PERFORMANCE_RELIABILITY", "SECURITY",
]
AutomationReadiness = Literal["REQUIRES_DISCOVERY", "READY_FOR_AUTOMATION", "AUTOMATED", "MANUAL_ONLY"]
TestCaseStatus = Literal["DRAFT", "REVIEWED", "APPROVED", "DEPRECATED", "ARCHIVED"]
TEST_CASE_STATUSES = ["DRAFT", "REVIEWED", "APPROVED", "DEPRECATED", "ARCHIVED"]
TestDataType = Literal["string", "number", "boolean", "json", "secret_ref"]


class ExecutionPrerequisites(ZModel):
    requiresDiscovery: bool = True
    requiresEnvironmentSetup: bool = False
    requiresCredentials: bool = False
    requiresExternalServices: bool = False
    requiresHumanReview: bool = False
    setupInstructions: Optional[str] = opt()


class TestDataItem(ZModel):
    __test__ = False
    key: str = Field(min_length=1)
    value: str
    dataType: TestDataType = "string"
    description: Optional[str] = opt()
    isMasked: bool = False


InputData = Union[StrictStr, StrictBool, StrictInt, StrictFloat, dict[str, Any], None]


class TestStep(ZModel):
    __test__ = False
    stepNumber: int = Field(gt=0)
    action: ActionVocabulary
    description: Optional[str] = opt()
    locator: Optional[LocatorDefinition] = opt()
    requiresDiscovery: bool = True
    inputData: InputData = opt()
    expectedResult: str = Field(min_length=1)
    timeoutMs: int = Field(default=10000, gt=0)
    assertions: list[AssertionDefinition] = Field(default_factory=list)


def _default_prereqs() -> ExecutionPrerequisites:
    return ExecutionPrerequisites(
        requiresDiscovery=True, requiresEnvironmentSetup=False, requiresCredentials=False,
        requiresExternalServices=False, requiresHumanReview=False,
    )


class TestCase(ZModel):
    __test__ = False
    id: str = Field(min_length=1)
    stableCode: str = Field(min_length=1)
    requirementCodes: list[str] = Field(min_length=1)
    title: str = Field(min_length=3)
    description: str = ""
    category: ScenarioCategory = "POSITIVE_FUNCTIONAL"
    type: TestCaseType = "E2E"
    priority: TestCasePriority = "P1"
    preConditions: list[str] = Field(default_factory=list)
    postConditions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    expectedResult: str = ""
    actualResult: str = "Pending execution"
    statusReasoning: str = "N/A - Ready for Baseline"
    automationReadiness: AutomationReadiness = "REQUIRES_DISCOVERY"
    executionPrerequisites: ExecutionPrerequisites = Field(default_factory=_default_prereqs)
    fingerprint: Optional[str] = opt()
    status: TestCaseStatus = "DRAFT"
    tags: list[str] = Field(default_factory=list)
    testData: list[TestDataItem] = Field(default_factory=list)
    steps: list[TestStep] = Field(min_length=1)
    assertions: list[AssertionDefinition] = Field(default_factory=list)
    version: int = Field(default=1, gt=0)
    isApproved: bool = False


QualityIssueType = Literal["MISSING_ACCEPTANCE_CRITERIA", "CONTRADICTION", "UNCLEAR_RULE", "AUTOMATION_BLOCKER", "HIGH_RISK_GAP"]
QualityIssueSeverity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]


class QualityIssue(ZModel):
    type: QualityIssueType
    severity: QualityIssueSeverity
    requirementCode: Optional[str] = opt()
    title: str = Field(min_length=1)
    description: str
    recommendation: Optional[str] = opt()


class RequirementCoverageItem(ZModel):
    requirementCode: str
    summary: str
    priority: str = "Medium"
    category: str = "General"
    testCaseCount: int = Field(ge=0)
    testCaseCodes: list[str]
    coveredCategories: list[ScenarioCategory]
    isCovered: bool
    coverageStatus: Literal["FULLY_COVERED", "PARTIALLY_COVERED", "UNCOVERED"]
    gaps: list[str] = Field(default_factory=list)


class CoverageReport(ZModel):
    totalRequirements: int = Field(ge=0)
    coveredRequirements: int = Field(ge=0)
    uncoveredRequirements: int = Field(ge=0)
    coveragePercentage: float = Field(ge=0, le=100)
    uncoveredRequirementCodes: list[str]
    items: list[RequirementCoverageItem]
    categoryDistribution: dict[str, int]
    qualityIssues: list[QualityIssue] = Field(default_factory=list)
    factsCount: int = Field(default=0, ge=0)
    assumptionsCount: int = Field(default=0, ge=0)
    recommendationsCount: int = Field(default=0, ge=0)


class ConflictRecord(ZModel):
    """Two inputs (for example the BRD and a screenshot) disagree about the same item. The two linked test cases carry the tag
    `conflict:<id>`; a person decides which one to keep."""
    id: str = Field(min_length=1)
    item: str = Field(min_length=1)
    requirementCode: Optional[str] = opt()
    documentSource: str = "BRD"
    documentSays: str = ""
    otherSource: str = "Screenshot"
    otherSays: str = ""


class TestContractMetadata(ZModel):
    __test__ = False
    projectId: str = Field(min_length=1)
    documentId: Optional[str] = opt()
    generatedAt: str
    aiModel: Optional[str] = opt()
    totalRequirements: int = Field(ge=0)
    totalCases: int = Field(ge=0)
    ambiguityFlagCount: int = Field(default=0, ge=0)


class TestContractV1(ZModel):
    __test__ = False
    schema_ref: Optional[str] = opt(alias="$schema")
    schema_version: Literal["1.0.0"]
    metadata: TestContractMetadata
    document: Optional[UploadedDocument] = opt()
    requirements: list[Requirement]
    conflicts: Optional[list[ConflictRecord]] = opt()
    testCases: list[TestCase]
    coverageReport: Optional[CoverageReport] = opt()


def contract_issues(contract: TestContractV1) -> list[str]:
    """The cross-field rules of Test Contract v1 (zod superRefine):
    1. every requirementCode a case references exists; 2. stableCode is unique; 3. steps are numbered 1, 2, 3...;
    4. a case that still needs UI discovery cannot claim AUTOMATED."""
    issues: list[str] = []
    valid = {r.requirementCode for r in contract.requirements}
    seen: set[str] = set()
    for i, tc in enumerate(contract.testCases):
        for code in tc.requirementCodes:
            if code not in valid:
                issues.append(
                    f"[testCases.{i}.requirementCodes] Broken requirement reference: Test case '{tc.stableCode}' references "
                    f"requirement '{code}', which does not exist in requirements list."
                )
        if tc.stableCode in seen:
            issues.append(f"[testCases.{i}.stableCode] Duplicate test case stableCode '{tc.stableCode}' detected in contract.")
        seen.add(tc.stableCode)
        for j, step in enumerate(tc.steps):
            if step.stepNumber != j + 1:
                issues.append(
                    f"[testCases.{i}.steps.{j}.stepNumber] Step numbers must be strictly sequential "
                    f"(expected stepNumber {j + 1}, got {step.stepNumber})."
                )
        unresolved = any(s.requiresDiscovery or (s.locator is not None and s.locator.strategy == "unresolved_discovery") for s in tc.steps)
        if unresolved and tc.automationReadiness == "AUTOMATED":
            issues.append(
                f"[testCases.{i}.automationReadiness] Test case '{tc.stableCode}' is marked as 'AUTOMATED' but contains "
                "unresolved locators requiring UI discovery."
            )
    return issues
