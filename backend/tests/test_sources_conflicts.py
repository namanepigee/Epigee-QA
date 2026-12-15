"""Sources on every test case, conflicts between inputs (BRD vs screenshot) and the coverage matrix."""
import json

import pytest
from django.test import Client

from qa_engine.s03_test_generation.generation.contract_parser import parse_contract_response
from qa_engine.s03_test_generation.generation.sources import (
    apply_sources,
    canonical_source,
    inputs_line,
    is_document_side,
    normalize_conflicts,
    provided_from_metadata,
    provided_sources,
    renumber_conflicts,
    sources_from_tags,
)
from qa_engine.s03_test_generation.reports.coverage_matrix import compute_matrix, row_status


# ------------------------------------------------------------------------------------------------ pure logic
def test_provided_inputs_follow_the_priority_order():
    assert provided_sources("BRD") == ["BRD"]
    assert provided_sources("USER_MANUAL", has_screens=True) == ["User manual", "Screenshot"]
    assert provided_sources("BRD_AND_MANUAL", has_screens=True, has_db=True, has_use_cases=True) == ["BRD", "User manual", "Screenshot", "DB schema", "Use case"]
    assert provided_from_metadata({"sourceType": "BRD", "screenDesigns": [{"filename": "a.png"}], "dbSchema": "  "}) == ["BRD", "Screenshot"]


def test_source_names_are_recognised_in_any_spelling():
    assert canonical_source("screenshots") == "Screenshot"
    assert canonical_source("user_manual") == "User manual"
    assert canonical_source("Database Schema") == "DB schema"
    assert canonical_source("something else") is None


def test_inputs_line_names_what_is_missing():
    line = inputs_line(["BRD", "Screenshot"])
    assert "INPUTS PROVIDED: BRD, Screenshot" in line and "DB schema" in line and "Use case" in line and "User manual" not in line.split("NOT provided")[1]


def _case(**kw):
    return {"stableCode": "TC-1", "title": "t", "tags": ["negative"], **kw}


def test_every_case_gets_source_tags_from_the_inputs_that_exist():
    root = {"testCases": [_case(sources=["BRD", "screenshots"]), _case(sources=["DB schema", "Use case"]), _case(), _case(sources="Screenshot")]}
    apply_sources(root, ["BRD", "Screenshot"])
    tags = [sorted(t for t in c["tags"] if t.startswith("source:")) for c in root["testCases"]]
    assert tags[0] == ["source:BRD", "source:Screenshot"]
    assert tags[1] == ["source:BRD"]  # inputs that were not uploaded are dropped; the document is the fallback
    assert tags[2] == ["source:BRD"]  # a case that names no source is never left empty
    assert tags[3] == ["source:Screenshot"]
    assert "negative" in root["testCases"][0]["tags"] and "sources" not in root["testCases"][0]


def test_conflict_tags_need_a_real_conflict_and_a_provided_input():
    root = {"conflicts": [{"id": "C-01", "item": "Close control", "documentSays": "A Close button", "otherSource": "Screenshot", "otherSays": "An X icon"},
                          {"id": "C-02", "item": "Ghost", "documentSays": "a", "otherSource": "DB schema", "otherSays": "b"}],
            "testCases": [_case(sources=["BRD"], conflict="C-01"), _case(sources=["Screenshot"], conflict="c-01"), _case(sources=["BRD"], conflict="C-09")]}
    apply_sources(root, ["BRD", "Screenshot"])
    assert [c["id"] for c in root["conflicts"]] == ["C-01"]  # C-02 names the DB schema, which was not uploaded
    assert [t for t in root["testCases"][0]["tags"] if t.startswith("conflict:")] == ["conflict:C-01"]
    assert [t for t in root["testCases"][1]["tags"] if t.startswith("conflict:")] == ["conflict:C-01"]
    assert not [t for t in root["testCases"][2]["tags"] if t.startswith("conflict:")]  # unknown id: tag dropped


def test_conflict_without_content_is_ignored_and_ids_are_made_unique():
    out = normalize_conflicts([{"id": "C-01", "item": "A", "documentSays": "x", "otherSays": "y"}, {"id": "C-01", "item": "B", "documentSays": "x"},
                               {"item": "", "documentSays": "x"}, "junk"], ["BRD", "Screenshot"])
    assert [c["id"] for c in out] == ["C-01", "C-02"] and out[0]["documentSource"] == "BRD" and out[0]["otherSource"] == "Screenshot"


def test_sides_of_a_conflict():
    assert is_document_side(["BRD", "User manual"], "Screenshot")
    assert is_document_side(["BRD", "Screenshot"], "Screenshot")  # backed by the document too
    assert not is_document_side(["Screenshot"], "Screenshot")


def test_conflicts_from_several_calls_get_unique_ids_and_tags_follow():
    a = ([{"id": "C-01", "item": "Close", "otherSource": "Screenshot", "documentSays": "x", "otherSays": "y"}], [{"tags": ["conflict:C-01", "source:BRD"]}])
    b = ([{"id": "C-01", "item": "Save", "otherSource": "Screenshot", "documentSays": "x", "otherSays": "y"},
          {"id": "C-02", "item": "close", "otherSource": "Screenshot", "documentSays": "x", "otherSays": "y"}],
         [{"tags": ["conflict:C-01"]}, {"tags": ["conflict:C-02"]}])
    merged, cases = renumber_conflicts([a, b])
    assert [c["id"] for c in merged] == ["C-01", "C-02"]
    assert cases[0][0]["tags"] == ["conflict:C-01", "source:BRD"]
    assert cases[1][0]["tags"] == ["conflict:C-02"]  # 'Save' became C-02
    assert cases[1][1]["tags"] == ["conflict:C-01"]  # the same item (Close) reported twice is one conflict


def test_row_status_rules():
    p = ["BRD", "Screenshot"]
    assert row_status(p, {"BRD", "Screenshot"}, 2, False) == "COVERED"
    assert row_status(p, {"BRD"}, 1, False) == "NOT_VISIBLE_IN_SCREENSHOTS"
    assert row_status(p, {"Screenshot"}, 1, False) == "NOT_IN_DOCUMENT"
    assert row_status(p, set(), 0, False) == "NOT_COVERED"
    assert row_status(p, {"BRD", "Screenshot"}, 2, True) == "CONFLICT"
    assert row_status(["BRD"], {"BRD"}, 1, False) == "COVERED"  # no screenshots uploaded: nothing to compare with


def test_matrix_counts_cases_per_input_and_source_combination():
    cases = [{"stableCode": f"TC-{i}", "title": "", "status": "DRAFT", "tags": t, "sources": s, "conflictIds": c, "requirementCodes": ["REQ-1"]}
             for i, (t, s, c) in enumerate([
                 (["item:i-01"], ["BRD", "Screenshot"], []), (["item:i-01"], ["BRD", "Screenshot"], []),
                 (["item:i-02"], ["BRD"], []), (["item:i-03"], ["Screenshot"], []), (["item:i-04"], ["BRD"], ["C-01"]),
                 (["item:i-04"], ["Screenshot"], ["C-01"]), (["other"], ["BRD"], [])])]
    rows = [{"id": f"I-0{n}", "label": f"item {n}", "kind": "rule", "requirementCode": "REQ-1", "itemTag": f"item:i-0{n}"} for n in (1, 2, 3, 4, 5)]
    m = compute_matrix(provided=["BRD", "Screenshot"], rows=rows, cases=cases, conflicts=[{"id": "C-01", "status": "OPEN"}], granularity="scenario")
    status = {r["id"]: r["status"] for r in m["rows"]}
    assert status == {"I-01": "COVERED", "I-02": "NOT_VISIBLE_IN_SCREENSHOTS", "I-03": "NOT_IN_DOCUMENT", "I-04": "CONFLICT", "I-05": "NOT_COVERED"}
    assert m["rows"][0]["counts"] == {"BRD": 2, "Screenshot": 2}
    assert m["summary"]["unassignedCases"] == ["TC-6"] and m["summary"]["conflicts"] == {"open": 1, "resolved": 0}
    assert {tuple(s["sources"]): s["count"] for s in m["summary"]["bySource"]} == {("BRD", "Screenshot"): 2, ("BRD",): 3, ("Screenshot",): 2}
    assert [i["key"] for i in m["inputs"] if i["provided"]] == ["BRD", "Screenshot"]
    resolved = compute_matrix(provided=["BRD", "Screenshot"], rows=rows, cases=cases, conflicts=[{"id": "C-01", "status": "RESOLVED"}], granularity="scenario")
    assert {r["id"]: r["status"] for r in resolved["rows"]}["I-04"] == "COVERED"  # decided: no longer an open conflict


# ------------------------------------------------------------------------------------------------ the reply of the model
def _step(action, text, **kw):
    return {"action": action, "description": text, **kw}


REPLY = {
    "inventory": [{"id": f"I-0{n}", "requirementCode": "REQ-001", "kind": "ui", "statement": s} for n, s in
                  enumerate(["Login button exists", "Close control on the dialog", "Audit log is written", "Promo code field"], 1)],
    "requirements": [{"requirementCode": "REQ-001", "category": "Login", "summary": "Login screen", "priority": "High"}],
    "conflicts": [{"id": "C-01", "item": "Close control on the dialog", "requirementCode": "REQ-001", "documentSource": "BRD", "documentSays": "A button labelled Close",
                   "otherSource": "Screenshot", "otherSays": "An X icon with no label"},
                  {"id": "C-07", "item": "Imaginary", "documentSays": "a", "otherSource": "Use case", "otherSays": "b"}],
    "testCases": [
        {"stableCode": "TC-LOG-001", "requirementCodes": ["REQ-001"], "title": "Login button is shown", "type": "UI", "priority": "P1", "tags": ["item:I-01"],
         "sources": ["BRD", "Screenshot"], "expectedResult": "Visible", "steps": [_step("navigate", "Open login", inputData="/login"), _step("assert", "Login button visible")]},
        {"stableCode": "TC-LOG-002", "requirementCodes": ["REQ-001"], "title": "Dialog has a Close button (BRD)", "type": "UI", "priority": "P1", "tags": ["item:I-02"],
         "sources": ["BRD"], "conflict": "C-01", "expectedResult": "Close button", "steps": [_step("click", "Open dialog"), _step("assert", "Close button visible")]},
        {"stableCode": "TC-LOG-003", "requirementCodes": ["REQ-001"], "title": "Dialog has an X icon (screenshot)", "type": "UI", "priority": "P1", "tags": ["item:I-02"],
         "sources": ["Screenshot"], "conflict": "C-01", "expectedResult": "X icon", "steps": [_step("click", "Open dialog"), _step("assert", "X icon visible")]},
        {"stableCode": "TC-LOG-004", "requirementCodes": ["REQ-001"], "title": "Audit entry written on login", "type": "E2E", "priority": "P2", "tags": ["item:I-03"],
         "sources": ["BRD", "Use case"], "expectedResult": "Logged", "steps": [_step("click", "Sign in"), _step("assert", "Audit entry exists")]},
        {"stableCode": "TC-LOG-005", "requirementCodes": ["REQ-001"], "title": "Promo code field is shown", "type": "UI", "priority": "P3", "tags": ["item:I-04"],
         "sources": ["Screenshot"], "expectedResult": "Visible", "steps": [_step("navigate", "Open", inputData="/login"), _step("assert", "Promo field visible")]},
    ],
}


def _provider():
    from qa_engine.s03_test_generation.llm.providers.base import TwoPassProvider

    class Scripted(TwoPassProvider):
        provider_name, model_name = "scripted", "scripted-1"

        def __init__(self):
            super().__init__()
            self.active_model = "scripted-1"
            self.calls = []

        def execute_with_retry(self, prompt, system_instruction=None, image_parts=None):
            self.calls.append((prompt, system_instruction))
            return json.dumps(REPLY)

    return Scripted()


def test_parser_turns_sources_and_conflicts_into_tags_and_a_conflict_list():
    out = parse_contract_response(json.dumps(REPLY), {"projectId": "p", "documentId": "d"}, "m", None, provided=["BRD", "Screenshot"])
    assert out.success, out.errors
    by = {tc.stableCode: tc for tc in out.contract.testCases}
    assert sources_from_tags(by["TC-LOG-001"].tags) == ["BRD", "Screenshot"]
    assert sources_from_tags(by["TC-LOG-004"].tags) == ["BRD"]  # "Use case" was not uploaded
    assert "conflict:C-01" in by["TC-LOG-002"].tags and "conflict:C-01" in by["TC-LOG-003"].tags
    assert [c.id for c in out.contract.conflicts] == ["C-01"]  # C-07 names an input that does not exist
    # without the list of provided inputs the extras are ignored and the old behaviour is unchanged
    plain = parse_contract_response(json.dumps(REPLY), {"projectId": "p", "documentId": "d"}, "m", None)
    assert plain.success and plain.contract.conflicts is None


# ------------------------------------------------------------------------------------------------ the whole flow on the database
@pytest.fixture
def flow():
    from qa_engine.s03_test_generation import LLMProviderFactory
    from shared.db.models import Feature, Project, UploadedDocument

    provider = _provider()
    LLMProviderFactory.set_custom_provider(provider)
    project = Project.objects.create(name="Bank")
    feature = Feature.objects.create(project=project, name="Login")
    doc = UploadedDocument.objects.create(project=project, feature=feature, title="BRD", raw_content="REQ-001 The login dialog has a Close button.",
                                          metadata={"sourceType": "BRD", "screenDesigns": [{"filename": "login.png", "description": "Login dialog"}]})
    yield Client(), project, feature, doc, provider
    LLMProviderFactory.set_custom_provider(None)


@pytest.mark.django_db(transaction=True)
def test_generation_saves_sources_and_conflicts_and_the_prompt_asks_for_them(flow):
    api, project, feature, doc, provider = flow
    r = api.post(f"/api/documents/{doc.id}/generate", {}, content_type="application/json")
    assert r.status_code == 200, r.content
    prompt, system = provider.calls[0]
    assert "INPUTS PROVIDED: BRD, Screenshot." in prompt and "Use case" in prompt.split("NOT provided")[1]
    assert "PRIORITY ORDER" in system and '"sources"' in system and '"conflicts"' in system

    cases = api.get(f"/api/test-cases?projectId={project.id}&limit=100").json()["data"]["testCases"]
    by = {c["title"]: c for c in cases}
    assert by["Login button is shown"]["sources"] == ["BRD", "Screenshot"]
    assert by["Audit entry written on login"]["sources"] == ["BRD"]
    assert by["Promo code field is shown"]["sources"] == ["Screenshot"]
    assert by["Dialog has an X icon (screenshot)"]["conflictIds"] == ["C-01"]

    c = api.get(f"/api/test-cases/conflicts?projectId={project.id}&featureId={feature.id}").json()["data"]
    assert c["open"] == 1 and c["resolved"] == 0 and len(c["conflicts"]) == 1
    conflict = c["conflicts"][0]
    assert conflict["documentSays"] == "A button labelled Close" and conflict["otherSays"] == "An X icon with no label"
    assert {x["title"]: x["side"] for x in conflict["cases"]} == {"Dialog has a Close button (BRD)": "document", "Dialog has an X icon (screenshot)": "other"}


@pytest.mark.django_db(transaction=True)
def test_a_person_decides_a_conflict_and_can_undo_it(flow):
    api, project, feature, doc, _ = flow
    api.post(f"/api/documents/{doc.id}/generate", {}, content_type="application/json")

    def decide(decision, cid="C-01"):
        return api.post("/api/test-cases/conflicts/resolve", {"documentId": doc.id, "conflictId": cid, "decision": decision}, content_type="application/json")

    def live_titles():
        cs = api.get(f"/api/test-cases?projectId={project.id}&limit=100").json()["data"]["testCases"]
        return {c["title"] for c in cs}

    assert "Dialog has an X icon (screenshot)" in live_titles()
    r = decide("DOCUMENT")
    assert r.status_code == 200 and r.json()["data"]["status"] == "RESOLVED" and r.json()["data"]["decision"] == "DOCUMENT"
    assert "Dialog has an X icon (screenshot)" not in live_titles() and "Dialog has a Close button (BRD)" in live_titles()
    dropped = {c["title"]: c for c in r.json()["data"]["cases"]}["Dialog has an X icon (screenshot)"]
    assert dropped["dropped"] and dropped["status"] == "DEPRECATED"

    r = decide("OTHER")  # changing your mind starts from both versions
    assert "Dialog has an X icon (screenshot)" in live_titles() and "Dialog has a Close button (BRD)" not in live_titles()
    r = decide("REOPEN")
    assert r.json()["data"]["status"] == "OPEN" and {"Dialog has an X icon (screenshot)", "Dialog has a Close button (BRD)"} <= live_titles()

    assert decide("MAYBE").status_code == 400
    assert decide("DOCUMENT", "C-99").status_code == 404
    assert api.post("/api/test-cases/conflicts/resolve", {"decision": "DOCUMENT"}, content_type="application/json").status_code == 400


@pytest.mark.django_db(transaction=True)
def test_coverage_matrix_for_the_uploaded_inputs(flow):
    api, project, feature, doc, _ = flow
    api.post(f"/api/documents/{doc.id}/generate", {}, content_type="application/json")
    m = api.get(f"/api/test-cases/coverage-matrix?projectId={project.id}&featureId={feature.id}").json()["data"]
    assert m["documentId"] == doc.id and m["versionNumber"] == 1 and m["granularity"] == "scenario"
    assert [i["key"] for i in m["inputs"] if i["provided"]] == ["BRD", "Screenshot"]
    rows = {r["id"]: r for r in m["rows"]}
    assert rows["I-01"]["status"] == "COVERED" and rows["I-01"]["counts"] == {"BRD": 1, "Screenshot": 1}
    assert rows["I-02"]["status"] == "CONFLICT" and rows["I-02"]["conflictIds"] == ["C-01"]
    assert rows["I-03"]["status"] == "NOT_VISIBLE_IN_SCREENSHOTS"
    assert rows["I-04"]["status"] == "NOT_IN_DOCUMENT"
    s = m["summary"]
    assert s["cases"] == 5 and s["conflicts"] == {"open": 1, "resolved": 0}
    assert {tuple(x["sources"]): x["count"] for x in s["bySource"]} == {("BRD", "Screenshot"): 1, ("BRD",): 2, ("Screenshot",): 2}

    api.post("/api/test-cases/conflicts/resolve", {"documentId": doc.id, "conflictId": "C-01", "decision": "OTHER"}, content_type="application/json")
    m2 = api.get(f"/api/test-cases/coverage-matrix?projectId={project.id}&documentId={doc.id}").json()["data"]
    assert {r["id"]: r["status"] for r in m2["rows"]}["I-02"] == "NOT_IN_DOCUMENT"  # only the screenshot version is left
    assert m2["summary"]["conflicts"] == {"open": 0, "resolved": 1} and m2["summary"]["cases"] == 4
    assert api.get("/api/test-cases/coverage-matrix").status_code == 400


@pytest.mark.django_db(transaction=True)
def test_matrix_and_conflicts_are_empty_before_anything_is_generated():
    from shared.db.models import Project
    p = Project.objects.create(name="Empty")
    api = Client()
    m = api.get(f"/api/test-cases/coverage-matrix?projectId={p.id}").json()["data"]
    assert m["rows"] == [] and m["documentId"] is None
    assert api.get(f"/api/test-cases/conflicts?projectId={p.id}").json()["data"] == {"conflicts": [], "open": 0, "resolved": 0}


@pytest.mark.django_db(transaction=True)
def test_two_pass_generation_joins_conflicts_from_every_group(flow, monkeypatch):
    """The default pipeline asks the model in several groups; each group numbers its own conflicts, the merge makes them one list."""
    import dataclasses

    from qa_engine.s03_test_generation.generation.two_pass import INVENTORY_SYSTEM_INSTRUCTION
    from qa_engine.s03_test_generation.llm.providers import base as base_module

    api, project, feature, doc, provider = flow
    monkeypatch.setattr(base_module, "env", dataclasses.replace(base_module.env, GEN_TWO_PASS="true", GEN_ITEMS_PER_CALL=2))
    inventory = {"requirements": REPLY["requirements"], "items": [{k: v for k, v in i.items()} for i in REPLY["inventory"]]}

    def execute(prompt, system_instruction=None, image_parts=None):
        provider.calls.append((prompt, system_instruction))
        return json.dumps(inventory if system_instruction == INVENTORY_SYSTEM_INSTRUCTION else REPLY)

    monkeypatch.setattr(provider, "execute_with_retry", execute)
    assert api.post(f"/api/documents/{doc.id}/generate", {}, content_type="application/json").status_code == 200
    assert len(provider.calls) == 3  # the inventory + two groups of two items
    c = api.get(f"/api/test-cases/conflicts?projectId={project.id}").json()["data"]
    assert [x["id"] for x in c["conflicts"]] == ["C-01"] and c["open"] == 1  # reported by both groups, still one conflict
    cases = api.get(f"/api/test-cases?projectId={project.id}&limit=100").json()["data"]["testCases"]
    assert len(cases) == 5 and all(x["sources"] for x in cases)


def test_text_check_adds_user_manual_when_model_only_said_screenshot():
    from qa_engine.s03_test_generation.generation.sources import apply_sources

    doc = "To add a cash entry, open the Cash Tracker screen and click Add Entry. Enter the amount and select the category."
    root = {"testCases": [
        {"title": "Add cash entry", "description": "Click Add Entry on the Cash Tracker screen, enter the amount and select the category",
         "sources": ["Screenshot"], "tags": []},
        {"title": "Footer logo shown", "description": "Company logo appears bottom right", "sources": ["Screenshot"], "tags": []}]}
    apply_sources(root, ["User manual", "Screenshot"], doc)
    assert {"source:User manual", "source:Screenshot"} <= set(root["testCases"][0]["tags"])
    assert "source:User manual" not in root["testCases"][1]["tags"]
