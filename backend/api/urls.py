"""Every endpoint of the API (same paths as the Express version; see docs/api-contract.md)."""
from django.urls import path

from .views import automation, basic, documents, pipeline, test_cases

P = "projects/<str:project_id>"

urlpatterns = [
    path("health", basic.health),
    path("llm/models", basic.llm_models),
    # projects and features
    path("projects", basic.projects),
    path(f"{P}", basic.project_detail),
    path(f"{P}/features", basic.project_features),
    path("features/<str:feature_id>", basic.feature_detail),
    # automation (stages 01, 02, 04, 05)
    path(f"{P}/automation/registry", automation.registry),
    path(f"{P}/automation/registry/screens", automation.registry_screen),
    path(f"{P}/automation/discovery-output", automation.engine_pages),
    path(f"{P}/automation/remap", automation.remap),
    path(f"{P}/automation/test-files", automation.test_files),
    path(f"{P}/automation/connection", automation.connection),
    path(f"{P}/automation/scripts", automation.scripts),
    path(f"{P}/automation/spec", automation.spec),
    path(f"{P}/automation/readiness", automation.readiness),
    path(f"{P}/automation/pipeline-output", automation.pipeline_output),
    path(f"{P}/automation/runs", automation.runs),
    path(f"{P}/automation/runs/<str:run_id>", automation.run_detail),
    path(f"{P}/automation/runs/<str:run_id>/cancel", automation.run_cancel),
    path(f"{P}/automation/runs/<str:run_id>/report", automation.run_report),
    path(f"{P}/automation/runs/<str:run_id>/artifact", automation.run_artifact),
    path(f"{P}/automation/discover", automation.discover),
    path(f"{P}/automation/discover/runs", automation.discover_runs),
    # pipeline (orchestrator + runtime agents)
    path("pipeline/agents", pipeline.agents),
    path(f"{P}/pipeline/runs", pipeline.runs),
    path(f"{P}/pipeline/runs/batch", pipeline.batch),
    path(f"{P}/pipeline/runs/<str:run_id>", pipeline.run_detail),
    path(f"{P}/pipeline/runs/<str:run_id>/resume", pipeline.resume),
    path(f"{P}/pipeline/runs/<str:run_id>/retry", pipeline.resume),
    path(f"{P}/pipeline/runs/<str:run_id>/approve", pipeline.approve),
    path(f"{P}/pipeline/runs/<str:run_id>/cancel", pipeline.cancel),
    # documents (stage 03 ingest + generation)
    path("documents/upload", documents.upload),
    path("documents", documents.documents),
    path("documents/<str:document_id>", documents.document_detail),
    path("documents/<str:document_id>/artifacts", documents.document_artifacts),
    path("documents/<str:document_id>/generate", documents.document_generate),
    path("documents/<str:document_id>/analyze-pipeline", documents.document_analyze),
    path("documents/<str:document_id>/test-cases", documents.document_test_cases),
    # test cases (stage 03 review + export)
    path("test-cases", test_cases.list_cases),
    path("test-cases/traceability", test_cases.traceability),
    path("test-cases/coverage-matrix", test_cases.coverage_matrix),
    path("test-cases/conflicts", test_cases.conflicts),
    path("test-cases/conflicts/resolve", test_cases.conflict_resolve),
    path("test-cases/export/step4", test_cases.export_step4),
    path("test-cases/export/contract", test_cases.export_contract),
    path("test-cases/bulk-approve", test_cases.bulk_approve),
    path("test-cases/<str:case_id>", test_cases.case_detail),
    path("test-cases/<str:case_id>/status", test_cases.case_status),
    path("test-cases/<str:case_id>/regenerate", test_cases.regenerate),
]
