"""Deterministic clean-up of stored test cases (qa_engine/s03_test_generation/repair.py)."""
import pytest

from qa_engine.s03_test_generation.repair import fix_typed_value, repair_cases


@pytest.mark.parametrize("value,expected", [
    ("SLA target 95 percent", "95"),          # the real failing case: the app said "SLA should be an integer"
    ("target of 48 hours", "48"),
    ("SLA-001", None),                        # a single token is a code, not a sentence
    ("EUR", None),
    ("95", None),                             # already fine (so the repair is safe to repeat)
    ("between 10 and 20", None),              # two numbers: ambiguous, left alone
    ("valid SLA value", None),                # no number to use
    ("qa@test.com 2 times", None),            # e-mail
    ("one two three four five six seven 9", None),  # too long to be a typed value
])
def test_typed_value_rule(value, expected):
    assert fix_typed_value(value, "Enter Details Here field") == expected


def test_free_text_fields_are_left_alone():
    assert fix_typed_value("Note about 3 invoices", "Enter the comment") is None
    assert fix_typed_value("Policy holder 12 smith", "Enter customer name") is None


@pytest.mark.django_db(transaction=True)
def test_stored_cases_are_fixed_once_and_only_those():
    from shared.db.models import Project, TestCase, TestData, TestStep
    project = Project.objects.create(name="repair-test")
    case = TestCase.objects.create(project=project, stable_code="TC-SLA-002", title="Add SLA record",
                                   expected_result="SLA target 95 percent appears in the grid")
    TestData.objects.create(test_case=case, key="sla", value="SLA target 95 percent")
    TestStep.objects.create(test_case=case, step_number=1, action="fill", expected_result="",
                            description="Enter SLA target 95 percent in Enter Details Here field",
                            locator={"description": "SLA Table > Enter Details Here field"})
    TestStep.objects.create(test_case=case, step_number=2, action="assert", expected_result="",
                            description="Verify SLA target 95 percent appears in Grid")
    other = TestCase.objects.create(project=project, stable_code="TC-SLA-003", title="Other")
    TestData.objects.create(test_case=other, key="x", value="EUR")
    TestStep.objects.create(test_case=other, step_number=1, action="fill", expected_result="", description="Enter EUR in Currency")

    first = repair_cases(project.id)
    assert first["fixed"] == 1 and first["changes"][0] == {"case": "TC-SLA-002", "was": "SLA target 95 percent", "now": "95"}
    assert TestData.objects.get(test_case=case).value == "95"
    texts = [s.description for s in TestStep.objects.filter(test_case=case).order_by("step_number")]
    assert texts == ["Enter 95 in Enter Details Here field", "Verify 95 appears in Grid"]
    assert TestCase.objects.get(id=case.id).expected_result == "95 appears in the grid"
    assert TestData.objects.get(test_case=other).value == "EUR"
    assert repair_cases(project.id)["fixed"] == 0  # repeating changes nothing
