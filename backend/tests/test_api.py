"""The HTTP API on a real (test) PostgreSQL database with the mock AI provider: envelopes, validation, the review workflow."""
import io

import pytest
from django.test import Client

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def api(settings):
    from qa_engine.s03_test_generation import LLMProviderFactory
    from qa_engine.s03_test_generation.llm.providers.mock import MockLLMProvider
    LLMProviderFactory.set_custom_provider(MockLLMProvider())
    c = Client()
    yield c
    LLMProviderFactory.set_custom_provider(None)


def _post(c, url, body):
    return c.post(url, body, content_type="application/json")


def test_health_and_unknown_route(api):
    assert api.get("/api/health").json()["status"] == "ok"
    r = api.get("/api/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "ROUTE_NOT_FOUND"


def test_project_validation_uses_the_zod_error_shape(api):
    r = _post(api, "/api/projects", {"name": "B"})
    assert r.status_code == 400
    assert r.json()["error"]["details"]["fieldErrors"]["name"]


def test_upload_generate_review_export(api):
    pid = _post(api, "/api/projects", {"name": "Bank App"}).json()["data"]["id"]
    fid = _post(api, f"/api/projects/{pid}/features", {"name": "Login"}).json()["data"]["id"]
    f = io.BytesIO(b"REQ-1: The user must be able to log in.\nREQ-2: Wrong passwords show an error.\n")
    f.name = "brd.txt"
    up = api.post("/api/documents/upload", {"file": f, "projectId": pid, "featureId": fid, "title": "BRD"})
    assert up.status_code in (200, 201), up.content
    did = up.json()["data"]["document"]["id"]
    gen = _post(api, f"/api/documents/{did}/generate", {})
    assert gen.status_code == 200 and gen.json()["data"]["testCasesGenerated"] >= 1

    lst = api.get(f"/api/test-cases?projectId={pid}").json()["data"]
    case = lst["testCases"][0]
    assert lst["statusCounts"]["DRAFT"] == len(lst["testCases"]) and case["introducedInVersion"] == 1

    # edit -> new version; approve; regenerate keeps the approved baseline; edit after that still works (version numbering)
    edited = api.put(f"/api/test-cases/{case['id']}", {"title": "Edited"}, content_type="application/json").json()["data"]
    assert edited["currentVersion"] == 2
    assert api.patch(f"/api/test-cases/{case['id']}/status", {"status": "APPROVED"}, content_type="application/json").status_code == 200
    regen = _post(api, f"/api/test-cases/{case['id']}/regenerate", {}).json()["data"]
    assert regen["preservedApprovedVersion"] == 2 and regen["candidateDraftVersion"] == 3
    again = api.put(f"/api/test-cases/{case['id']}", {"title": "Edited again"}, content_type="application/json")
    assert again.status_code == 200 and again.json()["data"]["currentVersion"] == 4 and again.json()["data"]["status"] == "REVIEWED"

    bad = api.patch(f"/api/test-cases/{case['id']}/status", {"status": "NOPE"}, content_type="application/json")
    assert bad.status_code == 400

    xlsx = api.get(f"/api/test-cases/export/step4?projectId={pid}")
    assert xlsx.status_code == 200 and xlsx["Content-Type"].startswith("application/vnd.openxmlformats")
    contract = api.get(f"/api/test-cases/export/contract?projectId={pid}&documentId={did}")
    assert contract.status_code == 200 and contract.json()["data"]["schema_version"] == "1.0.0"


def test_connection_password_is_never_returned(api):
    pid = _post(api, "/api/projects", {"name": "Bank App"}).json()["data"]["id"]
    fid = _post(api, f"/api/projects/{pid}/features", {"name": "Login"}).json()["data"]["id"]
    url = f"/api/projects/{pid}/automation/connection?featureId={fid}"
    assert api.put(f"/api/projects/{pid}/automation/connection", {"baseUrl": "http://x", "logins": []}, content_type="application/json").status_code == 400
    bad = api.put(url, {"baseUrl": "ftp://x", "logins": []}, content_type="application/json")
    assert bad.status_code == 400
    r = api.put(url,
                {"baseUrl": "http://localhost:1", "logins": [{"role": "admin", "username": "qa", "password": "s3cret"}]},
                content_type="application/json")
    assert r.status_code == 200 and "s3cret" not in r.content.decode()
    assert r.json()["data"]["logins"][0]["hasPassword"] is True


def test_pipeline_options_are_validated(api):
    r = _post(api, "/api/projects/p/pipeline/runs", {"documentId": "d", "options": {"locatorSource": "bogus"}})
    assert r.status_code == 400
    assert api.get("/api/pipeline/agents").json()["data"][0]["id"] == "locators"


def test_discovery_output_returns_the_engine_files_untouched(api):
    import json
    from shared.config import env
    pid = _post(api, "/api/projects", {"name": "Proj"}).json()["data"]["id"]
    fid = _post(api, f"/api/projects/{pid}/features", {"name": "Login"}).json()["data"]["id"]
    folder = env.projects_dir / pid / "features" / fid / "discovery" / "pages"
    folder.mkdir(parents=True)
    doc = {"schema_version": "1.2", "page": {"url": "https://x.test/a", "title": "A", "page_type": "listing_table"},
           "elements": {"f1": {"tag": "button"}}, "states": [{"state_id": 1}], "transitions": []}
    (folder / "x_test_a_123.json").write_text(json.dumps(doc), encoding="utf-8")
    listed = api.get(f"/api/projects/{pid}/automation/discovery-output?featureId={fid}").json()["data"]
    assert listed[0]["file"] == "x_test_a_123.json" and listed[0]["elements"] == 1 and listed[0]["states"] == 1
    raw = api.get(f"/api/projects/{pid}/automation/discovery-output?featureId={fid}&file=x_test_a_123.json").json()["data"]
    assert raw == doc
    assert api.get(f"/api/projects/{pid}/automation/discovery-output?featureId={fid}&file=../../secret.json").status_code == 400


def _file(name, text):
    f = io.BytesIO(text.encode())
    f.name = name
    return f


def test_upload_brd_and_manual_together_makes_one_combined_document(api):
    from shared.db.models import UploadedDocument
    pid = _post(api, "/api/projects", {"name": "Proj"}).json()["data"]["id"]
    up = api.post("/api/documents/upload", {"brdFile": _file("brd.txt", "REQ-1: Daily limit is 50,000.\n"),
                                            "manualFile": _file("manual.txt", "Click Add, then type the limit in Daily limit field.\n"),
                                            "projectId": pid, "featureName": "Limits"})
    assert up.status_code in (200, 201), up.content
    doc = UploadedDocument.objects.get(id=up.json()["data"]["document"]["id"])
    assert doc.metadata["sourceType"] == "BRD_AND_MANUAL"
    assert [s["role"] for s in doc.metadata["sources"]] == ["BRD", "USER_MANUAL"]
    assert doc.raw_content.index("DOCUMENT 1 OF 2") < doc.raw_content.index("REQ-1") < doc.raw_content.index("DOCUMENT 2 OF 2") < doc.raw_content.index("Daily limit field")
    assert doc.version_number == 1 and "brd.txt" in doc.filename and "manual.txt" in doc.filename
    # the same pair again is recognised as identical to version 1
    again = api.post("/api/documents/upload", {"brdFile": _file("brd.txt", "REQ-1: Daily limit is 50,000.\n"),
                                               "manualFile": _file("manual.txt", "Click Add, then type the limit in Daily limit field.\n"),
                                               "projectId": pid, "featureName": "Limits"})
    assert again.json()["data"]["extraction"]["duplicateOfVersion"] == 1


def test_upload_needs_at_least_one_document_and_either_one_is_enough(api):
    from shared.db.models import UploadedDocument
    pid = _post(api, "/api/projects", {"name": "Proj"}).json()["data"]["id"]
    assert api.post("/api/documents/upload", {"projectId": pid, "featureName": "F"}).status_code == 400
    only_manual = api.post("/api/documents/upload", {"manualFile": _file("m.txt", "Click Add.\n"), "projectId": pid, "featureName": "F"})
    assert UploadedDocument.objects.get(id=only_manual.json()["data"]["document"]["id"]).metadata["sourceType"] == "USER_MANUAL"
    only_brd = api.post("/api/documents/upload", {"brdFile": _file("b.txt", "REQ-1: x\n"), "projectId": pid, "featureName": "G"})
    assert UploadedDocument.objects.get(id=only_brd.json()["data"]["document"]["id"]).metadata["sourceType"] == "BRD"


def test_prompt_for_both_documents_tells_the_ai_to_write_one_set():
    from qa_engine.s03_test_generation.generation.prompts.system_instruction import build_dynamic_user_prompt
    p = build_dynamic_user_prompt(document_title="T", document_content="=== DOCUMENT 1 OF 2: x ===", source_type="BRD_AND_MANUAL")
    assert "Derive every behaviour ONCE" in p and "ONE set of requirements and test cases" in p


def test_test_files_can_be_added_listed_and_removed(api):
    from django.core.files.uploadedfile import SimpleUploadedFile
    pid = _post(api, "/api/projects", {"name": "Proj"}).json()["data"]["id"]
    url = f"/api/projects/{pid}/automation/test-files"
    assert api.get(url).json()["data"] == []
    r = api.post(url, {"file": SimpleUploadedFile("statement 1.xlsx", b"abc")}, format="multipart")
    assert r.status_code == 200 and r.json()["data"] == {"name": "statement 1.xlsx", "size": 3}
    assert [f["name"] for f in api.get(url).json()["data"]] == ["statement 1.xlsx"]
    bad = api.post(url, {"file": SimpleUploadedFile("bad;name.xlsx", b"abc")}, format="multipart")
    assert bad.status_code == 400
    assert api.delete(f"{url}?name=statement%201.xlsx").status_code == 200
    assert api.get(url).json()["data"] == []


@pytest.mark.django_db(transaction=True)
def test_counts_and_lists_show_only_live_cases_of_the_open_feature(api):
    """Real run (2026-11-25): the Test cases tab said 59 while the dashboard said 20, because 39 replaced cases were counted too."""
    from shared.db.models import Feature, Project, TestCase
    project = Project.objects.create(name="counts")
    feat = Feature.objects.create(project=project, name="Upload")
    other = Feature.objects.create(project=project, name="Other")
    for i, st in enumerate(["APPROVED", "APPROVED", "DRAFT", "DEPRECATED", "DEPRECATED", "DEPRECATED"]):
        TestCase.objects.create(project=project, feature=feat, stable_code=f"TC-U-{i}", title=f"c{i}", status=st)
    TestCase.objects.create(project=project, feature=other, stable_code="TC-O-1", title="o", status="APPROVED")

    live = api.get(f"/api/test-cases?featureId={feat.id}&limit=100").json()["data"]
    assert live["pagination"]["total"] == 3 and len(live["testCases"]) == 3
    assert live["statusCounts"]["DEPRECATED"] == 3  # still reported, shown apart from the total
    old = api.get(f"/api/test-cases?featureId={feat.id}&status=DEPRECATED").json()["data"]
    assert old["pagination"]["total"] == 3
    features = api.get(f"/api/projects/{project.id}/features").json()["data"]
    assert {f["name"]: f["_count"]["testCases"] for f in features} == {"Upload": 3, "Other": 1}
    assert api.get(f"/api/projects/{project.id}").json()["data"]["_count"]["testCases"] == 4
    assert [p for p in api.get("/api/projects").json()["data"] if p["id"] == project.id][0]["_count"]["testCases"] == 4
