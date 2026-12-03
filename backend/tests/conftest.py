"""Testler gercek ~/.hypersheet/recent.json dosyasina dokunmasin."""
import pytest

from app.services import workbook_registry


@pytest.fixture(autouse=True)
def _isolated_recent(tmp_path, monkeypatch):
    monkeypatch.setattr(workbook_registry, "STATE_FILE", tmp_path / "state" / "recent.json")
