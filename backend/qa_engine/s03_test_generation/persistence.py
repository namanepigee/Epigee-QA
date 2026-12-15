"""Database writes of stage 03 shared by the generators. Approved test cases are NEVER overwritten."""
from __future__ import annotations

from typing import Any, Optional

from django.db.models import Max

from shared.contracts import Requirement as ContractRequirement
from shared.db.models import Requirement, TestCase, TestCaseRequirementMapping, TestCaseVersion, TestData, TestStep


def upsert_requirement(document_id: str, req: ContractRequirement) -> Requirement:
    values = {
        "category": req.category or "General",
        "summary": req.summary,
        "description": req.description or None,
        "acceptance_criteria": list(req.acceptanceCriteria or []),
        "priority": req.priority or "Medium",
        "source_section": req.sourceSection or None,
        "source_page": req.sourcePage or None,
        "source_paragraph": req.sourceParagraph or None,
        "is_ambiguous": bool(req.isAmbiguous),
        "ambiguity_notes": req.ambiguityNotes or None,
        "assumptions": list(req.assumptions or []),
    }
    obj, _ = Requirement.objects.update_or_create(document_id=document_id, requirement_code=req.requirementCode, defaults=values)
    return obj


def next_version_number(tc: TestCase) -> int:
    latest = TestCaseVersion.objects.filter(test_case=tc).aggregate(m=Max("version_number"))["m"] or 0
    return max(latest, tc.current_version) + 1


def upsert_version(tc: TestCase, *, create: dict[str, Any], update: dict[str, Any]) -> None:
    """Prisma upsert on (testCaseId, versionNumber = tc.currentVersion)."""
    v = TestCaseVersion.objects.filter(test_case=tc, version_number=tc.current_version).first()
    if v is None:
        TestCaseVersion.objects.create(test_case=tc, version_number=tc.current_version, **create)
    else:
        for k, val in update.items():
            setattr(v, k, val)
        v.save()


def link_requirements(tc: TestCase, codes: list[str], code_to_id: dict[str, str]) -> None:
    for code in codes:
        rid = code_to_id.get(code)
        if rid:
            TestCaseRequirementMapping.objects.get_or_create(test_case=tc, requirement_id=rid)


def replace_steps(tc: TestCase, steps: list[Any]) -> None:
    TestStep.objects.filter(test_case=tc).delete()
    TestStep.objects.bulk_create([
        TestStep(
            test_case=tc,
            step_number=s.stepNumber,
            action=s.action,
            description=s.description or None,
            locator=s.locator.dump() if s.locator is not None else None,
            requires_discovery=s.requiresDiscovery,
            input_data=s.inputData if s.inputData not in (None, "", 0, False) else None,
            expected_result=s.expectedResult,
            timeout_ms=s.timeoutMs or 10000,
        )
        for s in steps
    ])


def replace_test_data(tc: TestCase, items: list[Any]) -> None:
    TestData.objects.filter(test_case=tc).delete()
    TestData.objects.bulk_create([
        TestData(test_case=tc, key=d.key, value=d.value, data_type=d.dataType or "string", description=d.description or None, is_masked=bool(d.isMasked))
        for d in items
    ])


def find_case(project_id: str, stable_code: str) -> Optional[TestCase]:
    return TestCase.objects.filter(project_id=project_id, stable_code=stable_code).first()
