"""Stage 03 pure logic: Test Contract v1, AI-output normalizer and parser, scenarios, incremental BRD diff."""
import copy
import json

from qa_engine.s03_test_generation.generation.contract_normalizer import normalize_contract_enums
from qa_engine.s03_test_generation.generation.contract_parser import extract_json_text, parse_contract_response, salvage_truncated_json
from qa_engine.s03_test_generation.generation.incremental import assign_new_codes, compute_brd_diff, sanitize_impacted
from qa_engine.s03_test_generation.generation.scenarios import normalize_scenarios
from shared.contracts import validate_test_contract


def test_valid_fixture_passes_contract(fixture_json):
    v = validate_test_contract(fixture_json("valid-contract.fixture.json"))
    assert v.success, v.errors
    assert v.data.testCases and v.data.requirements


def test_case_linked_to_unknown_requirement_is_rejected(fixture_json):
    c = fixture_json("valid-contract.fixture.json")
    c["testCases"][0]["requirementCodes"] = ["REQ-DOES-NOT-EXIST"]
    v = validate_test_contract(c)
    assert not v.success
    assert any("REQ-DOES-NOT-EXIST" in e for e in v.errors)


def test_case_without_steps_is_rejected(fixture_json):
    c = fixture_json("valid-contract.fixture.json")
    c["testCases"][0]["steps"] = []
    assert not validate_test_contract(c).success


def test_normalizer_repairs_enum_spellings(fixture_json):
    c = fixture_json("valid-contract.fixture.json")
    tc = c["testCases"][0]
    tc["priority"], tc["type"] = "p1", "e2e"
    tc["steps"][0]["action"] = "Click"
    normalize_contract_enums(c)
    assert (tc["priority"], tc["type"], tc["steps"][0]["action"]) == ("P1", "E2E", "click")
    assert validate_test_contract(c).success


def test_extract_json_from_fenced_reply():
    assert json.loads(extract_json_text('Sure!\n```json\n{"a": 1}\n```\nthanks')) == {"a": 1}


def test_salvage_truncated_json_closes_brackets():
    fixed = salvage_truncated_json('{"testCases": [{"id": "a"}, {"id": "b", "title": "cut of')
    assert fixed is not None
    assert json.loads(fixed)["testCases"][0]["id"] == "a"


def test_parse_contract_response_round_trip(fixture_json):
    c = fixture_json("valid-contract.fixture.json")
    ids = {"projectId": c["metadata"]["projectId"], "documentId": c["metadata"].get("documentId") or "doc-1"}
    out = parse_contract_response("```json\n" + json.dumps(c) + "\n```", ids, "test-model")
    data = out if isinstance(out, dict) else getattr(out, "data", out)
    assert data is not None


def test_scenarios_normalized():
    out = normalize_scenarios([{"id": "I-01", "statement": "Admin can log in", "kind": "Role"}, {"id": "I-01", "statement": "Dup id"},
                               {"statement": ""}, "junk", None])
    assert [s["id"] for s in out] == ["I-01", "I-02"]
    assert out[0]["kind"] == "role"


def test_brd_diff_finds_added_and_removed_lines():
    d = compute_brd_diff("REQ-1 login\nREQ-2 logout\n", "REQ-1 login\nREQ-3 reset password\n")
    added = getattr(d, "added", None) or d["added"]
    removed = getattr(d, "removed", None) or d["removed"]
    assert any("REQ-3" in l for l in added) and any("REQ-2" in l for l in removed)


def test_incremental_codes_never_collide():
    out = assign_new_codes([{"stableCode": "TC-LOGIN-001"}, {"stableCode": "TC-LOGIN-002"}], ["TC-LOGIN-001", "TC-LOGIN-002"])
    codes = [c["stableCode"] for c in out]
    assert len(set(codes)) == 2 and not set(codes) & {"TC-LOGIN-001", "TC-LOGIN-002"}


def test_impacted_list_keeps_only_existing_codes():
    out = sanitize_impacted([{"stableCode": "TC-1", "reason": "changed"}, {"stableCode": "TC-404", "reason": "x"}, "junk"], {"TC-1"})
    assert [o["stableCode"] for o in out] == ["TC-1"]


import pytest  # noqa: E402


@pytest.mark.django_db(transaction=True)
def test_generating_again_from_the_same_document_retires_the_earlier_suite(fixture_json):
    """Real run (2026-11-25): 'generate again' left the old approved cases live next to the new ones, so a feature ran two suites
    (36 cases) and the old ones, built from a wrong registry, all blocked."""
    from qa_engine.s03_test_generation.generation.ai_generation import AIGenerationService
    from qa_engine.s03_test_generation.llm.types import GenerateResult
    from shared.contracts import TestContractV1
    from shared.db.models import Feature, Project, TestCase, UploadedDocument

    project = Project.objects.create(name="regen")
    feat = Feature.objects.create(project=project, name="Cash")
    doc = UploadedDocument.objects.create(project=project, feature=feat, title="BRD", raw_content="Some requirements text.")

    class Fake:
        model_name = "fake"

        def __init__(self, prefix):
            self.prefix = prefix

        def generate_test_cases(self, options):
            c = fixture_json("valid-contract.fixture.json")
            for i, tc in enumerate(c["testCases"]):
                tc["stableCode"] = f"{self.prefix}-{i + 1:03d}"
            return GenerateResult(contract=TestContractV1.model_validate(c), model_used="fake", execution_duration_ms=1, repair_attempts=0)

    AIGenerationService(Fake("TC-OLD")).generate_from_document(doc.id)
    TestCase.objects.filter(feature=feat).update(status="APPROVED")
    old = TestCase.objects.filter(feature=feat, stable_code__startswith="TC-OLD").count()
    assert old > 0
    AIGenerationService(Fake("TC-NEW")).generate_from_document(doc.id)

    assert TestCase.objects.filter(feature=feat, stable_code__startswith="TC-OLD", status="DEPRECATED").count() == old
    assert not TestCase.objects.filter(feature=feat, stable_code__startswith="TC-OLD").exclude(status="DEPRECATED").exists()
    assert TestCase.objects.filter(feature=feat, stable_code__startswith="TC-NEW").exclude(status="DEPRECATED").count() == old


@pytest.mark.django_db(transaction=True)
def test_a_case_retired_earlier_is_live_again_when_a_later_generation_writes_the_same_code(fixture_json):
    """Real run (2026-11-25): 24 of 31 regenerated cases kept the DEPRECATED status of the earlier suite, so only 7 ran."""
    from qa_engine.s03_test_generation.generation.ai_generation import AIGenerationService
    from qa_engine.s03_test_generation.llm.types import GenerateResult
    from shared.contracts import TestContractV1
    from shared.db.models import Feature, Project, TestCase, UploadedDocument

    project = Project.objects.create(name="regen2")
    feat = Feature.objects.create(project=project, name="Cash")
    doc = UploadedDocument.objects.create(project=project, feature=feat, title="BRD", raw_content="Some requirements text.")

    class Fake:
        model_name = "fake"

        def __init__(self, prefix):
            self.prefix = prefix

        def generate_test_cases(self, options):
            c = fixture_json("valid-contract.fixture.json")
            for i, tc in enumerate(c["testCases"]):
                tc["stableCode"] = f"{self.prefix}-{i + 1:03d}"
            return GenerateResult(contract=TestContractV1.model_validate(c), model_used="fake", execution_duration_ms=1, repair_attempts=0)

    AIGenerationService(Fake("TC-A")).generate_from_document(doc.id)
    AIGenerationService(Fake("TC-B")).generate_from_document(doc.id)   # TC-A is retired
    assert not TestCase.objects.filter(feature=feat, stable_code__startswith="TC-A").exclude(status="DEPRECATED").exists()
    AIGenerationService(Fake("TC-A")).generate_from_document(doc.id)   # the same codes come back
    assert TestCase.objects.filter(feature=feat, stable_code__startswith="TC-A", status="DRAFT").exists()
    assert not TestCase.objects.filter(feature=feat, stable_code__startswith="TC-A", status="DEPRECATED").exists()


def test_use_case_and_test_data_prompts_joined_only_when_provided():
    from qa_engine.s03_test_generation.generation.prompts.system_instruction import get_system_instruction_for_mode
    from qa_engine.s03_test_generation.generation.prompts.texts import TEST_DATA_INSTRUCTION_MODULE, USE_CASE_INSTRUCTION_MODULE
    from qa_engine.s03_test_generation.generation.two_pass import build_inventory_prompt
    from qa_engine.s03_test_generation.llm.providers.base import TwoPassProvider
    from qa_engine.s03_test_generation.llm.types import GenerateOptions

    base_sys = get_system_instruction_for_mode("BRD_ONLY")
    assert USE_CASE_INSTRUCTION_MODULE not in base_sys
    assert TEST_DATA_INSTRUCTION_MODULE not in base_sys

    uc_sys = get_system_instruction_for_mode("BRD_ONLY", has_use_cases=True)
    assert USE_CASE_INSTRUCTION_MODULE in uc_sys
    assert TEST_DATA_INSTRUCTION_MODULE not in uc_sys

    td_sys = get_system_instruction_for_mode("BRD_ONLY", has_test_data=True)
    assert USE_CASE_INSTRUCTION_MODULE not in td_sys
    assert TEST_DATA_INSTRUCTION_MODULE in td_sys

    both_sys = get_system_instruction_for_mode("BRD_FULL", has_use_cases=True, has_test_data=True)
    assert USE_CASE_INSTRUCTION_MODULE in both_sys
    assert TEST_DATA_INSTRUCTION_MODULE in both_sys

    provider = TwoPassProvider()
    sys_none, _ = provider._common(GenerateOptions(project_id="p", document_id="d", document_title="t", document_content="c"))
    assert USE_CASE_INSTRUCTION_MODULE not in sys_none
    assert TEST_DATA_INSTRUCTION_MODULE not in sys_none

    sys_both, _ = provider._common(GenerateOptions(
        project_id="p", document_id="d", document_title="t", document_content="c",
        use_cases="User submits transfer", test_data_requirements="Account format ACC-001",
    ))
    assert USE_CASE_INSTRUCTION_MODULE in sys_both
    assert TEST_DATA_INSTRUCTION_MODULE in sys_both

    inv_plain = build_inventory_prompt(document_title="t", document_content="c")
    assert "<use_cases>" not in inv_plain and "<test_data_requirements>" not in inv_plain

    inv_full = build_inventory_prompt(
        document_title="t", document_content="c",
        use_cases="User submits transfer", test_data_requirements="Account format ACC-001",
    )
    assert "<use_cases>\nUser submits transfer\n</use_cases>" in inv_full
    assert "<test_data_requirements>\nAccount format ACC-001\n</test_data_requirements>" in inv_full
