"""
EXECUTION AGENT (stage 05). No AI.
Goal: run the Playwright project against the real application and report passed / failed / blocked per test case.
One run per project at a time (lock). "Tests failed" is a RESULT; "the tests could not run" (no browser, bad login) is an ERROR.
"""
from __future__ import annotations

import time

from shared.utils.logger import logger
from ..types import AgentContext, RuntimeAgent


def run(ctx: AgentContext) -> dict:
    tools, project = ctx.tools, ctx.project

    def work() -> dict:
        started = tools.execution_start(project, ctx.run.get("featureId"))
        deadline = time.monotonic() + ctx.execution_timeout_s
        while True:
            if ctx.is_cancelled():
                tools.execution_cancel(project["id"], started["id"])
                return {"status": "succeeded", "message": "Cancelled while the tests were running.",
                        "output": {"testRunId": started["id"], "status": "cancelled"}}
            rec = tools.execution_get(project["id"], started["id"])
            if not rec:
                raise RuntimeError("The test run disappeared. Check the server logs.")
            if rec["status"] != "running":
                if rec["status"] == "error":
                    raise RuntimeError(rec.get("message") or "The tests could not run.")
                problems = [{k: c.get(k) for k in ("stableCode", "title", "status", "failedStep", "error", "reason") if c.get(k) is not None}
                            for c in rec.get("cases", []) if c["status"] != "passed"][:50]
                t = rec["totals"]
                for c in rec.get("cases", []):
                    logger.info(f"[TestResult] {c.get('stableCode')} {str(c.get('status')).upper():8} {c.get('title')}"
                                + ("" if c["status"] == "passed" else f" -> {str(c.get('error') or c.get('reason') or '')[:160]}"))
                message = ("The test run was cancelled." if rec["status"] == "cancelled"
                           else f"{t['passed']} passed, {t['failed']} failed, {t['blocked']} blocked (of {t['cases']}).")
                return {"status": "succeeded", "message": message,
                        "output": {"testRunId": rec["id"], "status": rec["status"], "totals": t, "durationMs": rec.get("durationMs"), "problems": problems}}
            if time.monotonic() > deadline:
                tools.execution_cancel(project["id"], started["id"])
                raise RuntimeError("The test run took too long and was stopped.")
            if rec.get("progress"):
                ctx.progress(f"Running tests: {rec['progress']['done']} of {rec['progress']['total']} finished.")
            time.sleep(ctx.poll_s)

    return ctx.with_execution_lock(work)


execution_agent = RuntimeAgent(
    id="execution", name="Run the tests", stage="05-test-execution",
    goal="Run the Playwright project and report the result of every test case.",
    uses_ai=False, human_gate=False, tools=["startTestRun", "getProjectRun", "cancelProjectRun"], run=run, max_attempts=1,
)
