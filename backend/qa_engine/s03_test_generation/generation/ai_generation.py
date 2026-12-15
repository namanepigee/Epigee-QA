"""
BRD version -> (LLM generation, parse, normalise, validate, map steps to locators, save).
Smart mode: for a later version, only what changed is generated (incremental), unless almost everything changed.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from django.db import transaction
from django.utils import timezone as djtz

from qa_engine.s02_locator_registry import load_registry
from shared.contracts import TestContractV1
from shared.db.models import AnalysisJob, Feature, TestCase, UploadedDocument
from shared.utils.errors import NotFoundError, ValidationError
from shared.utils.logger import logger

from ..llm.factory import LLMProviderFactory
from ..llm.types import GenerateOptions, IncrementalOptions
from ..persistence import (
    find_case,
    link_requirements,
    next_version_number,
    replace_steps,
    replace_test_data,
    upsert_requirement,
    upsert_version,
)
from .incremental import assign_new_codes, compute_brd_diff, sanitize_impacted
from .prompts.source_guidance import normalize_source_type
from shared.db.models import TestCaseVersion


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class AIGenerationService:
    def __init__(self, provider: Any = None):
        self.provider = provider or LLMProviderFactory.get_default()

    # ------------------------------------------------------------------ inputs
    @staticmethod
    def _meta(document: UploadedDocument) -> dict[str, Any]:
        return document.metadata if isinstance(document.metadata, dict) else {}

    def _step_inputs(self, document: UploadedDocument) -> dict[str, Any]:
        """Optional inputs. Each may be missing; generation works with any combination."""
        meta = self._meta(document)
        try:
            registry = load_registry(document.feature_id) if document.feature_id else None
        except Exception:  # noqa: BLE001
            registry = None

        def text(v: Any) -> Optional[str]:
            return v if isinstance(v, str) and v.strip() else None

        return {"registry": registry, "use_cases": text(meta.get("useCases")), "test_data_requirements": text(meta.get("testDataRequirements"))}

    def _artifacts(self, document: UploadedDocument, options: dict[str, Any]) -> dict[str, Any]:
        meta = self._meta(document)
        stored = meta.get("screenDesigns")
        return {
            "db_schema": options.get("dbSchema") if options.get("dbSchema") is not None else meta.get("dbSchema"),
            "db_schema_filename": options.get("dbSchemaFilename") if options.get("dbSchemaFilename") is not None else meta.get("dbSchemaFilename"),
            # stored artifacts carry the image bytes; request-supplied ones only carry names/notes
            "screen_designs": stored if isinstance(stored, list) and stored else options.get("screenDesigns"),
        }

    # ------------------------------------------------------------------ full generation
    def generate_from_document(self, document_id: str, options: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        options = options or {}
        document = UploadedDocument.objects.select_related("project", "feature").filter(id=document_id).first()
        if not document:
            raise NotFoundError(f"Document '{document_id}'")
        if not document.raw_content or not document.raw_content.strip():
            raise ValidationError(f"Document '{document.title}' has no readable text content. Cannot run AI analysis.")

        job = AnalysisJob.objects.create(project_id=document.project_id, document=document, job_type="FULL_EXTRACTION", status="IN_PROGRESS",
                                         started_at=djtz.now(), model_used=self.provider.model_name)
        try:
            result = self.provider.generate_test_cases(GenerateOptions(
                project_id=document.project_id, document_id=document.id, document_title=document.title,
                document_content=document.raw_content, source_type=normalize_source_type(self._meta(document).get("sourceType")),
                feature_name=document.feature.name if document.feature else None, version_number=document.version_number,
                change_note=document.change_note or None, **self._artifacts(document, options), **self._step_inputs(document),
            ))
            earlier = list(TestCase.objects.filter(requirement_mappings__requirement__document_id=document.id, feature_id=document.feature_id)
                           .exclude(status__in=["DEPRECATED", "ARCHIVED"]).distinct()) if document.feature_id else []
            counts = self._persist_contract(document, result.contract)
            self._save_meta(document.id, "scenarios", result.scenarios)
            self._save_conflicts(document.id, result.contract)
            # A full generation replaces the suite this document gave before: cases it no longer produced are retired, so the
            # feature never runs two suites side by side (history is kept: they are marked DEPRECATED, not deleted).
            kept = {tc.stableCode for tc in result.contract.testCases}
            for old in earlier:
                if old.stable_code not in kept:
                    TestCase.objects.filter(id=old.id).update(
                        status="DEPRECATED", updated_at=djtz.now(),
                        status_reasoning="Replaced when the test cases were generated again from the same document.")
            metrics = {"totalRequirementsFound": counts[0], "totalTestCasesGenerated": counts[1],
                       "repairAttempts": result.repair_attempts, "durationMs": result.execution_duration_ms}
            AnalysisJob.objects.filter(id=job.id).update(status="COMPLETED", completed_at=djtz.now(), metrics=metrics, token_usage=result.token_usage)
            return {"jobId": job.id, "documentId": document.id, "requirementsCreated": counts[0], "testCasesGenerated": counts[1], "metrics": metrics}
        except Exception as err:
            AnalysisJob.objects.filter(id=job.id).update(status="FAILED", completed_at=djtz.now(),
                                                          error_information={"message": str(err), "timestamp": _now_iso()})
            raise

    # ------------------------------------------------------------------ smart generation
    def generate_smart(self, document_id: str, options: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """For a later version, compare with the previous one and write cases only for what is new or changed; cases that
        no longer apply are retired or flagged for review. Falls back to full generation for the first version, when the
        BRD changed almost entirely, or when the provider cannot do it."""
        options = options or {}
        document = UploadedDocument.objects.filter(id=document_id).first()
        if not document:
            raise NotFoundError(f"Document '{document_id}'")
        if not document.raw_content or not document.raw_content.strip():
            raise ValidationError(f"Document '{document.title}' has no readable text content. Cannot run AI analysis.")

        def full_run(reason: str, compared: Optional[int] = None) -> dict[str, Any]:
            full = self.generate_from_document(document_id, options)
            q = TestCase.objects.filter(project_id=document.project_id, requirement_mappings__requirement__document_id=document_id)
            if document.feature_id:
                q = q.filter(feature_id=document.feature_id)
            codes = list(dict.fromkeys(q.values_list("stable_code", flat=True)))
            summary = {"mode": "full", **({"comparedWithVersion": compared} if compared is not None else {}), "reason": reason,
                       "newCases": {"count": full["testCasesGenerated"], "codes": codes}, "retired": [], "review": [],
                       "unchangedCases": 0, "generatedAt": _now_iso()}
            self._save_meta(document_id, "changeSummary", summary)
            return {**full, "mode": "full", "summary": summary}

        if options.get("mode") == "full" or not document.feature_id or document.version_number <= 1:
            return full_run("Full regeneration requested." if options.get("mode") == "full" else "First version of this feature.")

        previous = (UploadedDocument.objects.filter(feature_id=document.feature_id, version_number__lt=document.version_number, requirements__isnull=False)
                    .distinct().order_by("-version_number").first())
        existing = list(TestCase.objects.filter(feature_id=document.feature_id).exclude(status__in=["DEPRECATED", "ARCHIVED"]))
        if not previous or not existing:
            return full_run("No earlier version with test cases to compare against.")

        diff = compute_brd_diff(previous.raw_content, document.raw_content)

        def sample(lines: list[str]) -> list[str]:
            return [x[:217] + "..." if len(x) > 220 else x for x in lines[:40]]

        diff_summary = {"addedCount": len(diff.added), "removedCount": len(diff.removed), "unchangedCount": diff.unchangedCount,
                        "added": sample(diff.added), "removed": sample(diff.removed)}

        def finish(summary: dict[str, Any], job_metrics: dict[str, Any], model_used: str) -> dict[str, Any]:
            self._save_meta(document_id, "changeSummary", summary)
            job = AnalysisJob.objects.create(project_id=document.project_id, document_id=document_id, job_type="INCREMENTAL", status="COMPLETED",
                                             started_at=djtz.now(), completed_at=djtz.now(), model_used=model_used, metrics=job_metrics)
            return {"jobId": job.id, "documentId": document_id, "requirementsCreated": int(job_metrics.get("totalRequirementsFound") or 0),
                    "testCasesGenerated": summary["newCases"]["count"], "metrics": job_metrics, "mode": "incremental", "summary": summary}

        if diff.identical:  # nothing changed: no model call at all
            return finish({"mode": "incremental", "comparedWithVersion": previous.version_number,
                           "reason": "The BRD text is identical to the previous version. Nothing to generate.", "diff": diff_summary,
                           "newCases": {"count": 0, "codes": []}, "retired": [], "review": [], "unchangedCases": len(existing), "generatedAt": _now_iso()},
                          {"totalRequirementsFound": 0, "totalTestCasesGenerated": 0, "durationMs": 0}, "none")
        if diff.changedRatio > 0.6:  # rewritten almost entirely: a diff is meaningless
            return full_run(f"The BRD changed by about {round(diff.changedRatio * 100)}%, so the whole suite was regenerated.", previous.version_number)
        if not callable(getattr(self.provider, "generate_incremental", None)):
            return full_run("This AI provider does not support comparing versions.", previous.version_number)

        job = AnalysisJob.objects.create(project_id=document.project_id, document_id=document_id, job_type="INCREMENTAL", status="IN_PROGRESS",
                                         started_at=djtz.now(), model_used=self.provider.model_name)
        try:
            feature = Feature.objects.filter(id=document.feature_id).first()
            arts = self._artifacts(document, options)
            result = self.provider.generate_incremental(IncrementalOptions(
                project_id=document.project_id, document_id=document_id, document_title=document.title, document_content=document.raw_content,
                source_type=normalize_source_type(self._meta(document).get("sourceType")), feature_name=feature.name if feature else None,
                version_number=document.version_number, change_note=document.change_note or None,
                db_schema=arts["db_schema"] or None, db_schema_filename=arts["db_schema_filename"] or None, screen_designs=arts["screen_designs"],
                previous_version=previous.version_number, diff_added=diff.added, diff_removed=diff.removed,
                existing_cases=[{"stableCode": c.stable_code, "title": c.title} for c in existing], **self._step_inputs(document),
            ))
            # new cases get fresh codes that continue the numbering, so nothing existing can be overwritten
            all_codes = list(TestCase.objects.filter(project_id=document.project_id).values_list("stable_code", flat=True))
            recoded = assign_new_codes([tc.dump() for tc in result.contract.testCases], all_codes)
            contract = TestContractV1.model_validate({**result.contract.dump(), "testCases": recoded})
            persisted = self._persist_contract(document, contract)
            self._save_meta(document_id, "scenarios", result.scenarios)
            self._save_conflicts(document_id, contract)

            by_code = {c.stable_code: c for c in existing}
            retired, review = [], []
            for imp in sanitize_impacted(result.impacted, set(by_code)):
                tc = by_code[imp["stableCode"]]
                # an approved case is never retired automatically: a person decides
                retire = imp["action"] == "DEPRECATE" and tc.status != "APPROVED"
                tags = tc.tags if "needs-review" in tc.tags else [*tc.tags, *([] if retire else ["needs-review"])]
                fields: dict[str, Any] = {
                    "status_reasoning": (f"Retired by BRD v{document.version_number}: {imp['reason']}" if retire
                                         else f"Review after BRD v{document.version_number}: {imp['reason']}"),
                    "tags": tags,
                }
                if retire:
                    fields["status"] = "DEPRECATED"
                TestCase.objects.filter(id=tc.id).update(updated_at=djtz.now(), **fields)
                (retired if retire else review).append({"stableCode": imp["stableCode"], "reason": imp["reason"]})

            summary = {"mode": "incremental", "comparedWithVersion": previous.version_number, "diff": diff_summary,
                       "newCases": {"count": persisted[1], "codes": [t.stableCode for t in contract.testCases]}, "retired": retired, "review": review,
                       "unchangedCases": max(0, len(existing) - len(retired) - len(review)), "generatedAt": _now_iso()}
            self._save_meta(document_id, "changeSummary", summary)
            metrics = {"totalRequirementsFound": persisted[0], "totalTestCasesGenerated": persisted[1], "retired": len(retired), "review": len(review),
                       "repairAttempts": result.repair_attempts, "durationMs": result.execution_duration_ms}
            AnalysisJob.objects.filter(id=job.id).update(status="COMPLETED", completed_at=djtz.now(), model_used=result.model_used, metrics=metrics)
            return {"jobId": job.id, "documentId": document_id, "requirementsCreated": persisted[0], "testCasesGenerated": persisted[1],
                    "metrics": metrics, "mode": "incremental", "summary": summary}
        except Exception as err:
            AnalysisJob.objects.filter(id=job.id).update(status="FAILED", completed_at=djtz.now(),
                                                          error_information={"message": str(err), "timestamp": _now_iso()})
            raise

    # ------------------------------------------------------------------ persistence
    @staticmethod
    def _save_meta(document_id: str, key: str, value: Any) -> None:
        """Keeps the test scenarios / change summary with the BRD version they came from."""
        if value is None or (isinstance(value, list) and not value):
            return
        doc = UploadedDocument.objects.filter(id=document_id).first()
        if not doc:
            return
        meta = dict(doc.metadata) if isinstance(doc.metadata, dict) else {}
        meta[key] = value
        UploadedDocument.objects.filter(id=document_id).update(metadata=meta, updated_at=djtz.now())

    @staticmethod
    def _save_conflicts(document_id: str, contract: TestContractV1) -> None:
        """The disagreements between inputs (BRD vs screenshot, ...) found in this generation, all OPEN until a person decides.
        Written even when empty, so a regeneration clears conflicts of the earlier run."""
        doc = UploadedDocument.objects.filter(id=document_id).first()
        if not doc:
            return
        meta = dict(doc.metadata) if isinstance(doc.metadata, dict) else {}
        meta["conflicts"] = [{**c.dump(), "status": "OPEN"} for c in (contract.conflicts or [])]
        meta["sourcesChecked"] = True  # the generation already checked each case against the document text
        UploadedDocument.objects.filter(id=document_id).update(metadata=meta, updated_at=djtz.now())

    @staticmethod
    def _persist_contract(document: UploadedDocument, contract: TestContractV1) -> tuple[int, int]:
        """Requirements and test cases (steps, data, versions, traceability) in one transaction."""
        req_count = case_count = 0
        with transaction.atomic():
            code_to_id: dict[str, str] = {}
            for req in contract.requirements:
                code_to_id[req.requirementCode] = upsert_requirement(document.id, req).id
                req_count += 1

            for tc in contract.testCases:
                case_count += 1
                # Codes are unique per project. If this code already belongs to ANOTHER feature, never overwrite it:
                # give this feature's case its own code (TC-X-001 -> TC-X-001-2).
                stable = tc.stableCode
                existing = find_case(document.project_id, stable)
                n = 2
                while existing and existing.feature_id and document.feature_id and existing.feature_id != document.feature_id:
                    stable = f"{tc.stableCode}-{n}"
                    existing = find_case(document.project_id, stable)
                    n += 1

                expected = tc.expectedResult or (tc.steps[-1].expectedResult if tc.steps else tc.title)
                actual = tc.actualResult or "Pending execution"
                reasoning = tc.statusReasoning or "Ready for test execution baseline"
                d = tc.dump()
                snapshot = {"title": tc.title, "description": tc.description, "type": tc.type, "priority": tc.priority,
                            "expectedResult": expected, "actualResult": actual, "statusReasoning": reasoning, "steps": d["steps"],
                            "assertions": d.get("assertions") or [], "testData": d.get("testData") or [], "requirementCodes": tc.requirementCodes}

                if existing and existing.status == "APPROVED":
                    # APPROVED PRESERVATION: record a candidate draft version in the history instead
                    nv = next_version_number(existing)
                    TestCaseVersion.objects.create(
                        test_case=existing, version_number=nv, title=tc.title, description=tc.description or None, priority=tc.priority,
                        type=tc.type, status="DRAFT", automation_readiness=tc.automationReadiness, expected_result=expected,
                        actual_result=actual, status_reasoning=reasoning, snapshot=snapshot,
                        change_summary=f"AI Re-generation candidate from BRD '{document.title}'", is_approved=False, ai_generated=True,
                    )
                    logger.info("Preserved approved test case; created new candidate version in history", {"stableCode": stable, "candidateVersion": nv})
                    continue

                fields = {"feature_id": document.feature_id, "title": tc.title, "description": tc.description or None, "type": tc.type,
                          "priority": tc.priority, "pre_conditions": list(tc.preConditions), "post_conditions": list(tc.postConditions),
                          "assumptions": list(tc.assumptions), "expected_result": expected, "actual_result": actual,
                          "status_reasoning": reasoning, "automation_readiness": tc.automationReadiness, "tags": list(tc.tags)}
                if existing:
                    if existing.status == "DEPRECATED":
                        # a case retired by an earlier generation is written again by this one: it is live again, as a new draft
                        fields["status"] = "DRAFT"
                    for k, v in fields.items():
                        setattr(existing, k, v)
                    existing.save()
                    saved = existing
                else:
                    saved = TestCase.objects.create(project_id=document.project_id, stable_code=stable, status="DRAFT", current_version=1, **fields)

                upsert_version(saved, create={"title": tc.title, "description": tc.description or None, "priority": tc.priority, "type": tc.type,
                                              "status": "DRAFT", "automation_readiness": tc.automationReadiness, "expected_result": expected,
                                              "actual_result": actual, "status_reasoning": reasoning, "snapshot": snapshot,
                                              "change_summary": "Initial AI Generation", "is_approved": False, "ai_generated": True},
                               update={"expected_result": expected, "actual_result": actual, "status_reasoning": reasoning, "snapshot": snapshot})
                link_requirements(saved, tc.requirementCodes, code_to_id)
                replace_steps(saved, tc.steps)
                if tc.testData:
                    replace_test_data(saved, tc.testData)
        return req_count, case_count
