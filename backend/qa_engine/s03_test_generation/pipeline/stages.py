"""
The five deterministic stages of the rigorous BRD analysis pipeline:
 1 requirement normalisation, 2 quality & ambiguity analysis, 3 scenario synthesis per QA category,
 4 de-duplication by fingerprint, 5 coverage & traceability.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Optional

from shared.contracts import CoverageReport, QualityIssue, Requirement, TestCase


# ------------------------------------------------------------------ stage 1
def _clean_array(arr: Any) -> list[str]:
    if not isinstance(arr, list):
        return []
    out: list[str] = []
    for s in arr:
        t = str(s).strip()
        if t and t not in out:
            out.append(t)
    return out


def _s(v: Any) -> str:
    return v.strip() if isinstance(v, str) else ""


def normalize_requirements(raw_inputs: list[dict[str, Any]]) -> list[Requirement]:
    """Stable codes, source references kept, FUNCTIONAL vs NON_FUNCTIONAL, lists cleaned; validated by the contract."""
    normalized: list[Requirement] = []
    seen: set[str] = set()
    for i, inp in enumerate(raw_inputs):
        code = _s(inp.get("requirementCode"))
        if not code:
            domain = re.sub(r"[^A-Z0-9]", "", (inp.get("category") or "").upper())[:4] if inp.get("category") else "GEN"
            code = f"REQ-{domain}-{i + 1:03d}"
        elif not code.startswith("REQ-"):
            code = f"REQ-{code}"
        final, suffix = code, 1
        while final in seen:
            final = f"{code}-V{suffix}"
            suffix += 1
        seen.add(final)

        rtype = inp.get("requirementType") or "FUNCTIONAL"
        cat, summ = (inp.get("category") or "").lower(), (inp.get("summary") or "").lower()
        if any(w in cat for w in ("performance", "security", "compliance", "scalability", "reliability")) or any(w in summ for w in ("latency", "throughput", "tls")):
            rtype = "NON_FUNCTIONAL"
        page = inp.get("sourcePage")
        normalized.append(Requirement.model_validate({
            "requirementCode": final, "requirementType": rtype,
            "category": _s(inp.get("category")) or "General",
            "summary": _s(inp.get("summary")) or f"Requirement {final}",
            "description": _s(inp.get("description")),
            "actors": _clean_array(inp.get("actors")), "businessRules": _clean_array(inp.get("businessRules")),
            "workflows": _clean_array(inp.get("workflows")), "inputs": _clean_array(inp.get("inputs")),
            "outputs": _clean_array(inp.get("outputs")), "dependencies": _clean_array(inp.get("dependencies")),
            "constraints": _clean_array(inp.get("constraints")), "acceptanceCriteria": _clean_array(inp.get("acceptanceCriteria")),
            "priority": inp.get("priority") or "Medium",
            "sourceSection": _s(inp.get("sourceSection")) or None,
            "sourcePage": page if isinstance(page, int) and not isinstance(page, bool) and page > 0 else None,
            "sourceParagraph": _s(inp.get("sourceParagraph")) or None,
            "isAmbiguous": bool(inp.get("isAmbiguous")),
            "ambiguityNotes": _s(inp.get("ambiguityNotes")) or None,
            "missingCriteria": _clean_array(inp.get("missingCriteria")), "contradictions": _clean_array(inp.get("contradictions")),
            "unclearRules": _clean_array(inp.get("unclearRules")),
            "canBeAutomated": inp.get("canBeAutomated") is not False,
            "cannotAutomateReason": _s(inp.get("cannotAutomateReason")) or None,
            "explicitFacts": _clean_array(inp.get("explicitFacts")), "assumptions": _clean_array(inp.get("assumptions")),
            "recommendations": _clean_array(inp.get("recommendations")),
        }))
    return normalized


# ------------------------------------------------------------------ stage 2
AMBIGUOUS_WORDS = ["tbd", "etc", "fast", "user-friendly", "seamless", "as appropriate", "reasonable", "sufficient", "to be determined", "optional where applicable"]
BLOCKER_KEYWORDS = ["captcha", "biometric", "physical token", "fingerprint scanner", "face recognition", "manual human approval", "sms otp"]


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def analyze_quality(requirements: list[Requirement]) -> dict[str, Any]:
    """Missing acceptance criteria, vague wording, contradictions, automation blockers; facts vs assumptions."""
    issues: list[QualityIssue] = []
    facts = assumptions_n = recs = 0
    analyzed: list[Requirement] = []
    for req in requirements:
        r = req.model_copy(deep=True)
        missing, unclear = list(r.missingCriteria), list(r.unclearRules)
        contradictions, explicit = list(r.contradictions), list(r.explicitFacts)
        assumptions, recommendations = list(r.assumptions), list(r.recommendations)

        if not r.acceptanceCriteria:
            msg = f"Requirement '{r.requirementCode}' does not define any explicit acceptance criteria."
            missing.append(msg)
            issues.append(QualityIssue(type="MISSING_ACCEPTANCE_CRITERIA", severity="HIGH" if r.priority in ("Critical", "High") else "MEDIUM",
                                       requirementCode=r.requirementCode, title=f"Missing Acceptance Criteria for {r.requirementCode}",
                                       description=msg, recommendation="Define explicit verifiable acceptance criteria before signing off."))
        text = f"{r.summary} {r.description or ''} {' '.join(r.businessRules)}".lower()
        for word in AMBIGUOUS_WORDS:
            if word in text:
                note = f'Subjective or vague terminology detected: "{word}". Quantitative threshold is required for QA validation.'
                if note not in unclear:
                    unclear.append(note)
                    r.isAmbiguous = True
                    issues.append(QualityIssue(type="UNCLEAR_RULE", severity="MEDIUM", requirementCode=r.requirementCode,
                                               title=f"Unclear Terminology in {r.requirementCode}", description=note,
                                               recommendation=f'Replace subjective phrase "{word}" with precise testable criteria.'))
        for c in contradictions:
            issues.append(QualityIssue(type="CONTRADICTION", severity="HIGH", requirementCode=r.requirementCode,
                                       title=f"Contradiction detected in {r.requirementCode}", description=c,
                                       recommendation="Reconcile conflicting requirements with business stakeholders."))
        for kw in BLOCKER_KEYWORDS:
            if kw in text:
                r.canBeAutomated = False
                reason = f'Requires out-of-band or non-scriptable capability: "{kw}". Automated execution blocked.'
                r.cannotAutomateReason = reason
                issues.append(QualityIssue(type="AUTOMATION_BLOCKER", severity="MEDIUM", requirementCode=r.requirementCode,
                                           title=f"Automation Blocker for {r.requirementCode}", description=reason,
                                           recommendation="Use mock provider / test harness bypass or classify as manual test case."))
                break
        if not explicit and r.summary:
            explicit.append(r.summary)
        facts += len(explicit)
        assumptions_n += len(assumptions)
        recs += len(recommendations)
        r.missingCriteria, r.unclearRules, r.contradictions = _dedupe(missing), _dedupe(unclear), _dedupe(contradictions)
        r.explicitFacts, r.assumptions, r.recommendations = _dedupe(explicit), _dedupe(assumptions), _dedupe(recommendations)
        analyzed.append(r)
    return {"analyzedRequirements": analyzed, "qualityIssues": issues, "factsCount": facts, "assumptionsCount": assumptions_n, "recommendationsCount": recs}


# ------------------------------------------------------------------ stage 3
def determine_applicable_categories(req: Requirement) -> list[str]:
    """Categories that apply, based strictly on evidence in the requirement."""
    cats = ["POSITIVE_FUNCTIONAL", "NEGATIVE_FUNCTIONAL"]
    text = f"{req.summary} {req.description or ''} {' '.join(req.businessRules)} {' '.join(req.constraints)}".lower()

    def has(p: str) -> bool:
        return bool(re.search(p, text, re.I))

    if has(r"\b(min|max|at least|at most|between|greater than|less than|\d+\s*(characters|chars|items|days|amount|bytes|mb))\b") or req.constraints:
        cats += ["BOUNDARY_VALUE", "EQUIVALENCE_PARTITION"]
    if req.inputs or has(r"\b(field|input|format|email|password|phone|regex)\b"):
        cats.append("FIELD_VALIDATION")
    if req.businessRules or has(r"\b(calculate|discount|tax|fee|interest|total|commission|rule)\b"):
        cats.append("BUSINESS_RULE")
    if has(r"\b(login|mfa|jwt|token|session|authenticate|oauth|password|sso)\b"):
        cats.append("AUTHENTICATION_AUTHORIZATION")
    if len(req.actors) > 1 or has(r"\b(admin|manager|user|guest|role|permission|privilege|access level)\b"):
        cats.append("ROLES_PERMISSIONS")
    if req.workflows or has(r"\b(transition|status|lifecycle|pending|approved|rejected|complete|state)\b"):
        cats.append("WORKFLOW_STATE_TRANSITION")
    if has(r"\b(api|rest|endpoint|webhook|integration|microservice|third-party|grpc)\b"):
        cats.append("INTEGRATION_API")
    if has(r"\b(database|persist|store|save|audit log|transaction|acid|rollback)\b"):
        cats.append("DATA_INTEGRITY")
    if has(r"\b(accessibility|wcag|aria|screen reader|keyboard navigation|usability|contrast)\b"):
        cats.append("ACCESSIBILITY_USABILITY")
    if has(r"\b(latency|p95|p99|throughput|rps|concurrency|sla|uptime|reliability|failover)\b"):
        cats.append("PERFORMANCE_RELIABILITY")
    if has(r"\b(vulnerability|owasp|sql injection|xss|csrf|encryption|hashing|tls|leakage)\b"):
        cats.append("SECURITY")
    return cats


def _step(n: int, action: str, description: str, value: str, loc_desc: str, expected: str, input_data: Optional[str] = None) -> dict[str, Any]:
    s: dict[str, Any] = {
        "stepNumber": n, "action": action, "description": description,
        "locator": {"strategy": "unresolved_discovery", "value": value, "description": loc_desc, "alternatives": []},
        "requiresDiscovery": True, "expectedResult": expected, "timeoutMs": 10000, "assertions": [],
    }
    if input_data is not None:
        s["inputData"] = input_data
    return s


def _build_scenario(req: Requirement, category: str, index: int) -> TestCase:
    import json

    domain = re.sub(r"^REQ-", "", req.requirementCode)
    stable = f"TC-{domain}-{index:03d}"
    priority = "P0" if req.priority == "Critical" else "P1" if req.priority == "High" else "P2"
    ctype = "E2E"
    prereq = {"requiresDiscovery": True, "requiresEnvironmentSetup": False, "requiresCredentials": False,
              "requiresExternalServices": False, "requiresHumanReview": False, "setupInstructions": None}
    pre: list[str] = []
    steps: list[dict[str, Any]] = []
    data: list[dict[str, Any]] = []

    if category == "POSITIVE_FUNCTIONAL":
        title = f"Verify successful execution of {req.summary}"
        description = f"Validates positive workflow adhering to explicit criteria: {', '.join(req.acceptanceCriteria) or req.summary}"
        pre.append("Application environment is in ready state")
        steps = [
            _step(1, "navigate", "Access application interface for feature", f"feature:{domain}", "Main feature entry point", "Feature interface renders as expected"),
            _step(2, "fill", "Provide valid inputs adhering to requirement specification", "input:standard_payload", "Primary input controls",
                  "Inputs accepted without client validation errors", "standard_valid_data"),
            _step(3, "click", "Submit or confirm action", "button:submit", "Action submission button",
                  f"Expected success state achieved: {', '.join(req.outputs) or 'Action succeeded'}"),
        ]
    elif category == "NEGATIVE_FUNCTIONAL":
        title = f"Verify error handling on invalid action for {req.summary}"
        description = "Ensures the system safely handles invalid states and rejects unauthorized or erroneous operations."
        priority = "P1" if priority == "P0" else priority
        pre.append("System is active")
        steps = [
            _step(1, "navigate", "Access target feature interface", f"feature:{domain}", "Feature entry point", "Interface displayed"),
            _step(2, "fill", "Enter invalid or non-conforming parameters", "input:invalid_data", "Input control",
                  "Validation error indication displayed; submission halted safely", "INVALID_VALUE_TEST"),
        ]
    elif category == "BOUNDARY_VALUE":
        title = f"Verify boundary condition thresholds for {req.summary}"
        description = "Tests minimum, maximum, and threshold edge cases for constraint rules."
        data.append({"key": "boundaryTestCases", "value": json.dumps({"min": "threshold_min", "max": "threshold_max", "aboveMax": "threshold_max_plus_one"}, separators=(",", ":")),
                     "dataType": "json", "description": "Boundary test vectors", "isMasked": False})
        steps = [
            _step(1, "fill", "Input value at exact lower boundary threshold", "input:boundary_target", "Constrained input field", "Value accepted as valid lower boundary", "boundary_min"),
            _step(2, "fill", "Input value at exact upper boundary threshold", "input:boundary_target", "Constrained input field", "Value accepted as valid upper boundary", "boundary_max"),
            _step(3, "fill", "Input value exceeding upper boundary threshold", "input:boundary_target", "Constrained input field",
                  "Value rejected with boundary constraint notification", "boundary_max_plus_one"),
        ]
    elif category == "AUTHENTICATION_AUTHORIZATION":
        title = f"Verify authentication and authorization enforcement for {req.summary}"
        description = "Ensures access is strictly restricted to authenticated and authorized subjects."
        priority, ctype = "P0", "Security"
        prereq["requiresCredentials"] = True
        steps = [
            _step(1, "navigate", "Attempt to access protected resource unauthenticated", "resource:protected", "Protected endpoint/view",
                  "Unauthenticated access prevented; redirected to authentication challenge"),
            _step(2, "fill", "Provide valid credentials", "input:credentials", "Credential input", "Authentication succeeds and session token established",
                  "authorized_user_credentials"),
        ]
    elif category == "ROLES_PERMISSIONS":
        title = f"Verify multi-role permissions matrix for {req.summary}"
        description = f"Validates access control separation across defined actors: {', '.join(req.actors) or 'Standard Actors'}"
        ctype = "Security"
        prereq["requiresCredentials"] = True
        prereq["requiresEnvironmentSetup"] = True
        steps = [
            _step(1, "navigate", f"Authenticate as primary actor ({req.actors[0] if req.actors else 'Authorized Role'})", "auth:login", "Login view",
                  "Authorized actor granted access to permitted actions"),
            _step(2, "navigate", f"Authenticate as unprivileged actor ({req.actors[1] if len(req.actors) > 1 else 'Restricted Role'})", "resource:admin_view",
                  "Privileged resource", "Action denied with 403 Forbidden / insufficient permissions state"),
        ]
    elif category == "WORKFLOW_STATE_TRANSITION":
        title = f"Verify state transition lifecycle for {req.summary}"
        description = "Ensures transitions between states follow declared business workflow rules."
        steps = [
            _step(1, "wait_for", "Verify entity initial state", "state:initial", "State indicator", "Entity is in valid initial state"),
            _step(2, "click", "Trigger valid transition trigger", "action:advance_state", "Transition action",
                  "Entity transitions to subsequent state; transition timestamp recorded"),
        ]
    elif category == "INTEGRATION_API":
        title = f"Verify API / integration contract for {req.summary}"
        description = "Ensures integration payloads, status codes, and external service contracts conform to BRD specifications."
        ctype = "API"
        prereq["requiresExternalServices"] = True
        steps = [_step(1, "navigate", "Execute integration call / API request", "api:endpoint_target", "API endpoint route",
                       "Service responds with valid contract structure and expected HTTP status")]
    elif category == "DATA_INTEGRITY":
        title = f"Verify data persistence and consistency for {req.summary}"
        description = "Confirms submitted entities are durably persisted and maintain relational integrity across sessions."
        prereq["requiresEnvironmentSetup"] = True
        steps = [
            _step(1, "click", "Commit persistent transaction", "action:persist", "Save action", "Transaction committed to persistent store"),
            _step(2, "navigate", "Reload or query database to inspect persisted state", "view:query_data", "Inspection view",
                  "Data retrieved exactly matches submitted attributes"),
        ]
    else:  # generic fallback for field validation, equivalence partition, ...
        title = f"Verify {category.lower().replace('_', ' ')} for {req.summary}"
        description = f"Verifies scenario conditions conforming to {category}."
        steps = [
            _step(1, "navigate", "Access feature under test", f"view:{domain}", "Feature view", "Feature accessible"),
            _step(2, "assert", f"Validate {category} outcome", "outcome:target", "Target assertion element", f"Criteria verified: {req.summary}"),
        ]

    if not req.canBeAutomated:
        prereq["requiresHumanReview"] = True
        prereq["setupInstructions"] = req.cannotAutomateReason or "Requires human verification"

    return TestCase.model_validate({
        "id": f"tc-{domain.lower()}-{index}", "stableCode": stable, "requirementCodes": [req.requirementCode],
        "title": title, "description": description, "category": category, "type": ctype, "priority": priority,
        "preConditions": pre, "postConditions": [], "assumptions": list(req.assumptions),
        "expectedResult": steps[-1]["expectedResult"] if steps else req.summary,
        "actualResult": "Pending execution", "statusReasoning": "Ready for test execution baseline",
        "automationReadiness": "REQUIRES_DISCOVERY" if req.canBeAutomated else "MANUAL_ONLY",
        "executionPrerequisites": prereq, "status": "DRAFT", "tags": [req.category, category],
        "testData": data, "steps": steps, "assertions": [], "version": 1, "isApproved": False,
    })


def synthesize_for_requirements(requirements: list[Requirement]) -> list[TestCase]:
    """Scenarios for the applicable categories, strictly from BRD evidence. Never invents selectors or rules."""
    out: list[TestCase] = []
    index = 1
    for req in requirements:
        for category in determine_applicable_categories(req):
            out.append(_build_scenario(req, category, index))
            index += 1
    return out


# ------------------------------------------------------------------ stage 4
def compute_fingerprint(tc: TestCase) -> str:
    """Distinct risk conditions (negative, boundary partitions, auth) yield distinct fingerprints."""
    reqs = ",".join(sorted(tc.requirementCodes))
    data = "|".join(sorted(f"{d.key}:{d.value}" for d in tc.testData))
    steps = "->".join(f"{s.action}:{s.description or ''}:{s.expectedResult}" for s in tc.steps)
    raw = f"{reqs}#{tc.category or 'POSITIVE_FUNCTIONAL'}#{tc.type or 'E2E'}#{tc.priority}#{data}#{steps}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def deduplicate(cases: list[TestCase]) -> dict[str, Any]:
    seen: dict[str, TestCase] = {}
    removed = 0
    for tc in cases:
        fp = tc.fingerprint or compute_fingerprint(tc)
        tc.fingerprint = fp
        if fp in seen:
            removed += 1
            continue
        for i, step in enumerate(tc.steps):
            step.stepNumber = i + 1
        seen[fp] = tc
    return {"deduplicatedTestCases": list(seen.values()), "duplicatesRemoved": removed}


# ------------------------------------------------------------------ stage 5
def evaluate_coverage(*, requirements: list[Requirement], test_cases: list[TestCase], quality_issues: Optional[list[QualityIssue]] = None,
                      facts_count: int = 0, assumptions_count: int = 0, recommendations_count: int = 0) -> CoverageReport:
    """Bidirectional traceability and coverage metrics; gaps such as missing negative or boundary tests."""
    by_req: dict[str, list[TestCase]] = {r.requirementCode: [] for r in requirements}
    for tc in test_cases:
        for code in tc.requirementCodes:
            if code in by_req:
                by_req[code].append(tc)
    items, uncovered = [], []
    distribution: dict[str, int] = {}
    covered = 0
    for req in requirements:
        linked = by_req.get(req.requirementCode, [])
        cats = list(dict.fromkeys(c.category for c in linked))
        for c in cats:
            distribution[c] = distribution.get(c, 0) + 1
        is_covered = len(linked) > 0
        gaps: list[str] = []
        if not is_covered:
            uncovered.append(req.requirementCode)
            gaps.append("No test cases linked to this requirement.")
            status = "UNCOVERED"
        else:
            covered += 1
            if "POSITIVE_FUNCTIONAL" not in cats:
                gaps.append("Missing positive functional validation scenario.")
            if "NEGATIVE_FUNCTIONAL" not in cats and req.priority != "Low":
                gaps.append("Missing negative/error handling scenario for high-priority rule.")
            if req.constraints and "BOUNDARY_VALUE" not in cats:
                gaps.append("Constraint rules present in BRD without boundary-value validation.")
            status = "FULLY_COVERED" if not gaps else "PARTIALLY_COVERED"
        items.append({"requirementCode": req.requirementCode, "summary": req.summary, "priority": req.priority, "category": req.category,
                      "testCaseCount": len(linked), "testCaseCodes": [c.stableCode for c in linked], "coveredCategories": cats,
                      "isCovered": is_covered, "coverageStatus": status, "gaps": gaps})
    total = len(requirements)
    # JavaScript rounds .5 up (Math.round), Python rounds half to even: use floor(x + 0.5)
    pct = (int((covered / total) * 1000 + 0.5) / 10) if total else 0
    return CoverageReport.model_validate({
        "totalRequirements": total, "coveredRequirements": covered, "uncoveredRequirements": len(uncovered),
        "coveragePercentage": pct, "uncoveredRequirementCodes": uncovered, "items": items, "categoryDistribution": distribution,
        "qualityIssues": [q.dump() for q in (quality_issues or [])], "factsCount": facts_count, "assumptionsCount": assumptions_count,
        "recommendationsCount": recommendations_count,
    })
