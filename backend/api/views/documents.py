"""/api/documents: upload (BRD + optional DB schema and screenshots), list, detail, artifacts, generate, analysis."""
from __future__ import annotations

from typing import Optional

from django.db.models import Count, Prefetch
from rest_framework.decorators import api_view

from qa_engine.s03_test_generation import UploadedFile, attach_artifacts, generate_test_cases, ingest_document, run_analysis_pipeline
from shared.config import env
from shared.db.models import Requirement, TestCase, TestCaseRequirementMapping, UploadedDocument
from shared.db.serialize import row
from shared.utils.document_view import sanitize_document, without_raw_content
from shared.utils.errors import NotFoundError, ValidationError

from ..http import body_of, ok
from ..serializers import case_full, with_case_relations


def _files(request, field: str, max_count: int) -> list[UploadedFile]:
    items = request.FILES.getlist(field)
    if len(items) > max_count:
        raise ValidationError("Upload failed: Unexpected field")
    limit = env.MAX_UPLOAD_MB * 1024 * 1024
    out = []
    for f in items:
        if f.size > limit:
            raise ValidationError(f"File size exceeds maximum allowed upload limit of {env.MAX_UPLOAD_MB} MB.")
        out.append(UploadedFile(data=f.read(), name=f.name, content_type=f.content_type or "application/octet-stream", size=f.size))
    return out


def _fields(request) -> dict:
    data = request.data
    if hasattr(data, "dict"):
        return data.dict()
    return dict(data) if isinstance(data, dict) else {}


def _one(files: list[UploadedFile]) -> Optional[UploadedFile]:
    return files[0] if files else None


@api_view(["POST"])
def upload(request):
    """Multipart upload & text extraction with optional DB schema & screen designs.
    Documents: "brdFile" and/or "manualFile" (at least one; both = one combined document), or the older single "file" + sourceType."""
    brd, manual, legacy = _one(_files(request, "brdFile", 1)), _one(_files(request, "manualFile", 1)), _one(_files(request, "file", 1))
    fields = _fields(request)
    if brd or manual:
        main, second = (brd, manual) if brd else (manual, None)
        fields = {**fields, "sourceType": "BRD" if brd else "USER_MANUAL"}
    elif legacy:
        main, second = legacy, None
    else:
        raise ValidationError("Upload a BRD, a user manual, or both. Fields \"brdFile\" / \"manualFile\".")
    document, extraction, duplicate_of = ingest_document(
        file=main, fields=fields, db_schema_file=_one(_files(request, "dbSchemaFile", 1)), screen_files=_files(request, "screenFiles", 10),
        manual_file=second)
    doc = {**row(document), "project": {"id": document.project.id, "name": document.project.name},
           "feature": {"id": document.feature.id, "name": document.feature.name} if document.feature else None}
    return ok({
        "document": sanitize_document(doc),
        "extraction": {"duplicateOfVersion": duplicate_of, "pageCount": extraction.page_count, "wordCount": extraction.word_count,
                       "characterCount": extraction.character_count, "format": extraction.format, "pages": extraction.pages,
                       "sections": extraction.sections, "preview": extraction.text[:3000], "fullTextLength": len(extraction.text)},
    }, status=201, message="Document uploaded and text extracted successfully")


@api_view(["GET"])
def documents(request):
    qs = UploadedDocument.objects.select_related("project").annotate(n_req=Count("requirements")).defer("raw_content")
    if request.query_params.get("projectId"):
        qs = qs.filter(project_id=request.query_params["projectId"])
    if request.query_params.get("featureId"):
        qs = qs.filter(feature_id=request.query_params["featureId"])
    qs = qs.order_by("feature_id", "-version_number")
    return ok([sanitize_document(without_raw_content({**row(d), "project": {"id": d.project.id, "name": d.project.name},
                                                       "_count": {"requirements": d.n_req}})) for d in qs])


@api_view(["GET"])
def document_detail(request, document_id: str):
    d = (UploadedDocument.objects.select_related("project").filter(id=document_id)
         .prefetch_related(Prefetch("requirements", queryset=Requirement.objects.prefetch_related(
             Prefetch("test_case_mappings", queryset=TestCaseRequirementMapping.objects.select_related("test_case"))))).first())
    if not d:
        raise NotFoundError(f"Document '{document_id}'")
    reqs = [{**row(r), "testCaseMappings": [{**row(m), "testCase": row(m.test_case)} for m in r.test_case_mappings.all()]} for r in d.requirements.all()]
    return ok(sanitize_document({**row(d), "project": {"id": d.project.id, "name": d.project.name}, "requirements": reqs}))


@api_view(["POST"])
def document_artifacts(request, document_id: str):
    updated = attach_artifacts(document_id, fields=_fields(request), db_schema_file=_one(_files(request, "dbSchemaFile", 1)),
                               screen_files=_files(request, "screenFiles", 10))
    return ok(sanitize_document(without_raw_content(row(updated))), message="Document artifacts attached successfully")


@api_view(["POST"])
def document_generate(request, document_id: str):
    """Generate test cases (full, or only what changed since the previous version)."""
    b = body_of(request)
    result = generate_test_cases(document_id, {"mode": b.get("mode"), "dbSchema": b.get("dbSchema"), "dbSchemaFilename": b.get("dbSchemaFilename"),
                                               "screenDesigns": b.get("screenDesigns")})
    return ok(result, message="AI analysis and test case generation completed successfully")


@api_view(["POST"])
def document_analyze(request, document_id: str):
    """Rigorous 5-stage BRD analysis pipeline."""
    b = body_of(request)
    result = run_analysis_pipeline(document_id, {"dbSchema": b.get("dbSchema"), "dbSchemaFilename": b.get("dbSchemaFilename"),
                                                 "screenDesigns": b.get("screenDesigns")})
    return ok(result, message="Rigorous BRD-to-QA Analysis Pipeline completed successfully")


@api_view(["GET"])
def document_test_cases(request, document_id: str):
    d = UploadedDocument.objects.filter(id=document_id).only("project_id").first()
    if not d:
        raise NotFoundError(f"Document '{document_id}'")
    qs = with_case_relations(TestCase.objects.filter(project_id=d.project_id).order_by("-created_at"))
    return ok([case_full(tc) for tc in qs])
