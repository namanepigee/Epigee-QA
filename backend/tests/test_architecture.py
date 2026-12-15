"""Import rules (ARCHITECTURE.md): stages depend only on shared/ and lower stages' public APIs; the API never reaches into stage internals
beyond their package API; nothing imports the teammate's discovery engine except stage 01's wrapper (it runs as a subprocess)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMPORT = re.compile(r"^\s*(?:from|import)\s+([\w.]+)", re.M)


def _imports(folder: str):
    for p in (ROOT / folder).rglob("*.py"):
        if "discovery-engine" in p.parts:
            continue
        for m in IMPORT.finditer(p.read_text(encoding="utf-8")):
            yield p.relative_to(ROOT).as_posix(), m.group(1)


def test_shared_depends_on_nothing_above_it():
    bad = [(f, i) for f, i in _imports("shared") if i.split(".")[0] in {"api", "orchestrator", "qa_engine", "epigee"}]
    assert not bad, bad


def test_stages_never_import_the_api_or_orchestrator():
    bad = [(f, i) for f, i in _imports("qa_engine") if i.split(".")[0] in {"api", "orchestrator"}]
    assert not bad, bad


def test_discovery_engine_internals_are_not_imported():
    engine_modules = {"discovery_engine", "config", "discovery", "locator", "browser", "authentication", "intelligence", "knowledge"}
    offenders = [(f, i) for folder in ("api", "orchestrator", "qa_engine", "shared") for f, i in _imports(folder)
                 if i.split(".")[0] in engine_modules and not f.startswith("qa_engine/s01_locator_discovery/")]
    assert not offenders, offenders


STAGES = ["s01_locator_discovery", "s02_locator_registry", "s03_test_generation", "s04_script_generation", "s05_test_execution"]
STAGE_IMPORT = re.compile(r"qa_engine\.(s0\d_\w+?)(\.|$)")


def test_stages_use_only_lower_numbers_and_only_their_package_api():
    bad = []
    for f, i in _imports("qa_engine"):
        mine = f.split("/")[1]
        m = STAGE_IMPORT.match(i)
        if not m or m.group(1) == mine or mine not in STAGES:
            continue
        if STAGES.index(m.group(1)) > STAGES.index(mine) or i != f"qa_engine.{m.group(1)}":
            bad.append((f, i))
    assert not bad, bad


def test_api_and_orchestrator_reach_stages_only_through_their_package():
    bad = [(f, i) for folder in ("api", "orchestrator") for f, i in _imports(folder)
           if i.startswith("qa_engine.") and i.count(".") > 1]
    assert not bad, bad
