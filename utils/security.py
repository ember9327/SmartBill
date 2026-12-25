"""Security primitives: password hashing, E.164 phone normalization, HMAC verification, rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple


def hash_password(password: str) -> str:
    """Hash a password using scrypt with a per-user random salt (no plaintext storage)."""
    salt = secrets.token_hex(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=bytes.fromhex(salt),
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt${salt}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Constant-time verification of a password against a stored scrypt hash."""
    try:
        algo, salt_hex, expected_hex = stored_hash.split("$", 2)
        if algo != "scrypt":
            return False
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=16384,
            r=8,
            p=1,
            dklen=32,
        )
        return hmac.compare_digest(derived.hex(), expected_hex)
    except Exception:
        return False


def normalize_phone_e164(raw_phone: str, default_country_code: str = "91") -> str:
    """Normalize a phone number to international digits-only E.164 (e.g. ``919876543210``).

    Matches Meta WhatsApp Cloud API ``from`` field format.
    """
    digits = re.sub(r"\D", "", raw_phone or "")
    if not digits:
        return ""
    if len(digits) == 10 and default_country_code:
        return f"{default_country_code}{digits}"
    if digits.startswith("0") and len(digits) == 11 and default_country_code:
        return f"{default_country_code}{digits[1:]}"
    return digits


def verify_meta_signature(raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Verify Meta webhook ``X-Hub-Signature-256`` header using HMAC-SHA256."""
    if not app_secret or not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False
    received_sig = signature_header.split("=", 1)[1].strip()
    expected_sig = hmac.new(
        app_secret.encode("utf-8"),
        msg=raw_body,
        digestmod=hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(received_sig, expected_sig)


class SlidingWindowRateLimiter:
    """Thread-safe per-key sliding-window rate limiter for webhook endpoints."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> Tuple[bool, int]:
        """Return ``(allowed, retry_after_seconds)``."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0
