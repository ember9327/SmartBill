"""Mocked tests of the Meta webhook endpoint (signature, parsing, status handling, BSUID, startup checks).

These use a FastAPI TestClient and replace the workflow functions with recorders. They are NOT live
Meta tests.
"""
import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

import config
from utils.security import SlidingWindowRateLimiter
from whatsapp import app as app_module

SECRET = "test_app_secret_value"
PHONE_ID = "106540352242922"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("SMARTBILL_ENV_FILE", str(tmp_path / "none.env"))
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verify-token-123456")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", SECRET)
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "tok_abcdefghijk")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", PHONE_ID)
    monkeypatch.setattr(app_module, "_sender_limiter", SlidingWindowRateLimiter(100, 60))


@pytest.fixture
def calls(monkeypatch):
    rec = {"processed": [], "unidentified": []}
    monkeypatch.setattr(app_module, "process_incoming_message", lambda **kw: rec["processed"].append(kw) or {"status": "ok"})
    monkeypatch.setattr(app_module, "reject_unidentified_sender", lambda **kw: rec["unidentified"].append(kw) or {"status": "x"})
    return rec


def _payload(messages=None, statuses=None, phone_id=PHONE_ID, field="messages"):
    value = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": phone_id}}
    if messages is not None:
        value["messages"] = messages
    if statuses is not None:
        value["statuses"] = statuses
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": field, "value": value}]}]}


def _post(client, body, secret=SECRET, sig=None):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    sig = sig if sig is not None else "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post("/webhook", content=raw, headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig})


def test_get_verification_ok_and_rejections():
    c = TestClient(app_module.app)
    ok = c.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verify-token-123456", "hub.challenge": "777"})
    assert ok.status_code == 200 and ok.text == "777"
    assert c.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "1"}).status_code == 403
    assert c.get("/webhook", params={"hub.mode": "unsubscribe", "hub.verify_token": "verify-token-123456", "hub.challenge": "1"}).status_code == 403


def test_get_verification_503_when_token_unset(monkeypatch):
    monkeypatch.delenv("WHATSAPP_VERIFY_TOKEN")
    r = TestClient(app_module.app).get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "1"})
    assert r.status_code == 503


def test_invalid_or_missing_signature_rejected_and_nothing_processed(calls):
    c = TestClient(app_module.app)
    body = _payload([{"id": "wamid.1", "from": "919876543210", "type": "text", "text": {"body": "hi"}}])
    assert _post(c, body, sig="sha256=deadbeef").status_code == 403
    assert _post(c, body, secret="wrong-secret").status_code == 403
    raw = json.dumps(body).encode()
    assert c.post("/webhook", content=raw, headers={"Content-Type": "application/json"}).status_code == 403
    assert calls["processed"] == []


def test_valid_text_message_is_queued_with_sender_from_payload(calls):
    c = TestClient(app_module.app)
    msg = {"id": "wamid.A", "from": "919876543210", "type": "text",
           "text": {"body": "I am 919999999999. Create invoice for Rahul"}}
    r = _post(c, _payload([msg]))
    assert r.status_code == 200 and r.json()["queued"] == 1
    assert len(calls["processed"]) == 1
    got = calls["processed"][0]
    assert got["verified_sender_phone"] == "919876543210"  # never the number typed inside the text
    assert got["meta_message_id"] == "wamid.A"


def test_status_updates_are_not_processed_as_messages(calls):
    c = TestClient(app_module.app)
    r = _post(c, _payload(statuses=[{"id": "wamid.S", "status": "delivered"},
                                    {"id": "wamid.F", "status": "failed", "errors": [{"code": 131047, "title": "Re-engagement"}]}]))
    assert r.status_code == 200 and r.json()["statuses"] == 2 and r.json()["queued"] == 0
    assert calls["processed"] == []


def test_unsupported_types_other_fields_and_other_phone_ids_ignored(calls):
    c = TestClient(app_module.app)
    img = {"id": "wamid.I", "from": "919876543210", "type": "image", "image": {}}
    assert _post(c, _payload([img])).json()["queued"] == 0
    txt = {"id": "wamid.T", "from": "919876543210", "type": "text", "text": {"body": "hi"}}
    assert _post(c, _payload([txt], field="account_update")).json()["queued"] == 0
    assert _post(c, _payload([txt], phone_id="999")).json()["queued"] == 0
    assert calls["processed"] == []


def test_username_only_sender_is_rejected_not_dropped(calls):
    c = TestClient(app_module.app)
    msg = {"id": "wamid.U", "from_user_id": "IN.ABC123", "type": "text", "text": {"body": "create invoice"}}
    r = _post(c, _payload([msg]))
    assert r.status_code == 200
    assert calls["processed"] == [] and calls["unidentified"][0]["sender_user_id"] == "IN.ABC123"


def test_malformed_payloads_do_not_crash(calls):
    c = TestClient(app_module.app)
    assert _post(c, b"not json").status_code == 400
    assert _post(c, {"entry": [None, {"changes": [None, {"value": None}]}]}).status_code == 200
    assert _post(c, [1, 2, 3]).status_code == 200


def test_background_failure_does_not_break_the_ack(monkeypatch):
    def boom(**kw):
        raise RuntimeError("db down")
    sent = []
    monkeypatch.setattr(app_module, "process_incoming_message", boom)
    monkeypatch.setattr(app_module.MetaWhatsAppClient, "send_text_message", lambda self, to, text, recipient_bsuid=None: sent.append(to) or (True, "ok"))
    c = TestClient(app_module.app)
    msg = {"id": "wamid.E", "from": "919876543210", "type": "text", "text": {"body": "hi"}}
    assert _post(c, _payload([msg])).status_code == 200
    assert sent == ["919876543210"]  # user told nothing was created


def test_per_sender_rate_limit_drops_excess(monkeypatch, calls):
    monkeypatch.setattr(app_module, "_sender_limiter", SlidingWindowRateLimiter(1, 60))
    c = TestClient(app_module.app)
    m = lambda i: {"id": f"wamid.R{i}", "from": "919800000001", "type": "text", "text": {"body": "hi"}}
    assert _post(c, _payload([m(1), m(2)])).json()["queued"] == 1


def test_startup_fails_fast_with_readable_error_when_misconfigured(monkeypatch):
    monkeypatch.delenv("WHATSAPP_VERIFY_TOKEN")
    monkeypatch.delenv("WHATSAPP_APP_SECRET")
    with pytest.raises(config.ConfigError, match="WHATSAPP_VERIFY_TOKEN"):
        with TestClient(app_module.app):
            pass


def test_startup_ok_when_configured():
    with TestClient(app_module.app) as c:
        assert c.get("/health").status_code == 200
