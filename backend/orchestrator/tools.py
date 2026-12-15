"""
The TOOLS of the runtime agents: thin adapters over the stage public APIs (no logic of their own).
Tests replace this object with fakes, so the orchestrator is tested without a database, AI or browser.
"""
from __future__ import annotations

from typing import Any, Optional

from qa_engine import s02_locator_registry as s02
from qa_engine import s03_test_generation as s03
from qa_engine import s04_script_generation as s04
from qa_engine import s05_test_execution as s05
from shared.db.models import Feature, Project, UploadedDocument
from shared.utils.errors import NotFoundError, ValidationError


class RealTools:
    def resolve_context(self, project_id: str, feature_id: Optional[str], document_id: str) -> dict[str, Any]:
        project = Project.objects.filter(id=project_id).only("name").first()
        if not project:
            raise NotFoundError(f"Project '{project_id}'")
        doc = UploadedDocument.objects.filter(id=document_id).only("project_id", "feature_id").first()
        if not doc or doc.project_id != project_id:
            raise NotFoundError(f"Document '{document_id}' in this project")
        if feature_id and doc.feature_id and doc.feature_id != feature_id:
            raise ValidationError("This document belongs to a different feature.")
        fid = feature_id or doc.feature_id
        if not fid:
            raise ValidationError("The pipeline runs for a feature (its own application URL, login and document). Upload the document under a feature.")
        feature = Feature.objects.filter(id=fid).only("name", "project_id").first()
        if not feature or feature.project_id != project_id:
            raise NotFoundError(f"Feature '{fid}'")
        return {"projectName": project.name, "featureId": fid, "featureName": feature.name}

    # ---- locators (stage 02, and stage 01 through stage 02)
    def locators_load(self, feature_id: str) -> Optional[dict[str, Any]]:
        r = s02.load_registry(feature_id)
        return {"source": r.source, "screens": len(r.screens), "elements": sum(len(s.elements) for s in r.screens),
                "appScreens": sum(1 for s in r.screens if s.pageType != "authentication")} if r else None

    def locators_connection(self, feature_id: str) -> dict[str, Any]:
        c = s02.get_connection(feature_id)
        reg = s02.load_registry(feature_id)
        return {"baseUrl": s02.origin_of(c.get("baseUrl") or (reg.application.baseUrl if reg else "") or ""),
                "registryBaseUrl": s02.origin_of(reg.application.baseUrl) if reg and reg.application.baseUrl else "",
                "hasLogin": s02.load_login_secret(feature_id) is not None}

    def locators_discover(self, feature_id: str) -> dict[str, Any]:
        return s02.discover_application(feature_id)

    # ---- test cases (stage 03)
    def test_cases_generate(self, document_id: str) -> dict[str, Any]:
        return s03.generate_test_cases(document_id, {"mode": "auto"})

    def test_cases_count(self, scope: dict[str, Any]) -> dict[str, int]:
        return s03.count_cases(scope.get("projectId"), scope.get("featureId"), scope.get("documentId"))

    def test_cases_approve(self, scope: dict[str, Any]) -> dict[str, int]:
        return s03.approve_cases(scope.get("projectId"), scope.get("featureId"), scope.get("documentId"), scope.get("reviewer"))

    # ---- scripts (stage 04)
    def scripts_build(self, project: dict[str, str], feature_id: Optional[str], quick: bool) -> dict[str, Any]:
        return s04.build_spec(project, feature_id, quick)

    def test_cases_repair(self, project_id: str, feature_id: Optional[str]) -> dict[str, Any]:
        return s03.repair_cases(project_id, feature_id)

    # ---- execution (stage 05)
    def execution_start(self, project: dict[str, str], feature_id: Optional[str]) -> dict[str, Any]:
        return s05.start_test_run(project, feature_id)

    def execution_get(self, project_id: str, run_id: str) -> Optional[dict[str, Any]]:
        try:
            return s05.get_project_run(project_id, run_id)
        except Exception:  # noqa: BLE001
            return None

    def execution_cancel(self, project_id: str, run_id: str) -> None:
        s05.cancel_project_run(project_id, run_id)
