from fastapi.testclient import TestClient

from whatsapp import desktop_access
from whatsapp.app import app

PASSWORD = "a-long-test-password"


def call(password):
    return TestClient(app).post("/desktop/config", headers={"X-Desktop-Password": password})


def test_disabled_without_password(monkeypatch):
    monkeypatch.delenv("DESKTOP_PASSWORD", raising=False)
    assert call(PASSWORD).status_code == 404


def test_returns_only_database_settings_and_locks_after_failures(monkeypatch):
    desktop_access._failures.clear()
    monkeypatch.setenv("DESKTOP_PASSWORD", PASSWORD)
    reply = call(PASSWORD)
    assert reply.status_code == 200
    assert set(reply.json()) == {"DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME"}
    for _ in range(desktop_access.MAX_FAILURES):
        assert call("wrong").status_code == 401
    assert call(PASSWORD).status_code == 429
    desktop_access._failures.clear()
