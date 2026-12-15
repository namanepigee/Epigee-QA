"""Stage 01 -> 02: discovery output (schema 1.1 crawl files and 1.2 page documents) into the Locator Registry; step mapping."""
import pytest

from qa_engine.s02_locator_registry.crawl_import import crawl_to_screen_with_stats, is_crawl_file, merge_crawl
from qa_engine.s02_locator_registry.registry import decrypt, encrypt
from qa_engine.s02_locator_registry.step_mapping import apply_step_mapping, resolve_target

CRAWLS = ["crawl-login.json", "crawl-sla-table.json", "crawl-upload-files.json", "crawl-assign-policy-handler.json"]


def test_every_crawl_fixture_imports(fixture_json):
    for name in CRAWLS:
        crawl = fixture_json(name)
        assert is_crawl_file(crawl), name
        screen, stats = crawl_to_screen_with_stats(crawl)
        assert screen.elements, name
        assert all(e.locator.value or e.locator.role for e in screen.elements), name


def test_schema_1_2_page_from_teammate_engine_imports(fixture_json):
    page = fixture_json("discovery-page-rates.v1_2.json")
    assert page["schema_version"] == "1.2" and is_crawl_file(page)
    screen, _ = crawl_to_screen_with_stats(page)
    names = {e.name for e in screen.elements}
    assert {"Show rate", "Currency"} <= names
    show = next(e for e in screen.elements if e.name == "Show rate")
    assert (show.locator.strategy, show.locator.role, show.locator.value) == ("role", "button", "Show rate")


def test_merge_replaces_screen_instead_of_duplicating(fixture_json):
    crawl = fixture_json("crawl-login.json")
    once = merge_crawl(None, crawl)
    twice = merge_crawl(once, crawl)
    assert len(twice.screens) == len(once.screens) == 1


def test_resolve_target_by_screen_and_element(fixture_json):
    reg = merge_crawl(None, fixture_json("discovery-page-rates.v1_2.json"))
    screen = reg.screens[0].name
    hit = resolve_target(reg, f"Screen: {screen} > Show rate [button]")
    assert hit and hit.element and hit.element.name == "Show rate"
    assert resolve_target(reg, f"{screen} > Nothing like this") is None


def test_step_mapping_never_invents_locators(fixture_json):
    reg = merge_crawl(None, fixture_json("discovery-page-rates.v1_2.json"))
    screen = reg.screens[0].name
    root = {"testCases": [{"steps": [
        {"action": "navigate", "target": screen},
        {"action": "click", "target": f"{screen} > Show rate", "description": "Show the rate"},
        {"action": "click", "target": f"{screen} > Delete everything", "description": "Delete"},
    ]}]}
    stats = apply_step_mapping(root, reg)
    steps = root["testCases"][0]["steps"]
    assert stats["mapped"] == 2 and stats["unmapped"] == 1
    assert steps[1]["locator"]["value"] == "Show rate" and steps[1]["requiresDiscovery"] is False
    assert steps[2]["requiresDiscovery"] is True and steps[2]["locator"]["strategy"] == "unresolved_discovery"
    assert all("target" not in s for s in steps)


def test_password_encryption_round_trip_and_is_not_plaintext():
    blob = encrypt("s3cret-pw")
    assert "s3cret-pw" not in blob and decrypt(blob) == "s3cret-pw"


@pytest.mark.django_db(transaction=True)
def test_whole_application_run_replaces_older_screens(fixture_json):
    """Re-discovering with fewer pages must not keep the screens of an older, wider crawl."""
    from qa_engine.s02_locator_registry import load_registry, merge_pages
    from shared.db.models import Feature, Project
    pid = Feature.objects.create(project=Project.objects.create(name="Proj"), name="Rates").id
    rates, login = fixture_json("discovery-page-rates.v1_2.json"), fixture_json("crawl-login.json")
    merge_pages(pid, {"a": rates, "b": login}, base_url="https://x.test")
    wide = {s.name for s in load_registry(pid).screens}
    assert len(wide) == 2
    merge_pages(pid, {"a": rates}, base_url="https://x.test")  # a screen-scope style merge keeps the other screen
    assert {s.name for s in load_registry(pid).screens} == wide
    merge_pages(pid, {"a": rates}, base_url="https://x.test", replace=True)  # a whole-application run keeps only its own page
    assert len(load_registry(pid).screens) == 1


@pytest.mark.django_db(transaction=True)
def test_each_feature_keeps_its_own_screens_connection_and_login(fixture_json):
    from qa_engine.s02_locator_registry import load_login_secret, load_registry, merge_pages, update_connection
    from shared.db.models import Feature, Project
    project = Project.objects.create(name="Proj")
    f1, f2 = (Feature.objects.create(project=project, name=n).id for n in ("Rates", "Login"))
    merge_pages(f1, {"a": fixture_json("discovery-page-rates.v1_2.json")}, base_url="https://one.test")
    assert load_registry(f1) is not None and load_registry(f2) is None
    update_connection(f1, {"baseUrl": "https://one.test", "logins": [{"role": "a", "username": "u1", "password": "p1"}]})
    assert load_login_secret(f1)["password"] == "p1" and load_login_secret(f2) is None


def _engine_item(fp, **element):
    sel = element.pop("sel")
    return {"element_fingerprint": fp, "element": element,
            "locators": [{"validation_status": "validated", "validation": {"selected_locator": sel}}]}


def test_file_input_and_same_named_controls_survive_the_import():
    """The engine flags a file input "sensitive" and finds a different locator for two controls both named Clear. Neither may be lost."""
    from qa_engine.s02_locator_registry.crawl_import import crawl_to_screen
    doc = {"page": {"url": "https://x.test/Upload"}, "states": [{"state_id": 1, "elements": [
        _engine_item("f1", tag="input", type="file", name="file", accessible_name="file", sensitive=True,
                     sel={"strategy": "name", "value": "file"}),
        _engine_item("c1", tag="button", accessible_name="Clear", text="Clear", sel={"strategy": "role", "value": "button", "name": "Clear"}),
        _engine_item("c2", tag="button", accessible_name="Clear", text="Clear", sel={"strategy": "title", "value": "Clear"}),
    ]}, {"state_id": 2, "elements": [
        _engine_item("c2", tag="button", accessible_name="Clear", text="Clear", sel={"strategy": "title", "value": "Clear"}),
    ]}]}
    els = {e.name: e for e in crawl_to_screen(doc).elements}
    assert els["file"].locator.value == 'input[name="file"]'
    assert sorted(n for n in els if n.startswith("Clear")) == ["Clear", "Clear (2)"]  # c2 seen twice is still one element
    assert els["Clear (2)"].locator.value == 'button[title="Clear"]'


def test_a_control_that_starts_greyed_out_survives_the_save_and_load_of_the_locator_file():
    """The locator file is stored in table columns; the 'disabled' marker travels in the element note, so it is not lost."""
    from types import SimpleNamespace
    from qa_engine.s02_locator_registry.crawl_import import crawl_to_screen
    from qa_engine.s02_locator_registry.registry import DISABLED_NOTE, _element_of
    crawl = {"schema_version": "1.2", "page": {"url": "https://x.test/form", "title": "Form"}, "elements": {
        "fp1": {"tag": "button", "type": "button", "text": "Send", "accessible_name": "Send", "disabled": True, "visible": True,
                "logical_name": "Send", "logical_name_source": "accessible_name"}},
        "states": [{"state_id": 1, "elements": [{"element_fingerprint": "fp1", "locators": [{"validation_status": "validated", "validation": {
            "selected_locator": {"strategy": "role", "value": "button", "name": "Send"}, "validation_status": "validated"}}]}]}],
        "transitions": []}
    send = next(e for e in crawl_to_screen(crawl).elements if e.name.startswith("Send"))
    assert send.disabled and DISABLED_NOTE in (send.note or "")
    row = SimpleNamespace(name=send.name, aliases=[], type=send.type, strategy=send.locator.strategy, value=send.locator.value,
                          role=send.locator.role, params=[], within=None, status=send.status, note=send.note)
    assert _element_of(row)["disabled"] is True


def _rows_per_page_doc():
    return {"page": {"url": "https://x.test/Cash-tracker"}, "states": [{"state_id": 1, "elements": [
        _engine_item("a1", tag="div", role="combobox", accessible_name="Rows per page: 25", logical_name="Rows per page: 25",
                     sel={"strategy": "role", "value": "combobox", "name": "Rows per page: 25"}),
        _engine_item("a2", tag="ul", role="listbox", accessible_name="Rows per page:", logical_name="Rows per page:",
                     sel={"strategy": "role", "value": "listbox", "name": "Rows per page:"}),
    ]}]}


def test_registry_names_are_exactly_the_engine_names():
    from qa_engine.s02_locator_registry.crawl_import import crawl_to_screen
    names = sorted(e.name for e in crawl_to_screen(_rows_per_page_doc()).elements)
    assert names == ["Rows per page:", "Rows per page: 25"]  # nothing trimmed, nothing added, no two names alike


def test_each_rows_per_page_name_finds_its_own_element_and_never_the_other():
    from qa_engine.s02_locator_registry.crawl_import import crawl_to_screen
    from qa_engine.s02_locator_registry.registry import LocatorRegistry
    from qa_engine.s02_locator_registry.step_mapping import resolve_target
    screen = crawl_to_screen(_rows_per_page_doc())
    reg = LocatorRegistry.model_validate({"version": 1, "application": {"name": "x", "baseUrl": "https://x.test"}, "screens": [screen.dump()]})
    a = resolve_target(reg, f"{screen.name} > Rows per page: 25")
    b = resolve_target(reg, f"{screen.name} > Rows per page:")
    assert a.element.locator.role == "combobox" and b.element.locator.role == "listbox"
