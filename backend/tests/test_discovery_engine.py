"""The discovery engine changes made for the integration (2026-11-18): login submit detection and the no-LLM mode.
Runs the engine's own code in a real headless browser (skipped when Chromium is not installed)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def results():
    proc = subprocess.run([sys.executable, str(HERE / "_engine_login_cases.py")], capture_output=True, text=True, timeout=180)
    if "Executable doesn't exist" in proc.stderr or "playwright install" in proc.stderr:
        pytest.skip("Chromium is not installed (run: playwright install chromium)")
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("case", ["arrow_label_and_social_button", "input_submit_with_other_label", "no_button_enter_submits",
                                  "submit_enabled_after_typing"])
def test_login_finds_the_submit_and_signs_in(results, case):
    assert results[case] == "completed"


def test_wrong_password_is_reported_not_accepted(results):
    assert results["wrong_password_is_reported"] == "login_failed"


def test_no_llm_mode_makes_no_proposals(results):
    assert results["no_llm_plan"]["actions"] == []
    assert results["no_llm_resolve"] == {}
