"""FastAPI backend for SmartBill AI's official Meta WhatsApp Business Cloud API webhook.

Run locally (see LOCAL_TESTING_GUIDE.md):
    python -m uvicorn whatsapp.app:app --host 0.0.0.0 --port 8000

Webhook design:
  * GET  /webhook  - Meta's verification handshake (verify token).
  * POST /webhook  - verifies X-Hub-Signature-256 over the RAW body with the app secret, parses
                     events, ACKNOWLEDGES QUICKLY and runs the slow work (Gemini, MySQL, PDF,
                     replies) in a background task so Meta does not time out and re-send.
  * The sender identity comes only from Meta's signed payload, never from the message text.
"""

from __future__ import annotations

import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Any, Dict, List

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from config import ConfigError, configure_logging, get_config, validate
from database.db_connection import test_connection
from services.einvoice_service import is_irp_configured
from utils.security import SlidingWindowRateLimiter, verify_meta_signature
from whatsapp.desktop_access import router as desktop_router
from whatsapp.gemini_service import is_gemini_configured
from whatsapp.invoice_workflow import process_incoming_message, reject_unidentified_sender
from whatsapp.meta_client import MetaWhatsAppClient, get_meta_config, is_meta_configured

logger = logging.getLogger("smartbill.webhook")

MAX_TEXT_CHARS = 1000


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Fail fast with a readable message if the backend is misconfigured."""
    configure_logging()
    report = validate("api")
    for warning in report.warnings:
        logger.warning("Config warning: %s", warning)
    if report.errors and os.getenv("SMARTBILL_SKIP_CONFIG_CHECK") != "1":
        message = report.format_errors()
        logger.error("\n%s", message)
        raise ConfigError(message)
    cfg = get_config()
    logger.info("SmartBill WhatsApp backend starting (APP_ENV=%s, Graph API %s)", cfg.app_env, cfg.wa_api_version)
    yield


app = FastAPI(
    title="SmartBill AI — WhatsApp Automation Backend",
    description="Official Meta WhatsApp Business Cloud API + Google Gemini API connected to SmartBill MySQL.",
    version="2.1.0",
    lifespan=lifespan,
)
app.include_router(desktop_router)

# Pre-signature limiter: generous, only to blunt floods of unauthenticated requests.
_ip_limiter = SlidingWindowRateLimiter(max_requests=300, window_seconds=60)
# Post-signature limiter: per verified sender phone number.
_sender_limiter = SlidingWindowRateLimiter(max_requests=max(1, get_config().rate_limit_per_minute), window_seconds=60)


@app.get("/health")
def health_check() -> Dict[str, Any]:
    db_ok, db_msg = test_connection(include_database=True)
    cfg = get_config()
    return {
        "service": "SmartBill AI Backend",
        "status": "ok" if db_ok else "degraded",
        "app_env": cfg.app_env,
        "graph_api_version": cfg.wa_api_version,
        "database_connected": db_ok,
        "database_message": db_msg,
        "meta_whatsapp_configured": is_meta_configured(),
        "gemini_configured": is_gemini_configured(),
        "irp_einvoice_configured": is_irp_configured(),
    }


@app.get("/webhook", response_class=PlainTextResponse)
def verify_webhook(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
) -> str:
    """Official Meta webhook verification handshake."""
    verify_token = get_meta_config()["verify_token"]
    if not verify_token:
        raise HTTPException(status_code=503, detail="WHATSAPP_VERIFY_TOKEN is not configured.")
    if hub_mode == "subscribe" and hub_verify_token == verify_token:
        return hub_challenge
    raise HTTPException(status_code=403, detail="Invalid webhook verify token.")


def extract_events(payload: Dict[str, Any], expected_phone_number_id: str = "") -> Dict[str, List[Dict[str, Any]]]:
    """Split a Meta webhook payload into text messages, unidentified senders, statuses and ignored items.

    Pure function (no I/O) so it is easy to test. Never raises on malformed/unknown shapes.
    """
    out: Dict[str, List[Dict[str, Any]]] = {"text_messages": [], "unidentified": [], "statuses": [], "ignored": []}
    if not isinstance(payload, dict):
        out["ignored"].append({"reason": "payload is not an object"})
        return out
    for entry in payload.get("entry") or []:
        for change in (entry or {}).get("changes") or []:
            change = change or {}
            if change.get("field") != "messages":
                out["ignored"].append({"reason": f"unsupported field {change.get('field')!r}"})
                continue
            value = change.get("value") or {}
            phone_id = str((value.get("metadata") or {}).get("phone_number_id") or "")
            if expected_phone_number_id and phone_id and phone_id != expected_phone_number_id:
                out["ignored"].append({"reason": "event is for a different phone number id"})
                continue

            for status in value.get("statuses") or []:
                errors = (status or {}).get("errors") or []
                out["statuses"].append({
                    "id": str((status or {}).get("id") or ""),
                    "status": str((status or {}).get("status") or ""),
                    "error_code": (errors[0] or {}).get("code") if errors else None,
                    "error_title": (errors[0] or {}).get("title") if errors else None,
                })

            for message in value.get("messages") or []:
                message = message or {}
                message_id = str(message.get("id") or "")
                if not message_id:
                    continue
                if message.get("type") != "text":
                    out["ignored"].append({"reason": f"unsupported message type {message.get('type')!r}"})
                    continue
                body = str(((message.get("text") or {}).get("body")) or "").strip()
                if not body:
                    continue
                sender_phone = str(message.get("from") or "").strip()
                if sender_phone:
                    out["text_messages"].append({"id": message_id, "from": sender_phone, "text": body[:MAX_TEXT_CHARS]})
                else:
                    user_id = str(message.get("from_user_id") or "").strip()
                    if user_id:
                        out["unidentified"].append({"id": message_id, "user_id": user_id})
                    else:
                        out["ignored"].append({"reason": "message without sender identity"})
    return out


def _process_message(item: Dict[str, Any]) -> None:
    """Background task: never raises; logs ids and outcomes only (no message text, no secrets)."""
    try:
        result = process_incoming_message(
            meta_message_id=item["id"],
            verified_sender_phone=item["from"],
            message_text=item["text"],
        )
        logger.info("Processed message %s -> %s", item["id"], result.get("status"))
    except Exception:
        logger.exception("Processing failed for message %s", item["id"])
        try:
            MetaWhatsAppClient().send_text_message(
                item["from"],
                "SmartBill hit an internal error. Nothing was created or changed. Please try again.",
            )
        except Exception:  # pragma: no cover - best effort only
            logger.exception("Could not send error notice for message %s", item["id"])


def _process_unidentified(item: Dict[str, Any]) -> None:
    try:
        result = reject_unidentified_sender(meta_message_id=item["id"], sender_user_id=item["user_id"])
        logger.warning("Message %s from a sender without a visible phone number -> %s", item["id"], result.get("status"))
    except Exception:
        logger.exception("Handling BSUID-only message %s failed", item["id"])


@app.post("/webhook")
async def receive_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
) -> Dict[str, Any]:
    """Receive verified Meta WhatsApp webhook events and acknowledge quickly."""
    client_ip = request.client.host if request.client else "unknown"
    allowed, retry_after = _ip_limiter.allow(client_ip)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Rate limit exceeded. Retry in {retry_after}s.")

    raw_body = await request.body()
    cfg = get_config()
    if not cfg.wa_app_secret:
        raise HTTPException(status_code=503, detail="WHATSAPP_APP_SECRET is not configured for signature verification.")
    if not verify_meta_signature(raw_body, x_hub_signature_256, cfg.wa_app_secret):
        raise HTTPException(status_code=403, detail="Invalid X-Hub-Signature-256 webhook signature.")

    try:
        payload = json.loads(raw_body)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Request body is not valid JSON.")

    events = extract_events(payload, cfg.wa_phone_number_id)
    for ignored in events["ignored"]:
        logger.info("Ignored webhook item: %s", ignored["reason"])

    for status in events["statuses"]:
        if status["status"] == "failed":
            logger.warning("Delivery FAILED for %s (code %s: %s)", status["id"], status["error_code"], status["error_title"])
        else:
            logger.info("Delivery status for %s: %s", status["id"], status["status"])

    queued = 0
    for item in events["text_messages"]:
        allowed, _ = _sender_limiter.allow(item["from"])
        if not allowed:
            logger.warning("Per-sender rate limit hit; dropping message %s", item["id"])
            continue
        background_tasks.add_task(_process_message, item)
        queued += 1
    for item in events["unidentified"]:
        background_tasks.add_task(_process_unidentified, item)
        queued += 1

    return {"received": True, "queued": queued, "statuses": len(events["statuses"]), "ignored": len(events["ignored"])}
