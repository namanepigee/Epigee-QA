"""
Stage 04: approved test cases + Locator Registry -> Playwright (Python) tests. One place loads the cases and maps them to
the generator's input, so the preview (/scripts) and the runnable project (/spec) can never drift apart.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from django.db.models import Prefetch

from qa_engine.s02_locator_registry import get_connection, load_registry, project_dir
from qa_engine.s03_test_generation import LLMProviderFactory
from shared.db.models import Feature, TestCase, TestStep
from shared.utils.errors import ValidationError

from .bundle import build_spec_bundle, slug_of, write_bundle
from .generator import GenStep, GenTestCase, combine_scripts, generate_script


def _load_cases(project_id: str, feature_id: Optional[str], scope: str) -> list[GenTestCase]:
    q = TestCase.objects.filter(project_id=project_id)
    if feature_id:
        q = q.filter(feature_id=feature_id)
    q = q.filter(status="APPROVED") if scope == "approved" else q.exclude(status__in=["DEPRECATED", "ARCHIVED"])
    q = q.order_by("stable_code").prefetch_related(Prefetch("steps", queryset=TestStep.objects.order_by("step_number")), "test_data")
    return [
        GenTestCase(
            stableCode=c.stable_code, title=c.title, type=c.type, priority=c.priority, description=c.description, preConditions=list(c.pre_conditions),
            steps=[GenStep(stepNumber=s.step_number, action=s.action, description=s.description, expectedResult=s.expected_result,
                           inputData=s.input_data, locator=s.locator if isinstance(s.locator, dict) else None) for s in c.steps.all()],
            testData=[{"key": d.key, "value": d.value} for d in c.test_data.all()],
        )
        for c in q
    ]


def feature_name_of(project_name: str, feature_id: Optional[str] = None) -> str:
    """The feature's name, or the project's name when the whole project is meant."""
    f = Feature.objects.filter(id=feature_id).only("name").first() if feature_id else None
    return f.name if f else project_name


def bundle_dir_for(project_id: str, feature_name: str) -> Path:
    """Where the runnable Playwright project of a feature lives on disk."""
    return project_dir(project_id) / "playwright" / slug_of(feature_name)


def _registry_of(feature_id: Optional[str]):
    if not feature_id:
        raise ValidationError("Choose a feature: each feature has its own application URL, login and locators.")
    registry = load_registry(feature_id)
    if not registry:
        raise ValidationError("No locators have been discovered for this feature yet. Run discovery on the feature's setup page.")
    return registry


def build_scripts(project: dict[str, str], feature_id: Optional[str] = None, only_approved: bool = False) -> dict[str, Any]:
    """Preview: one script per test case plus the combined file. No AI, no files written."""
    registry = _registry_of(feature_id)
    cases = _load_cases(project["id"], feature_id, "approved" if only_approved else "active")
    scripts = [generate_script(registry, tc) for tc in cases]
    return {
        "scripts": scripts,
        "combined": combine_scripts(registry, scripts) if scripts else "",
        "totals": {"cases": len(scripts), "ready": sum(1 for s in scripts if s["status"] == "ready"),
                   "needsLocators": sum(1 for s in scripts if s["status"] == "needs-locators")},
    }


def build_spec(project: dict[str, str], feature_id: Optional[str] = None, quick: bool = False) -> dict[str, Any]:
    """Build and save the runnable Playwright project for a feature's APPROVED cases."""
    registry = _registry_of(feature_id)
    cases = _load_cases(project["id"], feature_id, "approved")
    if not cases:
        raise ValidationError("There are no approved test cases here yet. Approve test cases first; only approved ones go into the script.")
    feature_name = feature_name_of(project["name"], feature_id)
    connection = get_connection(feature_id)
    result = build_spec_bundle(
        registry=registry, feature_name=feature_name, base_url=connection.get("baseUrl", ""),
        login=(connection.get("logins") or [None])[0],
        # quick: the standard check lines, no AI wording, so a run starts right away
        provider=None if quick else LLMProviderFactory.get_default(), cases=cases,
    )
    write_bundle(bundle_dir_for(project["id"], feature_name), result["files"])
    return {
        "featureName": feature_name, "files": result["files"], "summary": result["summary"], "warnings": result["warnings"],
        "gaps": [{"stableCode": s["stableCode"], "title": s["title"], **u} for s in result["scripts"] for u in s["unresolved"]],
    }


def check_readiness(project: dict[str, str], feature_id: Optional[str] = None) -> dict[str, Any]:
    """Before a run: which approved cases the pipeline can actually run, and why not for the rest. No AI, nothing written."""
    registry = _registry_of(feature_id)
    cases = _load_cases(project["id"], feature_id, "approved")
    items = []
    for tc in cases:
        s = generate_script(registry, tc)
        reasons = [f'Step {u["stepNumber"]}: {u["reason"]}' for u in s["unresolved"]]
        items.append({"stableCode": tc.stableCode, "title": tc.title, "ready": not reasons, "reasons": reasons})
    ready = sum(1 for i in items if i["ready"])
    return {"total": len(items), "ready": ready, "needAttention": len(items) - ready, "cases": items}


def pipeline_output(project: dict[str, str], feature_id: Optional[str] = None) -> dict[str, Any]:
    """The raw output of each stage for a feature, unedited: the locator registry, the approved test cases as stored,
    and the generated script files exactly as they would be run."""
    import json
    from dataclasses import asdict

    registry = _registry_of(feature_id)
    cases = _load_cases(project["id"], feature_id, "approved")
    scripts = [generate_script(registry, tc) for tc in cases]
    return {
        "featureName": feature_name_of(project["name"], feature_id),
        "counts": {"screens": len(registry.screens), "elements": sum(len(x.elements) for x in registry.screens),
                   "testCases": len(cases), "scripts": len(scripts), "ready": sum(1 for x in scripts if x["status"] == "ready")},
        "locators": json.dumps(registry.model_dump(exclude_none=True), indent=2, ensure_ascii=False),
        "testCases": json.dumps([asdict(c) for c in cases], indent=2, ensure_ascii=False),
        "scripts": "\n\n".join(f"# ===== {x['fileName']} ({x['status']}) =====\n{x['code']}" for x in scripts),
    }
