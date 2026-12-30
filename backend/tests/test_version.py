"""The version on the page, in the API and in CHANGELOG.md must be the same."""
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.version import LABEL, VERSION


def test_version_is_the_same_everywhere():
    client = TestClient(app, client=("127.0.0.1", 50000))
    assert LABEL in client.get("/").text
    assert client.get("/api/v1/system/info").json()["version"] == VERSION
    changelog = (Path(__file__).resolve().parents[2] / "CHANGELOG.md").read_text(encoding="utf-8")
    assert changelog.split("## ")[1].startswith(f"v{VERSION} ")
