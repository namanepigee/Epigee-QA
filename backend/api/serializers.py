"""Nested shapes the API returned through Prisma `include`s, rebuilt from Django rows."""
from __future__ import annotations

from typing import Any, Iterable

from django.db.models import Prefetch, QuerySet

from qa_engine.s03_test_generation import conflict_ids_from_tags, sources_from_tags
from shared.db.models import TestCase, TestCaseRequirementMapping, TestCaseVersion, TestStep
from shared.db.serialize import row, rows


def with_case_relations(qs: QuerySet, *, versions: bool = True, assertions: bool = True) -> QuerySet:
    prefetch: list[Any] = [
        Prefetch("steps", queryset=TestStep.objects.order_by("step_number")),
        Prefetch("requirement_mappings", queryset=TestCaseRequirementMapping.objects.select_related("requirement")),
        "test_data",
    ]
    if assertions:
        prefetch.append("assertions")
    if versions:
        prefetch.append(Prefetch("versions", queryset=TestCaseVersion.objects.order_by("-version_number")))
    return qs.prefetch_related(*prefetch)


def mapping_with_requirement(m: TestCaseRequirementMapping) -> dict[str, Any]:
    return {**row(m), "requirement": row(m.requirement)}


def case_full(tc: TestCase, *, versions: bool = True, assertions: bool = True, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    out = {
        **row(tc),
        "steps": rows(tc.steps.all()),
        "requirementMappings": [mapping_with_requirement(m) for m in tc.requirement_mappings.all()],
        "testData": rows(tc.test_data.all()),
        # where the case comes from (BRD, User manual, Screenshot, DB schema, Use case; one or more) and the conflicts it belongs to
        "sources": sources_from_tags(tc.tags),
        "conflictIds": conflict_ids_from_tags(tc.tags),
    }
    if assertions:
        out["assertions"] = rows(tc.assertions.all())
    if versions:
        out["versions"] = rows(tc.versions.all())
    if extra:
        out.update(extra)
    return out


def cases_full(qs: Iterable[TestCase], **kw) -> list[dict[str, Any]]:
    return [case_full(tc, **kw) for tc in qs]
