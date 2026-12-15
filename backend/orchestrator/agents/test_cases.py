"""
TEST-CASE AGENT (stage 03). THE ONLY AGENT THAT CALLS AN AI MODEL.
Goal: turn the uploaded requirements into validated, traceable test cases.
Decision rule:
 - the document already has test cases and `regenerate` is off  -> SKIP (no AI call, no cost)
 - otherwise                                                    -> call the LLM once (never retried automatically)
The Locator agent runs BEFORE this one, so the AI is given the real screens and elements of the application and its steps
name them. If locators are missing (the person chose to continue without them), the cases are still generated from the BRD and
the steps are matched later, when the scripts are built.
"""
from __future__ import annotations

from ..types import AgentContext, RuntimeAgent


def run(ctx: AgentContext) -> dict:
    scope = {"projectId": ctx.project["id"], "featureId": ctx.run.get("featureId"), "documentId": ctx.run["documentId"]}
    existing = ctx.tools.test_cases_count(scope)
    if existing["total"] > 0 and not ctx.options.get("regenerate"):
        return {"status": "skipped", "message": f"Reusing the {existing['total']} test cases already generated from this document (no AI call).",
                "output": {"reused": True, "total": existing["total"], "approved": existing["approved"]}}

    locator_file = ctx.tools.locators_load(ctx.run["featureId"])

    ctx.progress("Generating test cases with the AI model. This can take a few minutes...")
    generated = ctx.tools.test_cases_generate(ctx.run["documentId"])
    message = f"Generated {generated['testCasesGenerated']} test cases from {generated.get('requirementsCreated') or 0} requirements."
    if not locator_file:
        message += " No locators were available: steps will be matched to screen elements when the scripts are built."
    return {"status": "succeeded", "usedAI": True, "message": message,
            "output": {"generated": generated["testCasesGenerated"], "requirements": generated.get("requirementsCreated") or 0,
                       "mode": generated.get("mode"), "jobId": generated.get("jobId"), "withLocatorFile": bool(locator_file)}}


test_cases_agent = RuntimeAgent(
    id="test-cases", name="Test cases", stage="03-test-generation",
    goal="Turn the uploaded requirements (BRD / manual, DB schema, screenshots, and the discovered screens and elements) into validated test cases.",
    uses_ai=True, human_gate=False, tools=["countCases", "generateTestCases", "loadRegistry"], run=run, max_attempts=1,
)
