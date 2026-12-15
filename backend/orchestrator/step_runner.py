"""
STEP RUNNER: runs ONE runtime agent and records what happened on its step (status, message, timing, output).
It never raises: an error becomes status 'failed' with a plain message.
Retries: up to agent.max_attempts (default 1). An agent that can call AI is NEVER retried automatically (cost).
"""
from __future__ import annotations

import traceback
from shared.utils.logger import logger
import time
from typing import Callable

from .store import now_iso
from .types import AgentContext, RuntimeAgent, error_message


def run_step(agent: RuntimeAgent, ctx: AgentContext, save: Callable[[], None]) -> str:
    state, run = ctx.state, ctx.run
    max_attempts = 1 if agent.uses_ai else (agent.max_attempts or 1)
    state.update(status="running", startedAt=now_iso(), finishedAt=None, waitingFor=None, message=None)
    save()
    t0 = time.monotonic()
    attempt = 0
    logger.info(f"[Pipeline] STEP START  {agent.name} ({agent.id})", {"runId": run["id"], "usesAI": agent.uses_ai})
    while True:
        attempt += 1
        state["attempts"] = state.get("attempts", 0) + 1
        try:
            outcome = agent.run(ctx)
            state["durationMs"] = int((time.monotonic() - t0) * 1000)
            state["message"] = outcome.get("message")
            if outcome["status"] == "waiting":
                state["status"] = "waiting"
                state["waitingFor"] = outcome["waitingFor"]
            else:
                state["status"] = outcome["status"]
                state["output"] = outcome.get("output")
                state["finishedAt"] = now_iso()
                if outcome.get("usedAI") and agent.id not in run["aiSteps"]:
                    run["aiSteps"].append(agent.id)
            save()
            logger.info(f"[Pipeline] STEP {outcome['status'].upper()}  {agent.name} ({agent.id}) in {state['durationMs']} ms: {state['message']}",
                        {"runId": run["id"], "output": outcome.get("output"), "waitingFor": outcome.get("waitingFor"), "usedAI": bool(outcome.get("usedAI"))})
            return outcome["status"]
        except Exception as e:  # noqa: BLE001
            logger.error(f"[Pipeline] step {agent.id} attempt {attempt}/{max_attempts} failed: {error_message(e)}", {"traceback": traceback.format_exc()})
            if attempt < max_attempts and not ctx.is_cancelled():
                state["message"] = f"Attempt {attempt} failed ({error_message(e)}). Trying again."
                save()
                continue
            state.update(status="failed", message=error_message(e), durationMs=int((time.monotonic() - t0) * 1000), finishedAt=now_iso())
            save()
            logger.error(f"[Pipeline] STEP FAILED  {agent.name} ({agent.id}) in {state['durationMs']} ms: {state['message']}", {"runId": run["id"]})
            return "failed"
