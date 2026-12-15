"""
THE ORCHESTRATOR (the supervisor of the runtime agents).
It owns the run: creates it, runs the LangGraph feature graph (which decides which agent goes next), pauses for people,
resumes, cancels, and keeps the record (store). Agents never call each other; they only do their job with their tools.
Work runs in background threads: callers get the run record at once and poll it.
"""
from __future__ import annotations

import traceback
from shared.utils.logger import logger
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Optional

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from shared.config import env
from shared.utils.errors import ConflictError, NotFoundError

from .agents import PIPELINE
from .graph import build_graph
from .store import RunStore, now_iso
from .types import DEFAULT_OPTIONS, AgentContext, RuntimeAgent, error_message
from .step_runner import run_step


def initial_steps(agents: list[RuntimeAgent]) -> list[dict[str, Any]]:
    return [{"id": a.id, "name": a.name, "stage": a.stage, "usesAI": a.uses_ai, "status": "pending", "attempts": 0} for a in agents]


def build_result(run: dict[str, Any]) -> dict[str, Any]:
    ex = next((s for s in run["steps"] if s["id"] == "execution"), None)
    out = ex.get("output") if ex and ex.get("status") == "succeeded" else None
    if not out or not out.get("testRunId"):
        verdict = "cancelled" if run["status"] == "cancelled" else "error" if ex and ex.get("status") == "failed" else "incomplete"
        return {"verdict": verdict}
    return {
        "verdict": "passed" if out.get("status") == "passed" else "cancelled" if out.get("status") == "cancelled" else "failed",
        "testRunId": out["testRunId"], "totals": out.get("totals"), "problems": out.get("problems"),
        "reportUrl": f"/api/projects/{run['projectId']}/automation/runs/{out['testRunId']}/report",
    }


class ProjectLocks:
    """One lock per project: two features of one project never run Playwright at the same time."""

    def __init__(self) -> None:
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def run(self, key: str, fn: Callable[[], Any]) -> Any:
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            return fn()


class Orchestrator:
    def __init__(self, *, tools: Any = None, store: Optional[RunStore] = None, agents: Optional[list[RuntimeAgent]] = None,
                 poll_s: float = 1.5, execution_timeout_s: float = 30 * 60, concurrency: int = 2,
                 on_thread_end: Optional[Callable[[], None]] = None):
        if tools is None:
            from .tools import RealTools

            tools = RealTools()
        self.tools = tools
        self.store = store or RunStore(env.projects_dir)
        self.agents = agents or PIPELINE
        self.poll_s = poll_s
        self.execution_timeout_s = execution_timeout_s
        self.concurrency = concurrency
        self.on_thread_end = on_thread_end
        self.locks = ProjectLocks()
        self._runs: dict[str, dict[str, Any]] = {}  # live run objects (runs being worked on by THIS process)
        self._active: dict[str, threading.Thread] = {}
        self._batches: list[threading.Thread] = []
        self._guard = threading.RLock()
        self.graph = build_graph(self.agents, run_agent=self._run_agent, finish=self._finish, route_info=self._route_info,
                                 checkpointer=InMemorySaver())

    # ------------------------------------------------------------------ graph callbacks
    def _save(self, run: dict[str, Any]) -> None:
        self.store.save(run)

    def _context(self, run: dict[str, Any], state: dict[str, Any]) -> AgentContext:
        def progress(message: str) -> None:
            state["message"] = message
            self._save(run)

        return AgentContext(
            run=run, state=state, project={"id": run["projectId"], "name": run["projectName"]}, options=run["options"], tools=self.tools,
            poll_s=self.poll_s, execution_timeout_s=self.execution_timeout_s,
            with_execution_lock=lambda fn: self.locks.run(run["projectId"], fn),
            is_cancelled=lambda: bool(run.get("cancelRequested")), progress=progress,
        )

    def _run_agent(self, run_id: str, agent: RuntimeAgent) -> str:
        run = self._runs[run_id]
        state = next(s for s in run["steps"] if s["id"] == agent.id)
        if state["status"] in ("succeeded", "skipped"):
            return state["status"]
        if run.get("cancelRequested"):
            return "cancelled"
        if run["status"] != "running":
            run.update(status="running", message=None)
            self._save(run)
        status = run_step(agent, self._context(run, state), lambda: self._save(run))
        if status == "waiting":
            run.update(status="waiting", message=state.get("message"))
            self._save(run)
        return status

    def _route_info(self, run_id: str) -> dict[str, Any]:
        run = self._runs[run_id]
        waiting = next((s for s in run["steps"] if s["status"] == "waiting"), None)
        return {"status": run["status"], "cancelRequested": bool(run.get("cancelRequested")),
                "stepStatus": {s["id"]: s["status"] for s in run["steps"]},
                "waitingFor": waiting.get("waitingFor") if waiting else None, "message": run.get("message")}

    def _finish(self, run_id: str) -> None:
        run = self._runs[run_id]
        failed = next((s for s in run["steps"] if s["status"] == "failed"), None)
        if run.get("cancelRequested"):
            status, message = "cancelled", "Cancelled."
        elif failed:
            status, message = "failed", f"{failed['name']} failed: {failed.get('message')}"
        else:
            run["status"] = "succeeded"
            r = build_result(run)
            status = "succeeded"
            t = r.get("totals") or {}
            message = ("All tests passed." if r["verdict"] == "passed" else
                       f"Finished: {t.get('failed', 0)} failed, {t.get('blocked', 0)} blocked of {t.get('cases', 0)}." if r["verdict"] == "failed" else None)
        run.update(status=status, message=message, finishedAt=now_iso())
        run["result"] = build_result(run)
        self._save(run)
        logger.info(f"[Pipeline] RUN {status.upper()}  {run.get('featureName') or ''}: {message}",
                    {"runId": run["id"], "totals": (run["result"] or {}).get("totals"),
                     "steps": {s_["id"]: s_["status"] for s_ in run["steps"]}})

    # ------------------------------------------------------------------ driving
    def _drive_sync(self, run: dict[str, Any]) -> None:
        config = {"configurable": {"thread_id": run["id"]}}
        try:
            snapshot = self.graph.get_state(config)
            paused = bool(getattr(snapshot, "interrupts", None)) or any(getattr(t, "interrupts", None) for t in getattr(snapshot, "tasks", ()) or ())
            run.update(status="running", message=None, finishedAt=None)
            self._save(run)
            if paused:
                self.graph.invoke(Command(resume=True), config)
            else:
                self.graph.invoke({"run_id": run["id"], "project_id": run["projectId"]}, config)
        except Exception as e:  # noqa: BLE001
            logger.error(f"[Pipeline] run {run['id']} failed: {error_message(e)}", {"traceback": traceback.format_exc()})
            run.update(status="failed", message=error_message(e), finishedAt=now_iso())
            self._save(run)
        finally:
            with self._guard:
                self._active.pop(run["id"], None)
            if self.on_thread_end:
                self.on_thread_end()

    def _drive(self, run: dict[str, Any], *, wait: bool = False) -> None:
        with self._guard:
            self._runs[run["id"]] = run
            if run["id"] in self._active:
                return
            t = threading.Thread(target=self._drive_sync, args=(run,), name=f"pipeline-{run['id'][:8]}", daemon=True)
            self._active[run["id"]] = t
        t.start()
        if wait:
            t.join()

    def _reconcile(self, run: dict[str, Any]) -> dict[str, Any]:
        """A saved run that says "running" but is not active in this process was cut off by a server restart."""
        if run["status"] in ("running", "queued") and run["id"] not in self._active:
            run["status"] = "failed"
            run["message"] = "The server restarted while this run was in progress. Press Retry to continue."
            for s in run["steps"]:
                if s["status"] == "running":
                    s.update(status="failed", message="Interrupted by a server restart.")
            self._save(run)
        return run

    def _create(self, project_id: str, document_id: str, feature_id: Optional[str] = None, options: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        ctx = self.tools.resolve_context(project_id, feature_id, document_id)
        now = now_iso()
        run = {
            "id": str(uuid.uuid4()), "projectId": project_id, "projectName": ctx["projectName"], "featureId": ctx.get("featureId"),
            "featureName": ctx["featureName"], "documentId": document_id, "options": {**DEFAULT_OPTIONS, **(options or {})},
            "status": "queued", "createdAt": now, "updatedAt": now, "steps": initial_steps(self.agents),
            "approvalGranted": False, "cancelRequested": False, "aiSteps": [],
        }
        self._save(run)
        return run

    def _must_find(self, project_id: str, run_id: str) -> dict[str, Any]:
        with self._guard:
            live = self._runs.get(run_id)
            if live is not None and live["projectId"] == project_id:
                return self._reconcile(live)
        run = self.store.find(project_id, run_id)
        if not run:
            raise NotFoundError(f"Pipeline run '{run_id}'")
        with self._guard:
            self._runs[run_id] = run
        return self._reconcile(run)

    # ------------------------------------------------------------------ public API
    def start(self, project_id: str, document_id: str, feature_id: Optional[str] = None, options: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Start the pipeline for one feature; returns at once (poll get)."""
        run = self._create(project_id, document_id, feature_id, options)
        self._drive(run)
        return run

    def start_and_wait(self, project_id: str, document_id: str, feature_id: Optional[str] = None, options: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Same as start, but waits until the run finishes or pauses (CLI and tests)."""
        run = self._create(project_id, document_id, feature_id, options)
        self._drive(run, wait=True)
        return run

    def start_batch(self, inputs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Several features of one project (project runner): at most `concurrency` at a time."""
        runs = [self._create(i["projectId"], i["documentId"], i.get("featureId"), i.get("options")) for i in inputs]
        for r in runs:
            with self._guard:
                self._runs[r["id"]] = r

        def batch() -> None:
            with ThreadPoolExecutor(max_workers=max(1, self.concurrency)) as pool:
                list(pool.map(lambda r: self._drive(r, wait=True), runs))

        t = threading.Thread(target=batch, name="pipeline-batch", daemon=True)
        with self._guard:
            self._batches.append(t)
        t.start()
        return runs

    def get(self, project_id: str, run_id: str) -> dict[str, Any]:
        return self._must_find(project_id, run_id)

    def list(self, project_id: str, feature_id: Optional[str] = None) -> list[dict[str, Any]]:
        out = []
        for r in self.store.list(project_id, feature_id):
            with self._guard:
                live = self._runs.get(r["id"])
            out.append(self._reconcile(live if live is not None else r))
        return out

    def resume(self, project_id: str, run_id: str, patch: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Continue a paused or failed run from the first unfinished agent (e.g. after the locator file was uploaded)."""
        run = self._must_find(project_id, run_id)
        if run["id"] in self._active:
            return run
        if run["status"] in ("succeeded", "cancelled"):
            raise ConflictError("This run is already finished.")
        if patch:
            run["options"] = {**run["options"], **patch}
        run["cancelRequested"] = False
        for s in run["steps"]:
            if s["status"] in ("failed", "waiting"):
                s["status"] = "pending"
        self._save(run)
        self._drive(run)
        return run

    def approve(self, project_id: str, run_id: str) -> dict[str, Any]:
        """The person pressed "Approve"."""
        run = self._must_find(project_id, run_id)
        run["approvalGranted"] = True
        self._save(run)
        return self.resume(project_id, run_id) if run["status"] == "waiting" and run["id"] not in self._active else run

    def cancel(self, project_id: str, run_id: str) -> dict[str, Any]:
        run = self._must_find(project_id, run_id)
        run["cancelRequested"] = True
        if run["id"] not in self._active and run["status"] in ("waiting", "failed"):
            run.update(status="cancelled", message="Cancelled.", finishedAt=now_iso())
        self._save(run)
        return run

    def idle(self, run_id: Optional[str] = None, timeout: float = 60) -> None:
        """Wait for background work (tests)."""
        if run_id:
            with self._guard:
                t = self._active.get(run_id)
            if t:
                t.join(timeout)
            return
        with self._guard:
            batches = list(self._batches)
        for b in batches:
            b.join(timeout)
        with self._guard:
            threads = list(self._active.values())
        for t in threads:
            t.join(timeout)


_singleton: Optional[Orchestrator] = None
_singleton_lock = threading.Lock()


def get_orchestrator() -> Orchestrator:
    global _singleton
    with _singleton_lock:
        if _singleton is None:
            from django.db import close_old_connections

            _singleton = Orchestrator(on_thread_end=close_old_connections)
        return _singleton

