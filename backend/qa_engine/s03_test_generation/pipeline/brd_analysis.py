"""
The alternative rigorous 5-stage BRD analysis: requirements (LLM, with a deterministic fallback), quality, scenarios,
de-duplication and coverage; the result is validated against Contract v1 and saved.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from django.db import transaction
from django.utils import timezone as djtz

from shared.contracts import validate_test_contract
from shared.db.models import AnalysisJob, TestCaseVersion, UploadedDocument
from shared.utils.errors import ValidationError
from shared.utils.logger import logger

from ..llm.factory import LLMProviderFactory
from ..llm.types import GenerateOptions
from ..persistence import find_case, link_requirements, next_version_number, replace_steps, upsert_requirement, upsert_version
from .stages import analyze_quality, deduplicate, evaluate_coverage, normalize_requirements, synthesize_for_requirements


class BRDAnalysisPipelineService:
    def __init__(self, provider: Any = None):
        self.provider = provider or LLMProviderFactory.get_default()

    def execute(self, *, project_id: str, document_id: str, document_title: str, document_content: str, db_schema: Optional[str] = None,
                db_schema_filename: Optional[str] = None, screen_designs: Optional[list] = None, save_to_database: bool = True) -> dict[str, Any]:
        t0 = time.monotonic()
        logger.info("Starting BRD-to-QA Analysis Pipeline", {"projectId": project_id, "documentId": document_id, "contentLength": len(document_content)})

        raw: list[dict[str, Any]] = []
        try:
            r = self.provider.generate_test_cases(GenerateOptions(
                project_id=project_id, document_id=document_id, document_title=document_title, document_content=document_content,
                db_schema=db_schema, db_schema_filename=db_schema_filename, screen_designs=screen_designs,
            ))
            raw = [req.dump() for req in r.contract.requirements]
        except Exception as err:  # noqa: BLE001
            logger.warn("LLM extraction encountered an issue, running deterministic extraction fallback", {"error": str(err)})
            raw = self._extract_from_text(document_title, document_content)
        if not raw:
            raw = self._extract_from_text(document_title, document_content)

        s1 = normalize_requirements(raw)
        s2 = analyze_quality(s1)
        reqs, issues = s2["analyzedRequirements"], s2["qualityIssues"]
        s4 = deduplicate(synthesize_for_requirements(reqs))
        cases = s4["deduplicatedTestCases"]
        coverage = evaluate_coverage(requirements=reqs, test_cases=cases, quality_issues=issues, facts_count=s2["factsCount"],
                                     assumptions_count=s2["assumptionsCount"], recommendations_count=s2["recommendationsCount"])
        raw_contract = {
            "schema_version": "1.0.0",
            "metadata": {"projectId": project_id, "documentId": document_id,
                         "generatedAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                         "aiModel": self.provider.model_name, "totalRequirements": len(reqs), "totalCases": len(cases),
                         "ambiguityFlagCount": sum(1 for r in reqs if r.isAmbiguous)},
            "requirements": [r.dump() for r in reqs], "testCases": [c.dump() for c in cases], "coverageReport": coverage.dump(),
        }
        v = validate_test_contract(raw_contract)
        if not v.success or v.data is None:
            logger.error("Pipeline produced invalid contract", {"errors": v.errors})
            raise ValidationError(f"BRD Analysis Pipeline contract validation error: {'; '.join(v.errors or ['Contract validation failed'])}")
        duration = int((time.monotonic() - t0) * 1000)
        if save_to_database:
            self._persist(project_id, document_id, v.data, coverage, duration)
        functional = sum(1 for r in reqs if r.requirementType == "FUNCTIONAL")
        return {
            "projectId": project_id, "documentId": document_id, "contract": v.data.dump(), "coverageReport": coverage.dump(),
            "qualityIssues": [q.dump() for q in issues],
            "metrics": {"totalRequirements": len(reqs), "functionalCount": functional, "nonFunctionalCount": len(reqs) - functional,
                        "totalTestCases": len(cases), "deduplicatedCount": s4["duplicatesRemoved"], "coveragePercentage": coverage.coveragePercentage,
                        "uncoveredCount": coverage.uncoveredRequirements, "ambiguityCount": sum(1 for r in reqs if r.isAmbiguous),
                        "explicitFactsCount": s2["factsCount"], "assumptionsCount": s2["assumptionsCount"],
                        "recommendationsCount": s2["recommendationsCount"], "durationMs": duration},
        }

    @staticmethod
    def _extract_from_text(title: str, text: str) -> list[dict[str, Any]]:
        """Deterministic fallback: requirements from headers and paragraphs."""
        lines = [l.strip() for l in re.split(r"\r?\n", text) if l.strip()]
        reqs: list[dict[str, Any]] = []
        state = {"section": "General", "code": "", "summary": "", "desc": []}

        def flush() -> None:
            if state["summary"]:
                reqs.append({"requirementCode": state["code"] or f"REQ-{len(reqs) + 1}", "category": state["section"], "summary": state["summary"],
                             "description": " ".join(state["desc"]), "acceptanceCriteria": [f"System must conform to {state['summary']}"],
                             "sourceSection": state["section"], "explicitFacts": [state["summary"]]})
                state.update(code="", summary="", desc=[])

        for line in lines:
            if re.match(r"^(#|Section|\d+\.)", line, re.I):
                flush()
                state["section"] = re.sub(r"^[#\d.\s]+", "", line).strip() or state["section"]
            elif line.startswith("REQ-") or re.match(r"^[A-Z]{2,4}-\d{2,4}", line):
                flush()
                parts = re.split(r":\s*|\s+-\s+", line)
                state["code"] = (parts[0] if parts else "").strip()
                state["summary"] = " ".join(parts[1:]).strip() or line
            elif not state["summary"]:
                state["summary"] = line
            else:
                state["desc"].append(line)
        flush()
        if not reqs:
            reqs.append({"requirementCode": "REQ-CORE-001", "category": "Core", "summary": f"Core functional specifications for {title}",
                         "description": text[:500], "acceptanceCriteria": [f"Must satisfy specifications outlined in {title}"],
                         "explicitFacts": [f"Document {title} uploaded"]})
        return reqs

    def _persist(self, project_id: str, document_id: str, contract: Any, coverage: Any, duration_ms: int) -> None:
        with transaction.atomic():
            doc = UploadedDocument.objects.filter(id=document_id).only("feature_id").first()
            feature_id = doc.feature_id if doc else None
            code_to_id = {r.requirementCode: upsert_requirement(document_id, r).id for r in contract.requirements}
            for tc in contract.testCases:
                existing = find_case(project_id, tc.stableCode)
                d = tc.dump()
                snapshot = {"title": tc.title, "description": tc.description, "category": tc.category, "type": tc.type, "priority": tc.priority,
                            "executionPrerequisites": d["executionPrerequisites"], "steps": d["steps"], "testData": d.get("testData") or [],
                            "requirementCodes": tc.requirementCodes}
                if existing and existing.status == "APPROVED":  # NEVER overwrite approved test cases
                    nv = next_version_number(existing)
                    TestCaseVersion.objects.create(test_case=existing, version_number=nv, title=tc.title, description=tc.description or None,
                                                   priority=tc.priority, type=tc.type, status="DRAFT", automation_readiness=tc.automationReadiness,
                                                   snapshot=snapshot, change_summary=f"Rigorous Pipeline Analysis candidate v{nv}", is_approved=False, ai_generated=True)
                    continue
                fields = {"feature_id": feature_id, "title": tc.title, "description": tc.description or None, "type": tc.type, "priority": tc.priority,
                          "pre_conditions": list(tc.preConditions), "post_conditions": list(tc.postConditions), "assumptions": list(tc.assumptions),
                          "automation_readiness": tc.automationReadiness, "fingerprint": tc.fingerprint, "tags": list(tc.tags)}
                if existing:
                    for k, v in fields.items():
                        setattr(existing, k, v)
                    existing.save()
                    saved = existing
                else:
                    from shared.db.models import TestCase

                    saved = TestCase.objects.create(project_id=project_id, stable_code=tc.stableCode, status="DRAFT", current_version=1, **fields)
                upsert_version(saved, create={"title": tc.title, "description": tc.description or None, "priority": tc.priority, "type": tc.type,
                                              "status": "DRAFT", "automation_readiness": tc.automationReadiness, "snapshot": snapshot,
                                              "change_summary": "BRD Analysis Pipeline Initial Generation", "is_approved": False, "ai_generated": True},
                               update={"snapshot": snapshot})
                link_requirements(saved, tc.requirementCodes, code_to_id)
                replace_steps(saved, tc.steps)
            AnalysisJob.objects.create(project_id=project_id, document_id=document_id, job_type="RIGOROUS_PIPELINE", status="COMPLETED",
                                       started_at=djtz.now() - timedelta(milliseconds=duration_ms), completed_at=djtz.now(), model_used=self.provider.model_name,
                                       metrics={"totalRequirements": len(contract.requirements), "totalTestCases": len(contract.testCases),
                                                "coveragePercentage": coverage.coveragePercentage, "uncoveredCount": coverage.uncoveredRequirements,
                                                "durationMs": duration_ms})
        logger.info("Pipeline results persisted successfully", {"projectId": project_id, "documentId": document_id,
                                                                 "requirementsCount": len(contract.requirements), "testCasesCount": len(contract.testCases)})
