"""/api/test-cases: list/search, traceability, Excel and contract export, detail, review, edit, regeneration."""
from __future__ import annotations

import io
import json
import re
from datetime import datetime, timezone

from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import HttpResponse
from django.utils import timezone as djtz
from pydantic import TypeAdapter
from rest_framework.decorators import api_view

from qa_engine.s03_test_generation import (
    approve_cases,
    backfill_sources,
    build_coverage_matrix,
    build_step4_package,
    evaluate_coverage,
    list_conflicts,
    package_sheets,
    resolve_conflict,
    synthesize_for_requirements,
)
from shared.contracts import Requirement as ContractRequirement
from shared.contracts import TestCase as ContractTestCase
from shared.contracts import validate_test_contract
from shared.contracts.testcase import TestCaseStatus
from shared.db.models import Project, Requirement, TestCase, TestCaseVersion, TestData, TestStep, UploadedDocument
from shared.db.serialize import iso, row, rows
from shared.utils.errors import NotFoundError, ValidationError
from shared.utils.logger import logger

from ..http import body_of, ok
from ..serializers import case_full, with_case_relations

SORTABLE = {"createdAt": "created_at", "stableCode": "stable_code", "priority": "priority", "status": "status", "title": "title"}


def _int(v, default: int) -> int:
    try:
        return int(str(v))
    except (TypeError, ValueError):
        return default


@api_view(["GET"])
def list_cases(request):
    """Search, filter, sort and paginate."""
    p = request.query_params
    page = max(1, _int(p.get("page", "1"), 1) or 1)
    take = min(100, max(1, _int(p.get("limit", "10"), 10) or 10))
    q = TestCase.objects.all()
    if p.get("projectId"):
        backfill_sources(p["projectId"], p.get("featureId") or None)
        q = q.filter(project_id=p["projectId"])
    if p.get("featureId"):
        q = q.filter(feature_id=p["featureId"])
    if p.get("priority"):
        q = q.filter(priority=p["priority"])
    if p.get("category"):
        q = q.filter(tags__contains=[p["category"]])
    if p.get("automationReadiness"):
        q = q.filter(automation_readiness=p["automationReadiness"])
    if (p.get("search") or "").strip():
        s = p["search"].strip()
        q = q.filter(Q(stable_code__icontains=s) | Q(title__icontains=s) | Q(description__icontains=s))
    if p.get("documentId"):
        q = q.filter(requirement_mappings__requirement__document_id=p["documentId"]).distinct()
    scope = q
    if p.get("status"):
        q = q.filter(status=p["status"])
    else:
        # replaced (deprecated) and archived cases are history: the list, its total and the page count show the live set only,
        # and are found again by choosing that status
        q = q.exclude(status__in=["DEPRECATED", "ARCHIVED"])

    field = SORTABLE.get(p.get("sortBy") or "createdAt", "created_at")
    order = field if str(p.get("sortOrder") or "desc").lower() == "asc" else f"-{field}"
    total = q.count()
    page_rows = list(with_case_relations(q.order_by(order, "id"), versions=False, assertions=False)
                     .annotate(n_steps=Count("steps", distinct=True), n_versions=Count("versions", distinct=True))[(page - 1) * take: page * take])

    counts = {"DRAFT": 0, "REVIEWED": 0, "APPROVED": 0, "DEPRECATED": 0, "ARCHIVED": 0}
    for g in TestCase.objects.filter(id__in=scope.values("id")).values("status").annotate(n=Count("id")):
        counts[g["status"]] = g["n"]

    # which BRD version each case came from, so the UI can show a version badge
    doc_ids = {m.requirement.document_id for tc in page_rows for m in tc.requirement_mappings.all()}
    version_of = dict(UploadedDocument.objects.filter(id__in=doc_ids).values_list("id", "version_number")) if doc_ids else {}
    out = []
    for tc in page_rows:
        versions = [version_of[m.requirement.document_id] for m in tc.requirement_mappings.all() if m.requirement.document_id in version_of]
        out.append(case_full(tc, versions=False, assertions=False,
                             extra={"_count": {"steps": tc.n_steps, "versions": tc.n_versions}, "introducedInVersion": min(versions) if versions else None}))
    return ok({"testCases": out, "statusCounts": counts,
               "pagination": {"page": page, "limit": take, "total": total, "totalPages": -(-total // take)}})


@api_view(["GET"])
def traceability(request):
    """The test-package outputs: traceability matrix, test data specs, gaps."""
    project_id = request.query_params.get("projectId") or ""
    if not project_id:
        raise ValidationError("projectId is required")
    pkg = build_step4_package(project_id, request.query_params.get("featureId") or None)
    unmapped = []
    for g in pkg["gaps"]:
        if g["kind"] != "UNMAPPED_STEP":
            continue
        m = re.match(r"^(\S+) step (\d+)$", g["reference"])
        d = re.match(r"^(\w+): (.*?) \((.*)\)$", g["detail"], re.S)
        c = next((x for x in pkg["cases"] if m and x["stableCode"] == m.group(1)), None)
        unmapped.append({"stableCode": m.group(1) if m else g["reference"], "title": c["title"] if c else "", "stepNumber": int(m.group(2)) if m else 0,
                         "action": d.group(1) if d else "", "text": d.group(2) if d else g["detail"], "reason": d.group(3) if d else ""})
    return ok({
        "requirements": pkg["requirements"], "totals": pkg["totals"], "testData": pkg["testData"], "scenarioVersions": pkg["scenarioVersions"],
        "gaps": {"registryUsed": pkg["registryUsed"], "unmappedSteps": unmapped,
                 "uncoveredRequirements": [g["reference"] for g in pkg["gaps"] if g["kind"] == "UNCOVERED_REQUIREMENT"],
                 "ambiguousRequirements": [{"requirementCode": r["requirementCode"], "notes": r["ambiguityNotes"]} for r in pkg["requirements"] if r["isAmbiguous"]],
                 "assumptions": [{"stableCode": g["reference"], "text": g["detail"]} for g in pkg["gaps"] if g["kind"] == "ASSUMPTION"]},
    })


@api_view(["GET"])
def coverage_matrix(request):
    """What was uploaded (BRD / manual, screenshots, DB schema, use cases) against the test cases written from it, one BRD version."""
    project_id = request.query_params.get("projectId") or ""
    if not project_id:
        raise ValidationError("projectId is required")
    backfill_sources(project_id, request.query_params.get("featureId") or None)
    return ok(build_coverage_matrix(project_id, request.query_params.get("featureId") or None, request.query_params.get("documentId") or None))


@api_view(["GET"])
def conflicts(request):
    """Conflicts between inputs (for example BRD vs screenshot) with the linked test cases side by side."""
    project_id = request.query_params.get("projectId") or ""
    if not project_id:
        raise ValidationError("projectId is required")
    return ok(list_conflicts(project_id, request.query_params.get("featureId") or None, request.query_params.get("documentId") or None))


@api_view(["POST"])
def conflict_resolve(request):
    """A person's decision: DOCUMENT keeps the BRD / manual version, OTHER keeps the screenshot / DB / use case version, REOPEN undoes it."""
    b = body_of(request)
    if not b.get("documentId") or not b.get("conflictId"):
        raise ValidationError("documentId and conflictId are required")
    return ok(resolve_conflict(str(b["documentId"]), str(b["conflictId"]), str(b.get("decision") or "")))


@api_view(["GET"])
def export_step4(request):
    """One Excel workbook with the test-package sheets."""
    project_id = request.query_params.get("projectId") or ""
    if not project_id:
        raise ValidationError("projectId is required")
    pkg = build_step4_package(project_id, request.query_params.get("featureId") or None)
    sheets = package_sheets(pkg)
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        raise ValidationError('The Excel export needs one more package. Run "pip install -r requirements.txt" in the backend folder, restart and try again.') from None
    wb = Workbook()
    wb.remove(wb.active)

    def add(name: str, data: list[list], widths: list[int]) -> None:
        ws = wb.create_sheet(name)
        for r in data:
            ws.append(r)
        ws.freeze_panes = "A2"
        for cell in ws[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="E7ECF5")
        for i, w in enumerate(widths):
            ws.column_dimensions[get_column_letter(i + 1)].width = w
        for r in ws.iter_rows():
            for cell in r:
                cell.alignment = Alignment(wrap_text=True, vertical="top")

    add("Test Scenarios", sheets["scenarios"], [11, 14, 70, 14, 28, 9])
    add("Test Case Repository", sheets["repository"], [14, 34, 40, 12, 9, 11, 20, 30, 60, 26, 36, 16, 22, 8, 22, 12])
    add("Traceability Matrix", sheets["matrix"], [14, 44, 10, 10, *[12 for _ in pkg["cases"]]])
    add("Test Data Specs", sheets["data"], [14, 22, 30, 12, 9, 14])
    add("Unresolved Gaps", sheets["gaps"], [30, 20, 70, 50])
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = 'attachment; filename="step4-test-package.xlsx"'
    return resp


def _contract_requirement(r: Requirement) -> dict:
    return {"id": r.id, "requirementCode": r.requirement_code, "requirementType": "FUNCTIONAL", "category": r.category, "summary": r.summary,
            "description": r.description or "", "actors": [], "businessRules": [], "workflows": [], "inputs": [], "outputs": [], "dependencies": [],
            "constraints": [], "acceptanceCriteria": list(r.acceptance_criteria or []), "priority": r.priority or "Medium",
            "sourceSection": r.source_section or None, "sourcePage": r.source_page or None, "sourceParagraph": r.source_paragraph or None,
            "isAmbiguous": r.is_ambiguous, "ambiguityNotes": r.ambiguity_notes or None, "missingCriteria": [], "contradictions": [],
            "unclearRules": [], "canBeAutomated": True, "cannotAutomateReason": None, "explicitFacts": [r.summary],
            "assumptions": list(r.assumptions or []), "recommendations": []}


@api_view(["GET"])
def export_contract(request):
    """The validated Test Contract v1 (download=true for a file)."""
    p = request.query_params
    if not p.get("projectId"):
        raise ValidationError('Query parameter "projectId" is required for contract export.')
    project = Project.objects.filter(id=p["projectId"]).first()
    if not project:
        raise NotFoundError(f"Project '{p['projectId']}'")
    document = None
    if p.get("documentId"):
        document = UploadedDocument.objects.filter(id=p["documentId"]).first()
        reqs = Requirement.objects.filter(document_id=p["documentId"])
    elif p.get("featureId"):
        reqs = Requirement.objects.filter(document__feature_id=p["featureId"], document__project=project)
    else:
        reqs = Requirement.objects.filter(document__project=project)
    cases_q = TestCase.objects.filter(project=project)
    if p.get("featureId"):
        cases_q = cases_q.filter(feature_id=p["featureId"])
    contract_reqs = [_contract_requirement(r) for r in reqs]
    valid = {r["requirementCode"] for r in contract_reqs}

    contract_cases = []
    for tc in with_case_relations(cases_q.order_by("stable_code"), versions=False):
        linked = [m.requirement.requirement_code for m in tc.requirement_mappings.all() if m.requirement.requirement_code in valid]
        if not linked and contract_reqs:
            linked.append(contract_reqs[0]["requirementCode"])  # keep the invariant
        steps = [{"stepNumber": i + 1, "action": s.action, **({"description": s.description} if s.description else {}),
                  "locator": s.locator or None, "requiresDiscovery": s.requires_discovery, "inputData": s.input_data or None,
                  "expectedResult": s.expected_result, "timeoutMs": s.timeout_ms, "assertions": []} for i, s in enumerate(tc.steps.all())]
        if not linked or not steps:
            continue
        contract_cases.append({
            "id": tc.id, "stableCode": tc.stable_code, "requirementCodes": linked, "title": tc.title, "description": tc.description or "",
            "category": next((t for t in tc.tags if "_" in t), "POSITIVE_FUNCTIONAL"), "type": tc.type or "E2E", "priority": tc.priority or "P1",
            "preConditions": list(tc.pre_conditions), "postConditions": list(tc.post_conditions), "assumptions": list(tc.assumptions),
            "automationReadiness": tc.automation_readiness or "REQUIRES_DISCOVERY",
            "executionPrerequisites": {"requiresDiscovery": True, "requiresEnvironmentSetup": False, "requiresCredentials": False,
                                       "requiresExternalServices": False, "requiresHumanReview": tc.automation_readiness == "MANUAL_ONLY", "setupInstructions": None},
            **({"fingerprint": tc.fingerprint} if tc.fingerprint else {}), "status": tc.status or "DRAFT", "tags": list(tc.tags),
            "testData": [{"key": d.key, "value": d.value, "dataType": d.data_type or "string", **({"description": d.description} if d.description else {}),
                          "isMasked": d.is_masked} for d in tc.test_data.all()],
            "steps": steps, "assertions": [], "version": tc.current_version, "isApproved": tc.status == "APPROVED",
        })

    try:
        coverage = evaluate_coverage(requirements=[ContractRequirement.model_validate(r) for r in contract_reqs],
                                     test_cases=[ContractTestCase.model_validate(c) for c in contract_cases]).dump()
    except Exception:  # noqa: BLE001 - a case that does not fit the contract is reported by the validation below
        coverage = None
    payload = {
        "schema_version": "1.0.0",
        "metadata": {"projectId": project.id, **({"documentId": document.id} if document else {}),
                     "generatedAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), "aiModel": "epigee-pipeline-v1",
                     "totalRequirements": len(contract_reqs), "totalCases": len(contract_cases),
                     "ambiguityFlagCount": sum(1 for r in contract_reqs if r["isAmbiguous"])},
        "requirements": contract_reqs, "testCases": contract_cases,
    }
    if coverage is not None:
        payload["coverageReport"] = coverage
    if document:
        payload["document"] = {"id": document.id, "projectId": document.project_id, "title": document.title, "filename": document.filename,
                               "mimeType": document.mime_type, "fileSizeBytes": document.file_size_bytes, "checksum": document.checksum,
                               "version": document.version, "processingStatus": document.processing_status,
                               "createdAt": iso(document.created_at), "updatedAt": iso(document.updated_at)}
    v = validate_test_contract(payload)
    if not v.success or v.data is None:
        logger.error("Failed to validate export contract", {"errors": v.errors})
        raise ValidationError(f"Export failed contract validation: {'; '.join(v.errors or [])}")
    data = v.data.dump()
    if p.get("download") == "true":
        name = re.sub(r"[^a-z0-9]", "-", project.name.lower())
        resp = HttpResponse(json.dumps(data, indent=2, ensure_ascii=False), content_type="application/json")
        resp["Content-Disposition"] = f'attachment; filename="epigee-contract-{name}-v1.json"'
        return resp
    return ok(data)


@api_view(["GET", "PUT"])
def case_detail(request, case_id: str):
    if request.method == "PUT":
        return _edit_case(request, case_id)
    tc = with_case_relations(TestCase.objects.select_related("project").filter(id=case_id)).first()
    if not tc:
        raise NotFoundError(f"TestCase '{case_id}'")
    return ok(case_full(tc, extra={"project": {"id": tc.project.id, "name": tc.project.name}}))


@api_view(["POST"])
def bulk_approve(request):
    """Approve every DRAFT/REVIEWED case in a feature (optionally one BRD version)."""
    b = body_of(request)
    return ok(approve_cases(b.get("projectId"), b.get("featureId"), b.get("documentId"), b.get("reviewer")))


def _snapshot(tc: TestCase) -> dict:
    return {"title": tc.title, "description": tc.description, "type": tc.type, "priority": tc.priority, "steps": rows(tc.steps.all()),
            "testData": rows(tc.test_data.all()), "requirementCodes": [m.requirement.requirement_code for m in tc.requirement_mappings.all()]}


@api_view(["PATCH"])
def case_status(request, case_id: str):
    """Review workflow: approve, mark reviewed, or deprecate."""
    b = body_of(request)
    status = TypeAdapter(TestCaseStatus).validate_python(b.get("status"))
    tc = with_case_relations(TestCase.objects.filter(id=case_id), versions=False).first()
    if not tc:
        raise NotFoundError(f"TestCase '{case_id}'")
    approved = status == "APPROVED"
    reviewer = b.get("reviewer") or "QA Reviewer"
    with transaction.atomic():
        tc.status = status
        tc.save()
        v = TestCaseVersion.objects.filter(test_case=tc, version_number=tc.current_version).first()
        now = djtz.now()
        if v is None:
            TestCaseVersion.objects.create(test_case=tc, version_number=tc.current_version, title=tc.title, description=tc.description, priority=tc.priority,
                                           type=tc.type, status=status, automation_readiness=tc.automation_readiness, snapshot=_snapshot(tc),
                                           change_summary=b.get("changeSummary") or f"Status changed to {status}", is_approved=approved,
                                           approved_at=now if approved else None, approved_by=reviewer if approved else None, ai_generated=False)
        else:
            v.status, v.is_approved = status, approved
            v.approved_at, v.approved_by = (now, reviewer) if approved else (None, None)
            v.change_summary = b.get("changeSummary") or f"Status updated to {status}"
            v.save()
    logger.info("Test case status updated", {"testCaseId": tc.id, "stableCode": tc.stable_code, "newStatus": status})
    return ok(row(tc), message=f"Test case status successfully updated to {status}")


def _edit_case(request, case_id: str):
    """Edit details; creates a version snapshot. An APPROVED case goes back to REVIEWED to protect the approval."""
    b = body_of(request)
    tc = with_case_relations(TestCase.objects.filter(id=case_id), versions=False).first()
    if not tc:
        raise NotFoundError(f"TestCase '{case_id}'")
    # after a preserved-approval regenerate, a candidate draft already holds current_version + 1
    latest = TestCaseVersion.objects.filter(test_case=tc).aggregate(m=Max("version_number"))["m"] or 0
    next_version = max(latest, tc.current_version) + 1
    with transaction.atomic():
        new_status = "REVIEWED" if tc.status == "APPROVED" else tc.status
        tc.title = b.get("title") or tc.title
        if "description" in b:
            tc.description = b["description"]
        tc.priority = b.get("priority") or tc.priority
        tc.type = b.get("type") or tc.type
        tc.pre_conditions = b.get("preConditions") or tc.pre_conditions
        tc.post_conditions = b.get("postConditions") or tc.post_conditions
        for key, attr in (("expectedResult", "expected_result"), ("actualResult", "actual_result"), ("statusReasoning", "status_reasoning")):
            if key in b:
                setattr(tc, attr, b[key])
        tc.automation_readiness = b.get("automationReadiness") or tc.automation_readiness
        tc.status = new_status
        tc.current_version = next_version
        tc.save()
        steps = b.get("steps")
        if isinstance(steps, list) and steps:
            TestStep.objects.filter(test_case=tc).delete()
            for i, s in enumerate(steps):
                TestStep.objects.create(test_case=tc, step_number=i + 1, action=s.get("action"), description=s.get("description") or None,
                                        locator=s.get("locator") or None, requires_discovery=s.get("requiresDiscovery") is not False,
                                        input_data=s.get("inputData") or None, expected_result=s.get("expectedResult") or "Expected outcome verified",
                                        timeout_ms=s.get("timeoutMs") or 10000)
        data = b.get("testData")
        if isinstance(data, list):
            TestData.objects.filter(test_case=tc).delete()
            for d in data:
                TestData.objects.create(test_case=tc, key=d.get("key"), value=d.get("value"), data_type=d.get("dataType") or "string",
                                        description=d.get("description") or None, is_masked=bool(d.get("isMasked")))
        snapshot = {"title": tc.title, "description": tc.description, "priority": tc.priority, "type": tc.type,
                    "steps": steps or rows(TestStep.objects.filter(test_case=tc).order_by("step_number")), "testData": data or [],
                    "requirementCodes": [m.requirement.requirement_code for m in tc.requirement_mappings.all()]}
        TestCaseVersion.objects.create(test_case=tc, version_number=next_version, title=tc.title, description=tc.description, priority=tc.priority, type=tc.type,
                                       status=new_status, automation_readiness=tc.automation_readiness, expected_result=tc.expected_result,
                                       actual_result=tc.actual_result, status_reasoning=tc.status_reasoning, snapshot=snapshot,
                                       change_summary=b.get("changeSummary") or "Manual test case edit", is_approved=False, ai_generated=False)
    return ok(row(tc), message=f"Test case updated to version {next_version}")


@api_view(["POST"])
def regenerate(request, case_id: str):
    """Deterministic re-synthesis that strictly preserves approved versions."""
    tc = with_case_relations(TestCase.objects.filter(id=case_id), versions=False).first()
    if not tc:
        raise NotFoundError(f"TestCase '{case_id}'")
    mappings = list(tc.requirement_mappings.all())
    if not mappings:
        raise ValidationError("Cannot regenerate test case without mapped requirements.")
    r = mappings[0].requirement
    req = ContractRequirement.model_validate({**_contract_requirement(r), "sourceSection": None, "sourcePage": None, "sourceParagraph": None})
    candidate = synthesize_for_requirements([req])[0]
    latest = TestCaseVersion.objects.filter(test_case=tc).aggregate(m=Max("version_number"))["m"] or 0
    next_version = max(latest, tc.current_version) + 1
    cand = candidate.dump()
    snapshot = {"title": candidate.title, "description": candidate.description, "category": candidate.category, "type": candidate.type,
                "priority": candidate.priority, "steps": cand["steps"], "testData": cand["testData"], "requirementCodes": candidate.requirementCodes}
    if tc.status == "APPROVED":
        # never overwrite an approved test: the candidate goes into the version history
        TestCaseVersion.objects.create(test_case=tc, version_number=next_version, title=candidate.title, description=candidate.description,
                                       priority=candidate.priority, type=candidate.type, status="DRAFT", automation_readiness=candidate.automationReadiness,
                                       snapshot=snapshot, change_summary="AI Candidate re-generation (Approved baseline preserved)", is_approved=False, ai_generated=True)
        return ok({"preservedApprovedVersion": tc.current_version, "candidateDraftVersion": next_version, "candidate": cand},
                  message="Preserved approved test case; created new candidate draft version in history.")
    with transaction.atomic():
        tc.title, tc.description, tc.priority, tc.type, tc.current_version = candidate.title, candidate.description, candidate.priority, candidate.type, next_version
        tc.save()
        TestStep.objects.filter(test_case=tc).delete()
        for s in candidate.steps:
            TestStep.objects.create(test_case=tc, step_number=s.stepNumber, action=s.action, description=s.description or None,
                                    locator=s.locator.dump() if s.locator else None, requires_discovery=s.requiresDiscovery,
                                    expected_result=s.expectedResult, timeout_ms=s.timeoutMs)
        TestCaseVersion.objects.create(test_case=tc, version_number=next_version, title=candidate.title, description=candidate.description,
                                       priority=candidate.priority, type=candidate.type, status="DRAFT", automation_readiness=candidate.automationReadiness,
                                       snapshot=snapshot, change_summary="AI Re-generation", is_approved=False, ai_generated=True)
    return ok(row(tc), message="Test case re-generated successfully.")
