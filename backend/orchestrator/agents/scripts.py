"""
SCRIPT AGENT (stage 04). No AI by default.
Goal: one runnable Playwright (pytest) project for all approved test cases of the feature. The generator is deterministic:
same input, same script. A step it cannot match to an element becomes a listed GAP (that test is reported blocked), never
a guess. With aiAssertions on, the LLM may only reword the check lines (costs tokens).
"""
from __future__ import annotations

from ..types import AgentContext, RuntimeAgent


def run(ctx: AgentContext) -> dict:
    # no AI: fix known kinds of bad test data (e.g. "SLA target 95 percent" typed into a whole-number field) before building
    repaired = ctx.tools.test_cases_repair(ctx.project["id"], ctx.run.get("featureId"))
    built = ctx.tools.scripts_build(ctx.project, ctx.run.get("featureId"), not ctx.options.get("aiAssertions"))
    gaps = len(built["gaps"])
    extra = f"; {gaps} steps could not be matched to an element and are listed as gaps" if gaps else ""
    fixed = f" Corrected the test data of {repaired['fixed']} step(s) (no AI)." if repaired.get("fixed") else ""
    return {"status": "succeeded", "usedAI": bool(ctx.options.get("aiAssertions")),
            "message": f"Generated {len(built['files'])} script files{extra}.{fixed}",
            "output": {"files": len(built["files"]), "gaps": gaps, "warnings": len(built["warnings"])}}


scripts_agent = RuntimeAgent(
    id="scripts", name="Playwright scripts", stage="04-script-generation",
    goal="Generate one runnable Playwright project from the approved test cases and the locator file.",
    uses_ai=False, human_gate=False, tools=["buildSpec"], run=run, max_attempts=2,
)
