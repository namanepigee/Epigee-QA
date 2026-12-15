"""Review side: counting test cases and approving them. No AI. Used by the review endpoints and the Review agent."""
from __future__ import annotations

from typing import Optional

from django.db import transaction
from django.db.models import Q
from django.utils import timezone as djtz

from shared.db.models import TestCase, TestCaseVersion
from shared.utils.errors import ValidationError
from shared.utils.logger import logger

LIVE_EXCLUDED = ["DEPRECATED", "ARCHIVED"]


def scope_query(project_id: Optional[str] = None, feature_id: Optional[str] = None, document_id: Optional[str] = None):
    q = TestCase.objects.all()
    if project_id:
        q = q.filter(project_id=project_id)
    if feature_id:
        q = q.filter(feature_id=feature_id)
    if document_id:
        # limit to the cases generated from one BRD version
        q = q.filter(Q(requirement_mappings__requirement__document_id=document_id)).distinct()
    return q


def count_cases(project_id: Optional[str] = None, feature_id: Optional[str] = None, document_id: Optional[str] = None) -> dict[str, int]:
    """How many live cases are in scope: waiting for review (DRAFT/REVIEWED) and already approved."""
    q = scope_query(project_id, feature_id, document_id)
    return {
        "total": q.exclude(status__in=LIVE_EXCLUDED).count(),
        "pending": q.filter(status__in=["DRAFT", "REVIEWED"]).count(),
        "approved": q.filter(status="APPROVED").count(),
    }


def snapshot_of(tc: TestCase) -> dict:
    from shared.db.serialize import rows

    return {"title": tc.title, "description": tc.description, "type": tc.type, "priority": tc.priority,
            "steps": rows(tc.steps.all()), "testData": rows(tc.test_data.all()),
            "requirementCodes": [m.requirement.requirement_code for m in tc.requirement_mappings.select_related("requirement")]}


def approve_cases(project_id: Optional[str] = None, feature_id: Optional[str] = None, document_id: Optional[str] = None,
                  reviewer: Optional[str] = None) -> dict[str, int]:
    """Approve every DRAFT/REVIEWED case in scope (a version snapshot is stored for each)."""
    if not project_id and not feature_id:
        raise ValidationError("projectId or featureId is required")
    cases = list(scope_query(project_id, feature_id, document_id).filter(status__in=["DRAFT", "REVIEWED"]))
    approver = reviewer or "QA Reviewer"
    with transaction.atomic():
        for tc in cases:
            TestCase.objects.filter(id=tc.id).update(status="APPROVED", updated_at=djtz.now())
            now = djtz.now()
            v = TestCaseVersion.objects.filter(test_case=tc, version_number=tc.current_version).first()
            if v is None:
                TestCaseVersion.objects.create(test_case=tc, version_number=tc.current_version, title=tc.title, description=tc.description,
                                               priority=tc.priority, type=tc.type, status="APPROVED", automation_readiness=tc.automation_readiness,
                                               snapshot=snapshot_of(tc), change_summary="Bulk approved", is_approved=True, approved_at=now,
                                               approved_by=approver, ai_generated=False)
            else:
                v.status, v.is_approved, v.approved_at, v.approved_by, v.change_summary = "APPROVED", True, now, approver, "Bulk approved"
                v.save()
    logger.info("Bulk approve", {"projectId": project_id, "featureId": feature_id, "documentId": document_id, "count": len(cases)})
    return {"approved": len(cases)}
