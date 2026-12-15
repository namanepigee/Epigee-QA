"""
The test-package outputs in one place: test case repository, requirement traceability matrix, test data specifications
and unresolved gaps. Read-only; everything comes from what was generated and saved.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

from django.db.models import Prefetch

from qa_engine.s02_locator_registry import load_registry
from ..generation.sources import conflict_ids_from_tags, sources_from_tags
from shared.db.models import TestCase, TestCaseRequirementMapping, TestStep, UploadedDocument

UNMAPPED = "UNMAPPED"


def _explain_gap(action: str, desc: str) -> str:
    """Plain-language reason a step could not be tied to an element (what the person reads on the gaps list)."""
    saved = re.sub(r"^UNMAPPED:?\s*", "", desc).strip()
    if action == "navigate" or re.search(r"screen not in the locator file", saved, re.I):
        return "The screen for this page was not found in the locator file."
    if not saved or re.match(r"^no element named$", saved, re.I):
        return ("No element name was recorded for this step, and nothing in the locator file matches its wording. The element is probably "
                "missing from the crawl, or the step needs to name it as the locator file does.")
    return f'The AI chose "{saved}", but no element with that name is in the locator file.'


def _natural_key(s: str) -> list[Any]:
    """localeCompare(..., { numeric: true }): digits compare as numbers."""
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", s)]


def build_step4_package(project_id: str, feature_id: Optional[str] = None) -> dict[str, Any]:
    docs_q = UploadedDocument.objects.filter(project_id=project_id, requirements__isnull=False).distinct().order_by("-version_number").prefetch_related("requirements")
    if feature_id:
        docs_q = docs_q.filter(feature_id=feature_id)
    docs = list(docs_q)
    # the same requirement code can appear in several BRD versions: keep the newest
    req_by_code: dict[str, Any] = {}
    for d in docs:
        for r in d.requirements.all():
            req_by_code.setdefault(r.requirement_code, r)

    cases_q = (TestCase.objects.filter(project_id=project_id).exclude(status__in=["DEPRECATED", "ARCHIVED"]).order_by("stable_code")
               .prefetch_related(Prefetch("requirement_mappings", queryset=TestCaseRequirementMapping.objects.select_related("requirement")),
                                 Prefetch("steps", queryset=TestStep.objects.order_by("step_number")), "test_data"))
    if feature_id:
        cases_q = cases_q.filter(feature_id=feature_id)
    rows = list(cases_q)

    # A requirement that only replaced (deprecated) cases covered is left over from an earlier generation: it is not part of the
    # current set, so it is neither counted nor shown as a gap.
    live_ids = {m.requirement_id for c in rows for m in c.requirement_mappings.all()}
    old_q = TestCaseRequirementMapping.objects.filter(test_case__project_id=project_id, test_case__status__in=["DEPRECATED", "ARCHIVED"])
    if feature_id:
        old_q = old_q.filter(test_case__feature_id=feature_id)
    stale_ids = set(old_q.values_list("requirement_id", flat=True)) - live_ids
    req_by_code = {code: r for code, r in req_by_code.items() if r.id not in stale_ids}

    cases_by_req: dict[str, list[dict[str, str]]] = {}
    cases: list[dict[str, Any]] = []
    test_data: list[dict[str, Any]] = []
    gaps: list[dict[str, str]] = []

    for c in rows:
        req_codes = [m.requirement.requirement_code for m in c.requirement_mappings.all()]
        for code in req_codes:
            cases_by_req.setdefault(code, []).append({"stableCode": c.stable_code, "title": c.title, "status": c.status})
        steps_rows = list(c.steps.all())
        steps = []
        for st in steps_rows:
            desc = (st.locator or {}).get("description") or "" if isinstance(st.locator, dict) else ""
            unmapped = desc.startswith(UNMAPPED)
            mapped = not unmapped and ">" in desc
            if unmapped:
                gaps.append({"kind": "UNMAPPED_STEP", "reference": f"{c.stable_code} step {st.step_number}",
                             "detail": f"{st.action}: {st.description or ''} ({_explain_gap(st.action, desc)})",
                             "action": "Add this page or element to the locator file, or reword the step to name the real element."})
            steps.append({"stepNumber": st.step_number, "action": st.action, "description": st.description or "", "element": desc if mapped else "", "mapped": mapped})

        for td in c.test_data.all():
            used = []
            for st in steps_rows:
                inp = st.input_data if isinstance(st.input_data, str) else json.dumps(st.input_data if st.input_data is not None else "", separators=(",", ":"))
                text = f"{st.description or ''} {inp}".lower()
                if (len(td.value) >= 2 and td.value.lower() in text) or td.key.lower().replace("_", " ") in text:
                    used.append(st.step_number)
            test_data.append({"stableCode": c.stable_code, "key": td.key, "value": "********" if td.is_masked else td.value,
                              "dataType": td.data_type, "isMasked": td.is_masked, "usedInSteps": used})

        for a in c.assumptions:
            gaps.append({"kind": "ASSUMPTION", "reference": c.stable_code, "detail": a, "action": "Confirm with the business owner and update the BRD."})

        cases.append({"stableCode": c.stable_code, "title": c.title, "description": c.description or "", "type": c.type, "priority": c.priority,
                      "status": c.status, "automationReadiness": c.automation_readiness, "preConditions": list(c.pre_conditions), "steps": steps,
                      "expectedResult": c.expected_result or "", "requirementCodes": req_codes, "tags": list(c.tags),
                      "assumptions": list(c.assumptions), "version": c.current_version,
                      "sources": sources_from_tags(c.tags), "conflictIds": conflict_ids_from_tags(c.tags)})

    requirements = []
    for r in sorted(req_by_code.values(), key=lambda r: _natural_key(r.requirement_code)):
        requirements.append({"requirementCode": r.requirement_code, "summary": r.summary, "priority": r.priority, "category": r.category,
                             "isAmbiguous": r.is_ambiguous, "ambiguityNotes": r.ambiguity_notes, "assumptions": list(r.assumptions),
                             "cases": cases_by_req.get(r.requirement_code, [])})
    for r in requirements:
        if not r["cases"]:
            gaps.append({"kind": "UNCOVERED_REQUIREMENT", "reference": r["requirementCode"], "detail": r["summary"],
                         "action": "Generate or write a test case for this requirement."})
        if r["isAmbiguous"]:
            gaps.append({"kind": "AMBIGUOUS_REQUIREMENT", "reference": r["requirementCode"],
                         "detail": f"{r['summary']}{': ' + r['ambiguityNotes'] if r['ambiguityNotes'] else ''}", "action": "Clarify the requirement in the BRD."})

    # test scenarios per BRD version, each with the cases that carry its "item:<id>" tag
    scenario_versions = []
    for d in docs:
        raw = (d.metadata or {}).get("scenarios") if isinstance(d.metadata, dict) else None
        if not isinstance(raw, list) or not raw:
            continue
        for_doc = [c for c in rows if any(m.requirement.document_id == d.id for m in c.requirement_mappings.all())]
        scenario_versions.append({"documentId": d.id, "versionNumber": d.version_number, "scenarios": [
            {**sc, "cases": [{"stableCode": c.stable_code, "title": c.title, "status": c.status} for c in for_doc
                             if any(t.strip().lower() == f"item:{sc.get('id')}".lower() for t in c.tags)]}
            for sc in raw
        ]})

    try:
        registry_used = bool(feature_id) and load_registry(feature_id) is not None
    except Exception:  # noqa: BLE001
        registry_used = False

    return {
        "scenarioVersions": scenario_versions, "requirements": requirements, "cases": cases, "testData": test_data, "gaps": gaps,
        "totals": {"requirements": len(requirements), "covered": sum(1 for r in requirements if r["cases"]),
                   "uncovered": sum(1 for r in requirements if not r["cases"]), "cases": len(cases),
                   "ambiguous": sum(1 for r in requirements if r["isAmbiguous"])},
        "registryUsed": registry_used,
    }


def package_sheets(pkg: dict[str, Any]) -> dict[str, list[list[Any]]]:
    """Plain rows for the workbook sheets (kept separate from the xlsx library so it can be tested)."""
    def steps(c: dict) -> str:
        return "\n".join(f"{s['stepNumber']}. {s['action']}: {s['description']}{' [' + s['element'] + ']' if s['element'] else ''}" for s in c["steps"])

    repository = [["TC ID", "Title", "Description", "Type", "Priority", "Status", "Automation readiness", "Pre-conditions", "Test steps",
                   "Test data", "Expected result", "Requirements", "Tags", "Version", "Source", "Conflict"]]
    for c in pkg["cases"]:
        repository.append([c["stableCode"], c["title"], c["description"], c["type"], c["priority"], c["status"], c["automationReadiness"],
                           "\n".join(c["preConditions"]), steps(c),
                           "\n".join(f"{t['key']} = {t['value']}" for t in pkg["testData"] if t["stableCode"] == c["stableCode"]),
                           c["expectedResult"], ", ".join(c["requirementCodes"]), ", ".join(c["tags"]), c["version"],
                           ", ".join(c["sources"]), ", ".join(c["conflictIds"])])
    codes = [c["stableCode"] for c in pkg["cases"]]
    matrix = [["Requirement", "Summary", "Priority", "Covered by", *codes]]
    for r in pkg["requirements"]:
        s = {c["stableCode"] for c in r["cases"]}
        matrix.append([r["requirementCode"], r["summary"], r["priority"], len(s), *["✔" if c in s else "" for c in codes]])
    data = [["TC ID", "Key", "Value", "Data type", "Masked", "Used in steps"]]
    for t in pkg["testData"]:
        data.append([t["stableCode"], t["key"], t["value"], t["dataType"], "Yes" if t["isMasked"] else "No", ", ".join(str(n) for n in t["usedInSteps"])])
    label = {"UNMAPPED_STEP": "Step not matched to an element", "UNCOVERED_REQUIREMENT": "Requirement without a test case",
             "AMBIGUOUS_REQUIREMENT": "Unclear requirement", "ASSUMPTION": "Assumption"}
    gaps = [["Type", "Reference", "Detail", "Suggested action"], *[[label[g["kind"]], g["reference"], g["detail"], g["action"]] for g in pkg["gaps"]]]
    latest = pkg["scenarioVersions"][0] if pkg["scenarioVersions"] else None
    scenarios = [["Scenario", "Type", "What is tested", "Requirement", "Test cases", "Covered"]]
    for sc in (latest or {}).get("scenarios", []):
        scenarios.append([sc.get("id"), sc.get("kind"), sc.get("statement"), sc.get("requirementCode"),
                          ", ".join(c["stableCode"] for c in sc["cases"]), "Yes" if sc["cases"] else "No"])
    return {"scenarios": scenarios, "repository": repository, "matrix": matrix, "data": data, "gaps": gaps}
