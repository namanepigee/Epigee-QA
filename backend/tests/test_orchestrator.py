"""The orchestrator (LangGraph) with fake tools: no database, AI model or browser."""
from __future__ import annotations

import threading
import time

import pytest

from orchestrator import Orchestrator, describe_agents
from orchestrator.store import RunStore


class FakeTools:
    def __init__(self, registry=True, login=True, base_url="https://app.example.com", existing_cases=0, script_failures=0, run=None,
                 discover_error=None):
        self.calls = {"generate": 0, "approve": 0, "build": 0, "start": 0, "discover": 0}
        self.registry, self.login, self.base_url = registry, login, base_url
        self.cases, self.approved = existing_cases, 0
        self.script_failures = script_failures
        self.registry_at_generation = None
        self.run_over = run or {}
        self.discover_error = discover_error
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()
        self.generate_error = None

    def resolve_context(self, project_id, feature_id, document_id):
        return {"projectName": "Bank App", "featureId": feature_id or "f1", "featureName": "Login"}

    def locators_load(self, project_id):
        return {"source": "uploaded", "screens": 2, "elements": 9} if self.registry else None

    def locators_connection(self, project_id):
        return {"baseUrl": self.base_url, "hasLogin": self.login}

    def locators_discover(self, project_id):
        self.calls["discover"] += 1
        if self.discover_error:
            raise RuntimeError(self.discover_error)
        self.registry = True
        return {"status": "completed", "screens": [{"name": "Login", "path": "/", "elements": 5}], "elements": 5, "stats": {}, "notes": []}

    def test_cases_generate(self, document_id):
        self.calls["generate"] += 1
        if self.generate_error:
            raise RuntimeError(self.generate_error)
        self.registry_at_generation = self.registry
        self.cases, self.approved = 4, 0
        return {"testCasesGenerated": 4, "requirementsCreated": 2, "mode": "mock"}

    def test_cases_count(self, scope):
        return {"total": self.cases, "approved": self.approved, "pending": self.cases - self.approved}

    def test_cases_approve(self, scope):
        self.calls["approve"] += 1
        n = self.cases - self.approved
        self.approved = self.cases
        return {"approved": n}

    def test_cases_repair(self, project_id, feature_id):
        return {"fixed": 0, "changes": []}

    def scripts_build(self, project, feature_id, quick):
        self.calls["build"] += 1
        if self.script_failures > 0:
            self.script_failures -= 1
            raise RuntimeError("boom")
        return {"files": [1, 2, 3], "summary": {}, "warnings": [], "gaps": []}

    def execution_start(self, project, feature_id):
        with self.lock:
            self.calls["start"] += 1
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            n = self.calls["start"]
        time.sleep(0.02)
        return {"id": f"run-{n}"}

    def execution_get(self, project_id, run_id):
        rec = {"id": run_id, "status": "passed", "totals": {"cases": 4, "passed": 4, "failed": 0, "blocked": 0}, "cases": [], **self.run_over}
        if rec["status"] != "running":
            with self.lock:
                self.active = max(0, self.active - 1)
        return rec

    def execution_cancel(self, project_id, run_id):
        return None


@pytest.fixture
def store(tmp_path):
    return RunStore(tmp_path)


def make(f, store):
    return Orchestrator(tools=f, store=store, poll_s=0.001, execution_timeout_s=2)


AUTO = {"approval": "auto", "testEnvironmentConfirmed": True}


def test_pipeline_order_discovery_first_and_only_test_cases_use_ai():
    a = describe_agents()
    assert [x["id"] for x in a] == ["locators", "test-cases", "review", "scripts", "execution"]
    assert [x["id"] for x in a if x["usesAI"]] == ["test-cases"]


def step(run, step_id):
    return next(s for s in run["steps"] if s["id"] == step_id)


def test_happy_path_with_auto_approve(store):
    f = FakeTools()
    run = make(f, store).start_and_wait("p1", "d1", options=AUTO)
    assert run["status"] == "succeeded"
    assert all(s["status"] == "succeeded" for s in run["steps"])
    assert f.calls["generate"] == 1
    assert run["aiSteps"] == ["test-cases"]
    assert run["result"]["verdict"] == "passed"
    assert run["result"]["reportUrl"] == "/api/projects/p1/automation/runs/run-1/report"


def test_discovery_runs_before_the_ai_so_it_sees_the_real_elements(store):
    f = FakeTools(registry=False)
    run = make(f, store).start_and_wait("p1", "d1", options=AUTO)
    assert f.calls["discover"] == 1 and f.calls["generate"] == 1
    assert f.registry_at_generation is True  # locators existed when the AI was called
    assert step(run, "locators")["output"]["discovery"]["elements"] == 5
    assert step(run, "locators")["message"].startswith("Discovered 1 screens")
    assert run["status"] == "succeeded"


def test_existing_locators_are_reused_without_a_crawl(store):
    f = FakeTools(registry=True)
    run = make(f, store).start_and_wait("p1", "d1", options=AUTO)
    assert f.calls["discover"] == 0 and run["status"] == "succeeded"
    assert step(run, "locators")["output"]["reused"] is True


def test_rediscover_crawls_again_even_when_locators_exist(store):
    f = FakeTools(registry=True)
    make(f, store).start_and_wait("p1", "d1", options={**AUTO, "rediscover": True})
    assert f.calls["discover"] == 1


def test_locators_of_another_application_are_not_reused(store):
    f = FakeTools(registry=True)
    f.locators_connection = lambda pid: {"baseUrl": "https://new.example.com", "registryBaseUrl": "https://old.example.com", "hasLogin": True}
    make(f, store).start_and_wait("p1", "d1", options=AUTO)
    assert f.calls["discover"] == 1


def test_discovery_waits_for_the_test_environment_confirmation(store):
    f = FakeTools(registry=False)
    o = make(f, store)
    run = o.start_and_wait("p1", "d1", options={"approval": "auto"})
    s = step(run, "locators")
    assert run["status"] == "waiting" and s["waitingFor"] == "connection" and "TEST environment" in s["message"]
    assert f.calls["discover"] == 0 and f.calls["generate"] == 0
    o.resume("p1", run["id"], {"testEnvironmentConfirmed": True})
    o.idle(run["id"])
    assert o.get("p1", run["id"])["status"] == "succeeded" and f.calls["discover"] == 1


def test_missing_url_or_login_waits_at_the_first_step(store):
    run = make(FakeTools(login=False), store).start_and_wait("p1", "d1", options=AUTO)
    assert step(run, "locators")["status"] == "waiting" and step(run, "locators")["waitingFor"] == "connection"
    assert run["steps"][0]["id"] == "locators"
    run2 = make(FakeTools(base_url=""), store).start_and_wait("p1", "d1", options=AUTO)
    assert "application URL" in step(run2, "locators")["message"]


def test_failed_discovery_waits_then_resume_does_not_call_ai_before_it_worked(store):
    f = FakeTools(registry=False, discover_error="Sign-in failed: wrong password.")
    o = make(f, store)
    run = o.start_and_wait("p1", "d1", options=AUTO)
    assert run["status"] == "waiting" and step(run, "locators")["waitingFor"] == "locator-file"
    assert "Sign-in failed" in step(run, "locators")["message"]
    assert f.calls["generate"] == 0  # nothing is generated until discovery worked
    f.discover_error = None
    o.resume("p1", run["id"])
    o.idle(run["id"])
    assert o.get("p1", run["id"])["status"] == "succeeded"
    assert f.calls["generate"] == 1 and f.calls["discover"] == 2


def test_continue_without_locators_generates_from_the_brd(store):
    f = FakeTools(registry=False, discover_error="no route to host")
    o = make(f, store)
    run = o.start_and_wait("p1", "d1", options=AUTO)
    assert run["status"] == "waiting"
    o.resume("p1", run["id"], {"skipLocators": True})
    o.idle(run["id"])
    done = o.get("p1", run["id"])
    assert step(done, "locators")["status"] == "skipped"
    assert f.registry_at_generation is False and "No locators were available" in step(done, "test-cases")["message"]
    assert done["status"] == "succeeded"


def test_discovery_with_no_usable_elements_waits(store):
    f = FakeTools(registry=False)
    f.locators_discover = lambda project_id: {"status": "completed", "screens": [], "elements": 0, "stats": {}, "notes": []}
    run = make(f, store).start_and_wait("p1", "d1", options=AUTO)
    assert run["status"] == "waiting" and "no usable elements" in step(run, "locators")["message"]


def test_manual_approval_pauses_and_approve_continues(store):
    f = FakeTools()
    o = make(f, store)
    run = o.start_and_wait("p1", "d1", options={"testEnvironmentConfirmed": True})
    assert run["status"] == "waiting"
    assert step(run, "review")["waitingFor"] == "approval"
    assert f.calls["build"] == 0
    o.approve("p1", run["id"])
    o.idle(run["id"])
    assert o.get("p1", run["id"])["status"] == "succeeded"
    assert f.calls["approve"] == 1
    assert f.calls["generate"] == 1


def test_existing_cases_are_reused_unless_regenerate(store):
    f = FakeTools(existing_cases=3)
    run = make(f, store).start_and_wait("p1", "d1", options=AUTO)
    assert step(run, "test-cases")["status"] == "skipped"
    assert f.calls["generate"] == 0
    assert run["aiSteps"] == []
    g = FakeTools(existing_cases=3)
    run2 = make(g, store).start_and_wait("p1", "d1", options={**AUTO, "regenerate": True})
    assert g.calls["generate"] == 1
    assert run2["aiSteps"] == ["test-cases"]


def test_script_agent_retries_once_then_fails_and_retry_does_not_regenerate(store):
    f = FakeTools(script_failures=2)
    o = make(f, store)
    run = o.start_and_wait("p1", "d1", options=AUTO)
    assert run["status"] == "failed"
    assert step(run, "scripts")["status"] == "failed"
    assert f.calls["build"] == 2
    o.resume("p1", run["id"])
    o.idle(run["id"])
    assert o.get("p1", run["id"])["status"] == "succeeded"
    assert f.calls["generate"] == 1


def test_ai_agent_is_never_retried(store):
    f = FakeTools()
    f.generate_error = "quota"
    run = make(f, store).start_and_wait("p1", "d1", options=AUTO)
    assert run["status"] == "failed"
    assert f.calls["generate"] == 1


def test_failing_tests_are_a_result(store):
    f = FakeTools(run={"status": "failed", "totals": {"cases": 4, "passed": 3, "failed": 1, "blocked": 0},
                       "cases": [{"stableCode": "TC-1", "title": "x", "status": "failed", "error": "e"}]})
    run = make(f, store).start_and_wait("p1", "d1", options=AUTO)
    assert run["status"] == "succeeded"
    assert run["result"]["verdict"] == "failed"
    assert run["result"]["problems"][0]["stableCode"] == "TC-1"


def test_environment_error_during_execution_fails_the_run(store):
    f = FakeTools(run={"status": "error", "message": "browser missing"})
    run = make(f, store).start_and_wait("p1", "d1", options=AUTO)
    assert run["status"] == "failed"
    assert "browser missing" in run["message"]
    assert run["result"]["verdict"] == "error"


def test_cancel_while_waiting(store):
    o = make(FakeTools(login=False), store)
    run = o.start_and_wait("p1", "d1", options=AUTO)
    assert run["status"] == "waiting"
    assert o.cancel("p1", run["id"])["status"] == "cancelled"


def test_running_run_from_previous_process_is_shown_interrupted(store):
    f = FakeTools()
    run = Orchestrator(tools=f, store=store, poll_s=0.001).start_and_wait("p1", "d1", options=AUTO)
    saved = store.find("p1", run["id"])
    store.save({**saved, "status": "running"})
    seen = Orchestrator(tools=f, store=store, poll_s=0.001).get("p1", run["id"])
    assert seen["status"] == "failed"
    assert "restarted" in seen["message"]


def test_waiting_run_resumes_after_a_restart(store):
    f = FakeTools(login=False)
    run = make(f, store).start_and_wait("p1", "d1", options=AUTO)
    assert run["status"] == "waiting"
    f.login = True
    fresh = make(f, store)  # new process: the LangGraph checkpoint is gone, the run file is not
    fresh.resume("p1", run["id"])
    fresh.idle(run["id"])
    done = fresh.get("p1", run["id"])
    assert done["status"] == "succeeded" and f.calls["generate"] == 1


def test_one_json_file_per_run(store, tmp_path):
    run = make(FakeTools(), store).start_and_wait("p1", "d1", options=AUTO)
    folder = tmp_path / "p1" / "pipeline"
    assert (folder / f"{run['id']}.json").exists()
    assert len([p for p in folder.iterdir() if p.suffix == ".json"]) == 1


def test_batch_runs_features_together_but_execution_one_at_a_time(store):
    f = FakeTools()
    o = make(f, store)
    runs = o.start_batch([{"projectId": "p1", "documentId": "d1", "featureId": "f1", "options": AUTO},
                          {"projectId": "p1", "documentId": "d2", "featureId": "f2", "options": AUTO}])
    o.idle()
    assert len(runs) == 2
    assert all(r["status"] == "succeeded" for r in o.list("p1"))
    assert f.max_active == 1
