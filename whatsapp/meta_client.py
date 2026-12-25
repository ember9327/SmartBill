"""Official Meta WhatsApp Business Platform Cloud API client.

Uses ONLY Meta's official Graph API (no browser automation, scraping or unofficial libraries).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx

from config import get_config

logger = logging.getLogger("smartbill.meta")

# Friendly explanations for the Meta error codes beginners hit most often while testing.
_META_HINTS = {
    190: "The access token is invalid or expired. Temporary tokens expire quickly: generate a new one "
         "(WhatsApp > API Setup) and update WHATSAPP_ACCESS_TOKEN.",
    131030: "The recipient is not on the test number's allowed list. Add it under WhatsApp > API Setup > "
            "To > Manage phone number list.",
    131047: "More than 24 hours have passed since the user last messaged the business number, so a "
            "free-form message is not allowed. Ask them to send a message first (or use an approved template).",
}


def get_meta_config() -> Dict[str, str]:
    """Meta settings as a plain dict (keys unchanged for backward compatibility)."""
    cfg = get_config()
    return {
        "api_version": cfg.wa_api_version,
        "access_token": cfg.wa_access_token,
        "phone_number_id": cfg.wa_phone_number_id,
        "verify_token": cfg.wa_verify_token,
        "app_secret": cfg.wa_app_secret,
    }


def is_meta_configured() -> bool:
    cfg = get_meta_config()
    return bool(cfg["access_token"] and cfg["phone_number_id"])


def describe_meta_error(resp: httpx.Response) -> str:
    """Turn a failed Graph API response into a short, actionable message (never includes the token)."""
    try:
        err = resp.json().get("error", {})
    except Exception:
        err = {}
    code = err.get("code")
    detail = err.get("message") or resp.text[:200]
    hint = _META_HINTS.get(code, "")
    return f"Meta API HTTP {resp.status_code} (code {code}): {detail} {hint}".strip()


class MetaWhatsAppClient:
    """Client for sending text messages and PDF documents via the Cloud API."""

    def __init__(self, timeout: float = 20.0):
        self.timeout = timeout

    def _base_url(self) -> str:
        cfg = get_meta_config()
        return f"https://graph.facebook.com/{cfg['api_version']}/{cfg['phone_number_id']}"

    def _auth_headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {get_meta_config()['access_token']}"}

    def send_text_message(
        self, to_e164: str, text: str, recipient_bsuid: Optional[str] = None
    ) -> Tuple[bool, str]:
        """Send a WhatsApp text reply. Use ``recipient_bsuid`` only for users whose phone is hidden."""
        if not is_meta_configured():
            return False, "Meta WhatsApp Cloud API credentials are not configured in .env."
        payload: Dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "type": "text",
            "text": {"preview_url": False, "body": text[:4000]},
        }
        if recipient_bsuid:
            payload["recipient"] = recipient_bsuid
        else:
            payload["to"] = to_e164
        try:
            resp = httpx.post(f"{self._base_url()}/messages", json=payload, headers=self._auth_headers(), timeout=self.timeout)
            if 200 <= resp.status_code < 300:
                return True, resp.text
            msg = describe_meta_error(resp)
            logger.warning("Text send failed: %s", msg)
            return False, msg
        except Exception as exc:
            logger.warning("Text send error: %s", exc)
            return False, f"Meta text delivery failed: {exc}"

    def upload_pdf_media(self, pdf_path: Path) -> Tuple[bool, str]:
        """Upload a generated PDF to Meta's media endpoint and return its ``media_id``."""
        if not is_meta_configured():
            return False, "Meta WhatsApp Cloud API credentials are not configured."
        path = Path(pdf_path)
        if not path.exists():
            return False, f"PDF not found: {path}"
        try:
            with path.open("rb") as f:
                files = {"file": (path.name, f, "application/pdf")}
                data = {"messaging_product": "whatsapp", "type": "application/pdf"}
                resp = httpx.post(f"{self._base_url()}/media", headers=self._auth_headers(), data=data, files=files, timeout=self.timeout)
            if 200 <= resp.status_code < 300:
                media_id = resp.json().get("id", "")
                if media_id:
                    return True, media_id
            msg = describe_meta_error(resp)
            logger.warning("Media upload failed: %s", msg)
            return False, msg
        except Exception as exc:
            logger.warning("Media upload error: %s", exc)
            return False, f"Media upload error: {exc}"

    def send_pdf_document(self, to_e164: str, pdf_path: Path, caption: str = "") -> Tuple[bool, str]:
        """Upload and deliver a PDF invoice directly over the WhatsApp Cloud API."""
        ok, media_or_err = self.upload_pdf_media(pdf_path)
        if not ok:
            return False, media_or_err
        payload: Dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_e164,
            "type": "document",
            "document": {"id": media_or_err, "filename": Path(pdf_path).name, "caption": caption[:1024]},
        }
        try:
            resp = httpx.post(f"{self._base_url()}/messages", json=payload, headers=self._auth_headers(), timeout=self.timeout)
            if 200 <= resp.status_code < 300:
                return True, resp.text
            msg = describe_meta_error(resp)
            logger.warning("Document send failed: %s", msg)
            return False, msg
        except Exception as exc:
            logger.warning("Document send error: %s", exc)
            return False, f"Document delivery error: {exc}"
