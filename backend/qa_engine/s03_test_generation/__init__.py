"""
PUBLIC API of stage 03, test generation: BRD / user manual + DB schema + screenshots (+ the locator file, if one exists)
-> LLM -> validated, traceable test cases; plus review (count / approve) and export.
THE ONLY STAGE THAT CALLS AN AI MODEL. Works without a locator file: steps then stay unmapped until scripts are built.
Development agent: test-generation-dev. Runtime agents: Test-case agent and Review agent (orchestrator/agents/).
"""
from __future__ import annotations

from typing import Any, Optional

from shared.db.models import UploadedDocument
from shared.utils.errors import NotFoundError, ValidationError

from .ingest import UploadedFile, attach_artifacts, ingest_document  # noqa: F401
from .llm.factory import LLMProviderFactory  # noqa: F401
from .conflicts import backfill_sources, list_conflicts, resolve_conflict  # noqa: F401
from .generation.sources import conflict_ids_from_tags, sources_from_tags  # noqa: F401
from .pipeline.stages import evaluate_coverage, synthesize_for_requirements  # noqa: F401
from .reports.coverage_matrix import build_coverage_matrix  # noqa: F401
from .reports.step4_package import build_step4_package, package_sheets  # noqa: F401
from .repair import repair_cases  # noqa: F401
from .review import approve_cases, count_cases  # noqa: F401


def generate_test_cases(document_id: str, options: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """BRD version -> (LLM generation, parse, normalise, validate, map steps to locators, save).
    options: { mode: 'auto' | 'full', dbSchema, dbSchemaFilename, screenDesigns }."""
    from .generation.ai_generation import AIGenerationService

    options = dict(options or {})
    options["mode"] = "full" if options.get("mode") == "full" else "auto"
    return AIGenerationService().generate_smart(document_id, options)


def run_analysis_pipeline(document_id: str, overrides: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """The alternative rigorous 5-stage BRD analysis (requirements, quality, scenarios, de-duplication, coverage)."""
    from .pipeline.brd_analysis import BRDAnalysisPipelineService

    overrides = overrides or {}
    document = UploadedDocument.objects.filter(id=document_id).first()
    if not document:
        raise NotFoundError(f"Document '{document_id}'")
    if not document.raw_content or not document.raw_content.strip():
        raise ValidationError(f"Document '{document.title}' has no readable text content. Cannot run analysis pipeline.")
    meta = document.metadata if isinstance(document.metadata, dict) else {}
    stored = meta.get("screenDesigns")
    return BRDAnalysisPipelineService().execute(
        project_id=document.project_id, document_id=document.id, document_title=document.title, document_content=document.raw_content,
        db_schema=overrides.get("dbSchema") if overrides.get("dbSchema") is not None else meta.get("dbSchema"),
        db_schema_filename=overrides.get("dbSchemaFilename") if overrides.get("dbSchemaFilename") is not None else meta.get("dbSchemaFilename"),
        screen_designs=stored if isinstance(stored, list) and stored else overrides.get("screenDesigns"),
        save_to_database=True,
    )
