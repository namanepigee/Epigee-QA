"""Stages 04 and 05: generated pytest-playwright scripts, the runnable bundle, and reading run results."""
import ast

from qa_engine.s02_locator_registry.crawl_import import merge_crawl
from qa_engine.s04_script_generation.bundle import build_spec_bundle, check_assert_line, syntax_problem
from qa_engine.s04_script_generation.generator import GenStep, GenTestCase, case_function_name, generate_script, q
from qa_engine.s05_test_execution.runner import parse_results, requirement_result, totals_of


def _registry(fixture_json):
    return merge_crawl(None, fixture_json("discovery-page-rates.v1_2.json"))


def _case(screen):
    loc = lambda el: {"strategy": "role", "value": el, "description": f"{screen} > {el}"}  # noqa: E731
    return GenTestCase(stableCode="TC-RATE-001", title="Show the EUR exchange rate", steps=[
        GenStep(stepNumber=1, action="navigate", inputData="/rates.html", expectedResult="Rates screen opens"),
        GenStep(stepNumber=2, action="select", inputData="EUR", locator=loc("Currency")),
        GenStep(stepNumber=3, action="click", locator=loc("Show rate"), expectedResult="The EUR rate is shown"),
    ])


def test_python_string_literal_is_safe():
    assert ast.literal_eval(q("it's \"quoted\"\n\\")) == "it's \"quoted\" \\"  # one line


def test_case_function_name_is_valid_python():
    name = case_function_name("TC-LOGIN-001")
    assert name.isidentifier() and name.startswith("test_")


def test_generated_script_uses_registry_locators_only(fixture_json):
    reg = _registry(fixture_json)
    s = generate_script(reg, _case(reg.screens[0].name))
    assert s["status"] == "ready" and s["resolvedCount"] == s["stepCount"] == 3
    code = s["code"] if "code" in s else s.get("script", "")
    assert "get_by_role('button', name='Show rate')" in code


def test_bundle_is_valid_python_and_never_contains_the_password(fixture_json):
    reg = _registry(fixture_json)
    out = build_spec_bundle(registry=reg, feature_name="Rates", cases=[_case(reg.screens[0].name)], base_url="http://localhost:8765",
                            login={"role": "admin", "username": "qa", "hasPassword": True}, provider=None)
    paths = [f["path"] for f in out["files"]]
    assert {"pytest.ini", "tests/conftest.py", "tests/support.py", "tests/test_00_sign_in.py"} <= set(paths)
    for f in out["files"]:
        if f["path"].endswith(".py"):
            assert syntax_problem(f["content"]) is None, f["path"]
        assert "s3cret" not in f["content"]
    assert out["summary"]["runnable"] == 1


def test_ai_check_lines_are_rejected_unless_grounded():
    ok, _ = check_assert_line("expect(page.get_by_text('EUR = 0.92')).to_be_visible()", set(), "EUR = 0.92", [])
    bad, _ = check_assert_line("import os; os.system('rm -rf /')", set(), "", [])
    assert not bad
    assert isinstance(ok, bool)


def test_run_results_are_classified(tmp_path):
    report = {"setup": {"status": "passed"}, "cases": [
        {"nodeid": "tests/test_a.py::test_tc_a[chromium]", "stableCode": "TC-A", "title": "a", "outcome": "passed", "durationMs": 5},
        {"nodeid": "tests/test_a.py::test_tc_b[chromium]", "stableCode": "TC-B", "title": "b", "outcome": "skipped",
         "message": "Blocked at step 2 (click): no element"},
        {"nodeid": "tests/test_a.py::test_tc_c[chromium]", "stableCode": "TC-C", "title": "c", "outcome": "failed",
         "message": "Locator.click: Timeout 10000ms exceeded.\nwaiting for get_by_role(\"button\", name=\"Save\")", "failedStep": "3. click"},
        {"nodeid": "tests/test_a.py::test_tc_d[chromium]", "stableCode": "TC-D", "title": "d", "outcome": "failed",
         "message": "AssertionError: expected 'EUR = 0.92'"},
    ]}
    parsed = parse_results(report, tmp_path)
    by = {c["stableCode"]: c for c in parsed["cases"]}
    assert [by[k]["status"] for k in ("TC-A", "TC-B", "TC-C", "TC-D")] == ["passed", "blocked", "blocked", "failed"]
    assert "locator needs updating" in by["TC-C"]["reason"]
    assert totals_of(parsed["cases"]) == {"cases": 4, "passed": 1, "failed": 1, "blocked": 2}
    assert requirement_result(["TC-A", "TC-D"], {k: v["status"] for k, v in by.items()}) == "failed"
    assert requirement_result(["TC-X"], {}) == "not-run"


def test_a_control_name_in_test_data_is_a_label_not_text_to_find_in_the_grid():
    """Real run (2026-11-19, SLA screen): 'Verify SLA Table grid is visible' and 'Verify Enter Details Here field is visible' became
    expect(grid).to_contain_text(<the label>) because the test data repeated the label. They must check visibility."""
    from qa_engine.s02_locator_registry.registry import Locator, LocatorRegistry, RegistryElement, RegistryScreen
    reg = LocatorRegistry(screens=[RegistryScreen(name="SLA Table", path="/Administration/SLA-Table", elements=[
        RegistryElement(name="Grid", type="grid", locator=Locator(strategy="role", role="grid", value="")),
        RegistryElement(name="Enter Details Here", type="input", locator=Locator(strategy="role", role="textbox", value="Enter Details Here")),
    ])])
    case = GenTestCase(stableCode="TC-SLA-001", title="Open SLA screen",
                       testData=[{"name": "a", "value": "SLA Table"}, {"name": "b", "value": "Enter Details Here"}], steps=[
        GenStep(stepNumber=1, action="navigate", inputData="/Administration/SLA-Table", description="Open SLA Table screen"),
        GenStep(stepNumber=2, action="assert", description="Verify SLA Table grid is visible", expectedResult="Verify SLA Table grid is visible"),
        GenStep(stepNumber=3, action="assert", description="Verify Enter Details Here field is visible", expectedResult="Verify Enter Details Here field is visible"),
    ])
    code = generate_script(reg, case).get("code", "")
    assert "to_contain_text" not in code, code
    assert code.count("to_be_visible()") >= 2, code


def test_a_control_that_appears_after_another_click_is_reached_first():
    """Real run (2026-11-19, SLA screen): 8 cases were blocked because 'Sort' and 'Menu' only appear after the ID column header
    is clicked. Discovery recorded that ('Appears after clicking ID'); the generated step must click the header when needed."""
    from qa_engine.s02_locator_registry.registry import Locator, LocatorRegistry, RegistryElement, RegistryScreen
    reg = LocatorRegistry(screens=[RegistryScreen(name="SLA Table", path="/Administration/SLA-Table", elements=[
        RegistryElement(name="ID column", type="column", locator=Locator(strategy="role", role="columnheader", value="ID")),
        RegistryElement(name="Sort button", type="button", locator=Locator(strategy="role", role="button", value="Sort"),
                        note="Appears after clicking “ID”."),
    ])])
    case = GenTestCase(stableCode="TC-SLA-008", title="Sort", steps=[
        GenStep(stepNumber=1, action="navigate", inputData="/Administration/SLA-Table", description="Open SLA Table screen"),
        GenStep(stepNumber=2, action="click", description="Click Sort button"),
    ])
    code = generate_script(reg, case).get("code", "")
    assert "page.get_by_role('button', name='Sort').first.wait_for(state='visible', timeout=1500)" in code, code
    assert "page.get_by_role('columnheader', name='ID').first.click()" in code, code
    # the opener is only clicked while it is showing: a toggle that renamed itself ("Open" -> "Close") is never clicked again
    assert "if page.get_by_role('columnheader', name='ID').first.is_visible():" in code, code


def _form_registry():
    from qa_engine.s02_locator_registry.registry import Locator, LocatorRegistry, RegistryElement, RegistryScreen
    role = lambda r, v: Locator(strategy="role", role=r, value=v)  # noqa: E731
    return LocatorRegistry(screens=[RegistryScreen(name="Invoice Import", path="/invoices/import", elements=[
        RegistryElement(name="Kind dropdown", type="select", locator=role("combobox", "Kind")),
        RegistryElement(name="Send button", type="button", locator=role("button", "Send"), disabled=True),
        RegistryElement(name="Help panel", type="other", locator=role("region", "Help")),
        RegistryElement(name="Help button", type="button", locator=role("button", "Help")),
    ])])


def test_hidden_and_disabled_expectations_are_checked_as_such():
    """Real run (2026-11-24): 'controls are hidden after Close' was written as a visible check and failed."""
    reg = _form_registry()
    def code_for(expected, name):
        tc = GenTestCase(stableCode="TC-INV-001", title="State check", steps=[
            GenStep(stepNumber=1, action="navigate", inputData="/invoices/import", description="Open Invoice Import screen"),
            GenStep(stepNumber=2, action="assert", description=f"Check {name}", expectedResult=expected)])
        return generate_script(reg, tc)["body"]
    assert "to_be_hidden()" in code_for("Help panel is hidden after it is closed", "Help panel")
    assert "to_be_hidden()" in code_for("Help panel disappears", "Help panel")
    assert "to_be_visible()" in code_for("Help panel is visible", "Help panel")
    assert "to_be_disabled()" in code_for("Send button is disabled", "Send button")
    assert "to_be_enabled()" in code_for("Send button is enabled", "Send button")
    assert "to_be_enabled()" in code_for("Send button is not disabled", "Send button")
    assert "to_be_disabled()" in code_for("Send button is not enabled", "Send button")


def test_a_greyed_out_button_is_not_clicked_before_anything_enables_it():
    """Real run (2026-11-24): 'Upload with nothing selected' clicked a disabled Upload button and was blocked."""
    reg = _form_registry()
    empty = GenTestCase(stableCode="TC-INV-002", title="Send with nothing chosen", steps=[
        GenStep(stepNumber=1, action="navigate", inputData="/invoices/import", description="Open Invoice Import screen"),
        GenStep(stepNumber=2, action="click", description="Click the Send button")])
    assert "to_be_disabled()" in generate_script(reg, empty)["body"]
    assert "click_enabled(" not in generate_script(reg, empty)["body"]
    filled = GenTestCase(stableCode="TC-INV-003", title="Send after choosing", testData=[{"key": "kind", "value": "Credit"}], steps=[
        GenStep(stepNumber=1, action="navigate", inputData="/invoices/import", description="Open Invoice Import screen"),
        GenStep(stepNumber=2, action="select", description="Choose Credit in the Kind dropdown", inputData="Credit"),
        GenStep(stepNumber=3, action="click", description="Click the Send button")])
    body = generate_script(reg, filled)["body"]
    assert "click_enabled(" in body and "to_be_disabled" not in body


def test_click_helper_closes_an_open_popup_and_retries(fixture_json):
    reg = _registry(fixture_json)
    out = build_spec_bundle(registry=reg, feature_name="Rates", cases=[_case(reg.screens[0].name)], base_url="http://localhost:8765",
                            login={"role": "admin", "username": "qa", "hasPassword": True}, provider=None)
    support = next(f["content"] for f in out["files"] if f["path"] == "tests/support.py")
    assert "keyboard.press('Escape')" in support and "locator.click(timeout=8_000)" in support
    assert syntax_problem(support) is None


def test_prompts_tell_the_model_to_fill_forms_in_order_and_assert_disabled():
    from qa_engine.s03_test_generation.generation.prompts.texts import EPIGEE_SYSTEM_INSTRUCTION as P
    assert "Fill a form in the order a person would" in P
    assert "disabled until the form is filled in" in P and "is hidden" in P


def _steps_case(*steps, data=None):
    return GenTestCase(stableCode="TC-RATE-050", title="Show the EUR exchange rate", testData=data or [], steps=[
        GenStep(stepNumber=i + 1, **st) for i, st in enumerate(steps)])


def test_choosing_a_file_attaches_it_to_the_file_input(fixture_json):
    reg = _registry(fixture_json)
    tc = _steps_case({"action": "click", "description": "Select file 123456-15-09-2024.xlsx in the dialog"})
    s = generate_script(reg, tc)
    assert s["status"] == "ready", s["unresolved"]
    assert "upload_file(page, '123456-15-09-2024.xlsx')" in s["code"]
    # an ordinary control is still clicked, not treated as a file
    s2 = generate_script(reg, _steps_case({"action": "click", "description": "Click the Show rate button"}))
    assert "upload_file" not in s2["body"]


def test_a_dropdown_is_checked_by_its_options_and_its_value(fixture_json):
    reg = _registry(fixture_json)
    name = reg.screens[0].name
    opts = generate_script(reg, _steps_case(
        {"action": "assert", "description": "Verify the Currency dropdown lists the options", "expectedResult": "The dropdown lists EUR and GBP",
         "locator": {"strategy": "role", "value": "Currency", "description": f"{name} > Currency"}},
        data=[{"key": "currencies", "value": "EUR, GBP"}]))
    assert "expect_options(page," in opts["body"] and "['EUR', 'GBP']" in opts["body"]
    cleared = generate_script(reg, _steps_case(
        {"action": "assert", "description": "Verify the Currency dropdown", "expectedResult": "The dropdown no longer shows a value",
         "locator": {"strategy": "role", "value": "Currency", "description": f"{name} > Currency"}}))
    assert "expect_empty(" in cleared["body"] and "to_be_hidden" not in cleared["body"]


def test_support_file_has_the_new_helpers(fixture_json):
    reg = _registry(fixture_json)
    out = build_spec_bundle(registry=reg, feature_name="Rates", cases=[_case(reg.screens[0].name)], base_url="http://localhost:8765",
                            login={"role": "admin", "username": "qa", "hasPassword": True}, provider=None)
    support = next(f["content"] for f in out["files"] if f["path"] == "tests/support.py")
    for fn in ("def upload_file", "def click_enabled", "def expect_options", "def expect_selected", "def expect_empty", "def expect_no_rows", "def settle"):
        assert fn in support
    assert syntax_problem(support) is None


def test_prompts_forbid_invented_data_and_unspecified_cases():
    from qa_engine.s03_test_generation.generation.prompts.texts import EPIGEE_SYSTEM_INSTRUCTION, INVENTORY_SYSTEM_INSTRUCTION
    from qa_engine.s03_test_generation.generation.prompts.source_guidance import BOTH_GUIDANCE
    for text in (EPIGEE_SYSTEM_INSTRUCTION, INVENTORY_SYSTEM_INSTRUCTION):
        assert 'starting \\"BRD does not specify:\\"' not in text and 'starts with \\"BRD does not specify:\\"' not in text
        assert "NEVER invent credentials" in text or "Never invent credentials" in text
    assert "file_name" in EPIGEE_SYSTEM_INSTRUCTION
    assert "what those screens show wins" in BOTH_GUIDANCE


def test_every_helper_a_generated_test_calls_is_imported_and_defined(fixture_json):
    """A test module must import each support helper its steps call, and support.py must define it (a NameError at run time
    failed 10 of 11 cases once)."""
    import re
    reg = _registry(fixture_json)
    tc = _steps_case(
        {"action": "click", "description": "Click the Show rate button"},
        {"action": "click", "description": "Select file a.xlsx in the dialog"},
        {"action": "assert", "description": "Verify the Currency dropdown lists the options", "expectedResult": "The dropdown lists EUR and GBP",
         "locator": {"strategy": "role", "value": "Currency", "description": f"{reg.screens[0].name} > Currency"}},
        data=[{"key": "currencies", "value": "EUR, GBP"}])
    out = build_spec_bundle(registry=reg, feature_name="Rates", cases=[tc], base_url="http://localhost:8765",
                            login={"role": "admin", "username": "qa", "hasPassword": True}, provider=None)
    support = next(f["content"] for f in out["files"] if f["path"] == "tests/support.py")
    module = next(f["content"] for f in out["files"] if re.match(r"tests/test_(?!00).*\.py$", f["path"]))
    helpers = ("click_enabled", "upload_file", "expect_options", "expect_selected", "expect_not_selected", "expect_empty")
    used = [h for h in helpers if re.search(rf"\b{h}\(", module.split("class L", 1)[-1])]
    assert "click_enabled" in used and "upload_file" in used and "expect_options" in used
    imported = module.split("from support import", 1)[1].split("\n\n", 1)[0]
    for h in used:
        assert h in imported, h
        assert f"def {h}(" in support, h


def test_a_click_that_opens_the_file_dialog_is_dropped_when_the_screen_has_a_file_field():
    """Real run (2026-11-24): 'Click Open to open the file dialog' opened the dropdown list, which then covered the Upload button."""
    from qa_engine.s02_locator_registry.registry import Locator, LocatorRegistry, RegistryElement, RegistryScreen
    role = lambda r, v: Locator(strategy="role", role=r, value=v)  # noqa: E731
    reg = LocatorRegistry(screens=[RegistryScreen(name="Invoice Import", path="/invoices/import", elements=[
        RegistryElement(name="file field", type="input", locator=Locator(strategy="css", value='input[name="file"]')),
        RegistryElement(name="Open button", type="button", locator=role("button", "Open")),
        RegistryElement(name="Send button", type="button", locator=role("button", "Send"), disabled=True)])])
    tc = GenTestCase(stableCode="TC-INV-010", title="Upload a file", testData=[{"key": "file_name", "value": "a-1.xlsx"}], steps=[
        GenStep(stepNumber=1, action="navigate", inputData="/invoices/import", description="Open Invoice Import screen"),
        GenStep(stepNumber=2, action="click", description="Click the Open button to open the file dialog"),
        GenStep(stepNumber=3, action="click", description="Select file a-1.xlsx in the dialog")])
    body = generate_script(reg, tc)["body"]
    assert "upload_file(page, 'a-1.xlsx')" in body and "statementUpload" not in body
    assert "get_by_role('button', name='Open')" not in body
    # a plain click on the Open button is still a click
    plain = GenTestCase(stableCode="TC-INV-011", title="Open", steps=[
        GenStep(stepNumber=1, action="navigate", inputData="/invoices/import", description="Open Invoice Import screen"),
        GenStep(stepNumber=2, action="click", description="Click the Open button",
                locator={"strategy": "role", "value": "Open", "description": "Invoice Import > Open button"})])
    assert "get_by_role('button', name='Open')" in generate_script(reg, plain)["body"]


def test_a_case_about_leaving_something_out_asserts_the_button_stays_disabled():
    reg = _form_registry()
    tc = GenTestCase(stableCode="TC-INV-020", title="Send without a kind selected", testData=[{"key": "kind", "value": "Credit"}], steps=[
        GenStep(stepNumber=1, action="navigate", inputData="/invoices/import", description="Open Invoice Import screen"),
        GenStep(stepNumber=2, action="select", description="Choose Credit in the Kind dropdown", inputData="Credit"),
        GenStep(stepNumber=3, action="click", description="Click the Send button")])
    assert "to_be_disabled()" in generate_script(reg, tc)["body"]


def test_a_list_container_is_found_without_its_joined_option_text_as_name():
    """The discovery read 'Bank Statement Remittance ... ROE' (all options joined) as the name of the list; no browser reports it."""
    from qa_engine.s02_locator_registry.registry import Locator, LocatorRegistry, RegistryElement, RegistryScreen
    reg = LocatorRegistry(screens=[RegistryScreen(name="Invoice Import", path="/invoices/import", elements=[
        RegistryElement(name="Kinds dropdown", type="select",
                        locator=Locator(strategy="role", role="listbox", value="Credit Debit Refund Adjustment Reversal Write off Other")),
        RegistryElement(name="Send button", type="button", locator=Locator(strategy="role", role="button", value="Send"))])])
    tc = GenTestCase(stableCode="TC-INV-030", title="List visible", steps=[
        GenStep(stepNumber=1, action="navigate", inputData="/invoices/import", description="Open Invoice Import screen"),
        GenStep(stepNumber=2, action="assert", description="Kinds dropdown", expectedResult="The Kinds dropdown is visible")])
    body = generate_script(reg, tc)["body"]
    assert "get_by_role('listbox')" in body and "Credit Debit" not in body


def test_a_precondition_about_the_starting_state_does_not_turn_a_happy_path_into_a_disabled_check():
    """Real run (2026-11-24): precondition 'No file selected yet' made the happy-path Upload click an assertion that it is disabled."""
    reg = _form_registry()
    tc = GenTestCase(stableCode="TC-INV-040", title="Send a chosen kind succeeds", preConditions=["No kind selected yet"],
                     testData=[{"key": "kind", "value": "Credit"}], steps=[
        GenStep(stepNumber=1, action="navigate", inputData="/invoices/import", description="Open Invoice Import screen"),
        GenStep(stepNumber=2, action="select", description="Choose Credit in the Kind dropdown", inputData="Credit"),
        GenStep(stepNumber=3, action="click", description="Click the Send button")])
    body = generate_script(reg, tc)["body"]
    assert "click_enabled(" in body and "to_be_disabled" not in body


def _filter_registry():
    from qa_engine.s02_locator_registry.registry import Locator, LocatorRegistry, RegistryElement, RegistryScreen
    role = lambda r, v: Locator(strategy="role", role=r, value=v)  # noqa: E731
    return LocatorRegistry(screens=[RegistryScreen(name="Cash tracker", path="/cash", elements=[
        RegistryElement(name="DD/MM/YYYY - DD/MM/YYYY", type="input", locator=role("textbox", "DD/MM/YYYY - DD/MM/YYYY")),
        RegistryElement(name="Search", type="button", locator=role("button", "Search"), disabled=True),
        RegistryElement(name="Grid", type="grid", locator=role("grid", "")),
    ])])


def _date_filter_case(title, description, expected):
    return GenTestCase(stableCode="TC-CT-900", title=title, description=description,
                       testData=[{"key": "date_range", "value": "15/09/2024 - 30/09/2024"}], steps=[
        GenStep(stepNumber=1, action="navigate", inputData="/cash", description="Open the Cash Tracker screen"),
        GenStep(stepNumber=2, action="fill", description="Enter 15/09/2024 - 30/09/2024 in DD/MM/YYYY - DD/MM/YYYY", inputData="15/09/2024 - 30/09/2024"),
        GenStep(stepNumber=3, action="click", description="Click Search"),
        GenStep(stepNumber=4, action="assert", description=expected)])


def test_a_typed_date_range_is_never_expected_as_text_inside_the_grid():
    """Real run (2026-11-25, TC-CT-019): 'rows within the date range' was written as 'the grid contains 15/09/2024 - 30/09/2024'."""
    s = generate_script(_filter_registry(), _date_filter_case("Filter grid by date range", "Filter by a date range.",
                                                              "Grid shows only rows allocated within the entered date range"))
    assert "to_contain_text('15/09/2024 - 30/09/2024')" not in s.get("code", "")


def test_a_search_with_no_data_is_not_a_form_left_empty():
    """Real run (2026-11-25, TC-CT-020): 'a date range with no data' made 'Click Search' a disabled check, though a date was typed."""
    s = generate_script(_filter_registry(), _date_filter_case("Date range with no matching rows", "Search a date range with no data.",
                                                              "Grid shows no matching rows for the entered range"))
    assert "to_be_disabled" not in s.get("code", "")
    assert "get_by_role('button', name='Search')" in s.get("code", "")
    assert "to_contain_text('15/09/2024 - 30/09/2024')" not in s.get("code", "")
    # an empty grid is not guessed: the step is listed as a gap
    assert any("no rows" in str(u).lower() for u in s["unresolved"]), s["unresolved"]
