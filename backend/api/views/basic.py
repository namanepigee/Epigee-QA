"""Health, LLM models, projects and features."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Optional

import httpx
from django.db import connection, transaction
from django.db.models import Count, Q
from pydantic import BaseModel, Field, field_validator
from rest_framework.decorators import api_view
from rest_framework.response import Response

from shared.config import env
from shared.db.models import AnalysisJob, Feature, Project, TestCase, UploadedDocument
from shared.db.serialize import iso, row
from shared.utils.document_view import sanitize_document, without_raw_content
from shared.utils.errors import ConflictError, NotFoundError

from ..http import body_of, ok, parse

# replaced and archived test cases are history: counts on screens show the live set
LIVE_EXCLUDED = ["DEPRECATED", "ARCHIVED"]

STARTED = time.monotonic()
EMPTY_STATUS_COUNTS = {"DRAFT": 0, "REVIEWED": 0, "APPROVED": 0, "DEPRECATED": 0, "ARCHIVED": 0}


def database_ok() -> bool:
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
        return True
    except Exception:  # noqa: BLE001
        return False


@api_view(["GET"])
def health(request):
    db = database_ok()
    body = {"status": "ok", "timestamp": iso(datetime.now(timezone.utc)),
            "uptimeSeconds": int(time.monotonic() - STARTED), "service": "epigee-api", "environment": env.NODE_ENV,
            "database": "connected" if db else "disconnected", "version": "1.0.0"}
    return Response(body, status=200 if db else 503)


@api_view(["GET"])
def llm_models(request):
    """Which Gemini models this API key can use (the key itself is never returned)."""
    if not env.GEMINI_API_KEY:
        return Response({"success": False, "error": "GEMINI_API_KEY is not set in backend/.env"}, status=400)
    r = httpx.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200", headers={"x-goog-api-key": env.GEMINI_API_KEY}, timeout=30)
    body = r.json() if r.content else {}
    if r.status_code >= 400:
        return Response({"success": False, "error": body.get("error") or f"Google returned {r.status_code}"}, status=502)
    models = [{"model": m["name"].removeprefix("models/"), "outputTokenLimit": m.get("outputTokenLimit")}
              for m in body.get("models", []) if "generateContent" in (m.get("supportedGenerationMethods") or [])]
    return Response({"success": True, "current": env.GEMINI_MODEL, "models": models})


# ---------------------------------------------------------------- projects

class CreateProject(BaseModel):
    name: str = Field(min_length=2, description="Project name must have at least 2 characters")
    description: Optional[str] = None


def status_counts(qs, keys=("DRAFT", "REVIEWED", "APPROVED", "DEPRECATED")) -> dict[str, int]:
    counts = {k: 0 for k in keys}
    for g in qs.values("status").annotate(n=Count("id")):
        counts[g["status"]] = g["n"]
    return counts


@api_view(["GET", "POST"])
def projects(request):
    if request.method == "POST":
        data = parse(CreateProject, body_of(request))
        p = Project.objects.create(name=data.name, description=data.description or None)
        return ok(row(p), status=201)
    out = []
    qs = Project.objects.order_by("-created_at").annotate(
        n_docs=Count("documents", distinct=True), n_cases=Count("test_cases", filter=~Q(test_cases__status__in=LIVE_EXCLUDED), distinct=True), n_features=Count("features", distinct=True))
    for p in qs:
        out.append({**row(p), "_count": {"documents": p.n_docs, "testCases": p.n_cases, "features": p.n_features}})
    return ok(out)


@api_view(["GET", "DELETE"])
def project_detail(request, project_id: str):
    project = Project.objects.filter(id=project_id).first()
    if request.method == "DELETE":
        if not project:
            raise NotFoundError(f"Project '{project_id}'")
        project.delete()  # features, BRD versions and test cases go with it (cascade)
        return ok({"id": project_id})
    if not project:
        return Response({"success": False, "error": {"code": "NOT_FOUND", "message": f"Project '{project_id}' not found"}}, status=404)
    docs = UploadedDocument.objects.filter(project=project).order_by("-created_at").annotate(n_req=Count("requirements"))
    jobs = AnalysisJob.objects.filter(project=project).order_by("-created_at")[:10]
    data = {
        **row(project),
        "documents": [sanitize_document(without_raw_content({**row(d), "_count": {"requirements": d.n_req}})) for d in docs],
        "analysisJobs": [row(j) for j in jobs],
        "_count": {"documents": UploadedDocument.objects.filter(project=project).count(), "testCases": TestCase.objects.filter(project=project).exclude(status__in=LIVE_EXCLUDED).count()},
        "statusCounts": status_counts(TestCase.objects.filter(project=project)),
    }
    return ok(data)


# ---------------------------------------------------------------- features

class CreateFeature(BaseModel):
    name: str = Field(min_length=2)
    description: Optional[str] = None

    @field_validator("name", "description", mode="before")
    @classmethod
    def _trim(cls, v):
        return v.strip() if isinstance(v, str) else v


class UpdateFeature(CreateFeature):
    name: Optional[str] = Field(default=None, min_length=2)  # type: ignore[assignment]


def _feature_counts(feature_ids: list[str]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for g in TestCase.objects.filter(feature_id__in=feature_ids).values("feature_id", "status").annotate(n=Count("id")):
        out.setdefault(g["feature_id"], dict(EMPTY_STATUS_COUNTS))[g["status"]] = g["n"]
    return out


def _public_version(d: UploadedDocument, n_req: int) -> dict:
    """Only the "what changed" summary of each version, never the raw metadata (schema text, screenshots)."""
    meta = d.metadata if isinstance(d.metadata, dict) else {}
    return {"id": d.id, "versionNumber": d.version_number, "title": d.title, "filename": d.filename, "changeNote": d.change_note,
            "processingStatus": d.processing_status, "createdAt": iso(d.created_at), "_count": {"requirements": n_req},
            "changeSummary": meta.get("changeSummary")}


@api_view(["GET", "POST"])
def project_features(request, project_id: str):
    if request.method == "POST":
        data = parse(CreateFeature, body_of(request))
        if not Project.objects.filter(id=project_id).exists():
            raise NotFoundError(f"Project '{project_id}'")
        if Feature.objects.filter(project_id=project_id, name=data.name).exists():
            raise ConflictError(f"Feature '{data.name}' already exists in this project.")
        f = Feature.objects.create(project_id=project_id, name=data.name, description=data.description or None)
        return ok(row(f), status=201)
    if not Project.objects.filter(id=project_id).exists():
        raise NotFoundError(f"Project '{project_id}'")
    features = list(Feature.objects.filter(project_id=project_id).order_by("created_at"))
    counts = _feature_counts([f.id for f in features])
    out = []
    for f in features:
        docs = list(UploadedDocument.objects.filter(feature=f).order_by("-version_number").annotate(n_req=Count("requirements")).defer("raw_content"))
        versions = [_public_version(d, d.n_req) for d in docs]
        out.append({**row(f), "_count": {"documents": len(docs), "testCases": TestCase.objects.filter(feature=f).exclude(status__in=LIVE_EXCLUDED).count()},
                    "latestVersion": versions[0] if versions else None, "versions": versions,
                    "statusCounts": counts.get(f.id, dict(EMPTY_STATUS_COUNTS))})
    return ok(out)


@api_view(["GET", "PATCH", "DELETE"])
def feature_detail(request, feature_id: str):
    feature = Feature.objects.select_related("project").filter(id=feature_id).first()
    if not feature:
        raise NotFoundError(f"Feature '{feature_id}'")
    if request.method == "GET":
        docs = UploadedDocument.objects.filter(feature=feature).order_by("-version_number").annotate(n_req=Count("requirements"))
        return ok({**row(feature), "project": {"id": feature.project.id, "name": feature.project.name},
                   "documents": [sanitize_document(without_raw_content({**row(d), "_count": {"requirements": d.n_req}})) for d in docs],
                   "statusCounts": _feature_counts([feature.id]).get(feature.id, dict(EMPTY_STATUS_COUNTS)),
                   "totalTestCases": TestCase.objects.filter(feature=feature).count()})
    if request.method == "PATCH":
        data = parse(UpdateFeature, body_of(request))
        if data.name and data.name != feature.name and Feature.objects.filter(project_id=feature.project_id, name=data.name).exists():
            raise ConflictError(f"Feature '{data.name}' already exists in this project.")
        if data.name:
            feature.name = data.name
        if "description" in data.model_fields_set:
            feature.description = data.description or None
        feature.save()
        return ok(row(feature))
    # DELETE: the feature with all its BRD versions and test cases. Test cases point at a feature loosely (SET NULL),
    # so they are deleted explicitly; otherwise they would stay behind and keep their codes taken in the project.
    with transaction.atomic():
        _, per_model = TestCase.objects.filter(feature=feature).delete()
        feature.delete()
    return ok({"id": feature_id, "deletedTestCases": per_model.get(TestCase._meta.label, 0)})


__all__ = ["health", "llm_models", "projects", "project_detail", "project_features", "feature_detail"]
