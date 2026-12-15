import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


@pytest.fixture
def fixture_json():
    return lambda name: json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path, monkeypatch):
    """Every test writes registries, bundles and runs under its own temp folder, never the real storage/."""
    from shared.config import env
    monkeypatch.setattr(type(env), "storage_root", property(lambda self: tmp_path / "storage"), raising=False)
    yield
