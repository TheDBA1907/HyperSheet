"""Password gate: the home network is open, visitors from outside must log in."""
import pytest
from fastapi.testclient import TestClient

from app import access
from app.main import app


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(access, "PASSWORD_FILE", tmp_path / "password")
    monkeypatch.setattr(access, "SECRET_FILE", tmp_path / "secret")
    (tmp_path / "password").write_text("test-only\n")


def client(ip, **headers):
    return TestClient(app, client=(ip, 50000), headers=headers, follow_redirects=False)


@pytest.mark.parametrize("ip", ["127.0.0.1", "192.168.1.20"])
def test_home_network_is_open(ip):
    assert client(ip).get("/").status_code == 200


def test_outside_address_and_tunnel_are_stopped():
    assert client("8.8.8.8").get("/browser/app.zip").status_code == 401
    # the tunnel reaches the app from localhost, but carries this header
    tunnel = client("127.0.0.1", **{"cf-connecting-ip": "8.8.8.8"})
    assert tunnel.get("/browser/app.zip").status_code == 401
    page = tunnel.get("/", headers={"accept": "text/html"})
    assert page.status_code == 303 and page.headers["location"].startswith("/login")


def test_login(monkeypatch):
    async def no_wait(_):
        return None
    monkeypatch.setattr(access.asyncio, "sleep", no_wait)
    c = client("8.8.8.8")
    assert c.post("/login", data={"password": "wrong"}).status_code == 401
    assert c.get("/browser/app.zip").status_code == 401
    ok = c.post("/login", data={"password": "test-only", "next": "//evil.example"})
    assert ok.status_code == 303 and ok.headers["location"] == "/"
    assert c.get("/browser/app.zip").status_code == 200
