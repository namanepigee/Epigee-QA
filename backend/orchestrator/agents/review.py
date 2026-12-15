"""
REVIEW AGENT (stage 03, review). A HUMAN GATE, no AI.
Goal: only test cases a person accepted become scripts.
Decision rule:
 - every case is already approved                  -> continue
 - approval 'auto', or the person pressed Approve  -> approve all pending cases, continue
 - otherwise                                       -> WAIT for the person (graph interrupt)
"""
from __future__ import annotations

from ..types import AgentContext, RuntimeAgent


def run(ctx: AgentContext) -> dict:
    scope = {"projectId": ctx.project["id"], "featureId": ctx.run.get("featureId"), "documentId": ctx.run["documentId"]}
    counts = ctx.tools.test_cases_count(scope)
    if counts["total"] == 0:
        raise RuntimeError("There are no test cases for this document. Check the document and generate again.")
    if counts["pending"] == 0:
        return {"status": "succeeded", "message": f"All {counts['approved']} test cases are approved.", "output": {"approved": counts["approved"]}}
    if ctx.options.get("approval") == "auto" or ctx.run.get("approvalGranted"):
        auto = ctx.options.get("approval") == "auto"
        res = ctx.tools.test_cases_approve({**scope, "reviewer": "Pipeline (auto-approve)" if auto else "Pipeline (approved by user)"})
        return {"status": "succeeded", "message": f"Approved {res['approved']} test cases{' automatically' if auto else ''}.",
                "output": {"approved": res["approved"] + counts["approved"], "by": "auto" if auto else "user"}}
    return {"status": "waiting", "waitingFor": "approval",
            "message": f"{counts['pending']} test cases are waiting for review. Review them on the Test cases tab, or approve them all here."}


review_agent = RuntimeAgent(
    id="review", name="Review and approve", stage="03-test-generation",
    goal="Make sure a person (or the auto-approve option) accepted the test cases before anything is automated.",
    uses_ai=False, human_gate=True, tools=["countCases", "approveCases"], run=run,
)
