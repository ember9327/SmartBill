"""Tests for security primitives, FastAPI WhatsApp webhook, auth & two-step confirmation."""

import hashlib
import hmac
import json
from fastapi.testclient import TestClient

from utils.security import (
    SlidingWindowRateLimiter,
    hash_password,
    normalize_phone_e164,
    verify_meta_signature,
    verify_password,
)
from whatsapp.app import app
from whatsapp.gemini_service import ParsedWhatsAppIntent, parse_whatsapp_message
from whatsapp.invoice_workflow import process_incoming_message


def test_password_hashing_scrypt():
    h = hash_password("StrongPass!123")
    assert h.startswith("scrypt$")
    assert verify_password("StrongPass!123", h) is True
    assert verify_password("wrong", h) is False


def test_phone_normalization_e164():
    assert normalize_phone_e164("9876543210") == "919876543210"
    assert normalize_phone_e164("+91 98765-43210") == "919876543210"
    assert normalize_phone_e164("09876543210") == "919876543210"


def test_meta_webhook_hmac_verification():
    secret = "test_meta_app_secret"
    body = b'{"entry":[]}'
    valid_sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_meta_signature(body, valid_sig, secret) is True
    assert verify_meta_signature(body, "sha256=deadbeef", secret) is False
    assert verify_meta_signature(body, None, secret) is False


def test_rate_limiter():
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    assert limiter.allow("1.2.3.4")[0] is True
    assert limiter.allow("1.2.3.4")[0] is True
    assert limiter.allow("1.2.3.4")[0] is False


def test_deterministic_confirm_and_cancel(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert parse_whatsapp_message("CONFIRM").intent == "confirm"
    assert parse_whatsapp_message("cancel").intent == "cancel"
    assert parse_whatsapp_message("ok thanks").intent == "unknown"


def test_fastapi_webhook_verification_and_signature_check(monkeypatch):
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verify_xyz")
    monkeypatch.setenv("META_APP_SECRET", "secret_abc")
    client = TestClient(app)

    r_ok = client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verify_xyz", "hub.challenge": "12345"})
    assert r_ok.status_code == 200 and r_ok.text == "12345"

    r_bad = client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "12345"})
    assert r_bad.status_code == 403

    payload = json.dumps({"entry": []}).encode()
    r_sig = client.post("/webhook", content=payload, headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=bad"})
    assert r_sig.status_code == 403

    good_sig = "sha256=" + hmac.new(b"secret_abc", payload, hashlib.sha256).hexdigest()
    r_post = client.post("/webhook", content=payload, headers={"Content-Type": "application/json", "X-Hub-Signature-256": good_sig})
    assert r_post.status_code == 200 and r_post.json()["received"] is True


class _FakeMetaClient:
    def __init__(self):
        self.sent_texts = []
        self.sent_pdfs = []

    def send_text_message(self, to, text):
        self.sent_texts.append((to, text))
        return True, "ok"

    def send_pdf_document(self, to, pdf_path, caption=""):
        self.sent_pdfs.append((to, str(pdf_path), caption))
        return True, "ok"


def test_unauthorized_whatsapp_sender_rejected(monkeypatch):
    from whatsapp import invoice_workflow
    monkeypatch.setattr(invoice_workflow, "resolve_business_for_whatsapp_sender", lambda phone: None)
    monkeypatch.setattr(invoice_workflow, "_record_webhook_message", lambda *a, **k: True)
    fake_meta = _FakeMetaClient()

    res = process_incoming_message(
        meta_message_id="wamid.unauth1",
        verified_sender_phone="919999999999",
        message_text="Show today's sales",
        meta_client=fake_meta,
    )
    assert res["status"] == "unauthorized"
    assert "Unauthorized" in fake_meta.sent_texts[0][1]


def test_duplicate_webhook_message_ignored(monkeypatch):
    from whatsapp import invoice_workflow
    monkeypatch.setattr(invoice_workflow, "resolve_business_for_whatsapp_sender", lambda phone: {"business_id": 1})
    monkeypatch.setattr(invoice_workflow, "_record_webhook_message", lambda *a, **k: False)
    fake_meta = _FakeMetaClient()

    res = process_incoming_message(
        meta_message_id="wamid.dup1",
        verified_sender_phone="919876543210",
        message_text="CONFIRM",
        meta_client=fake_meta,
    )
    assert res["status"] == "duplicate_ignored"
    assert fake_meta.sent_texts == []
