from fastapi.testclient import TestClient
from kryonix.api.app import app
from kryonix.config.settings import get_settings


def test_live_access_passcode_guard(monkeypatch):
    monkeypatch.setenv("LIVE_ACCESS_KEY", "secret-pass")
    get_settings.cache_clear()
    try:
        client = TestClient(app)

        health = client.get("/health").json()
        assert health["requires_live_passcode"] is True

        # Mock mode remains open for public demo visitors
        res_mock = client.post(
            "/api/v1/verify",
            json={"statement": "Test", "quote": "Test", "mode": "mock"},
        )
        assert res_mock.status_code == 200

        # Live mode rejects missing/wrong passcode with 403
        res_denied = client.post(
            "/api/v1/verify",
            json={"statement": "Test", "quote": "Test", "mode": "live", "access_key": "wrong"},
        )
        assert res_denied.status_code == 403
    finally:
        get_settings.cache_clear()
