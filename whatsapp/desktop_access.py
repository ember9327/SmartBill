"""Password-protected hand-out of the database login to the shared desktop app.

Disabled unless DESKTOP_PASSWORD (12+ characters) is set on the server.
Only database settings are returned; WhatsApp and Gemini keys never leave the server.
"""

from __future__ import annotations

import hmac
import logging
import os
import time
from collections import deque

from fastapi import APIRouter, Header, HTTPException, Response

from config import get_config

logger = logging.getLogger("smartbill.desktop")
router = APIRouter()

MIN_PASSWORD_LENGTH = 12
MAX_FAILURES = 5
WINDOW_SECONDS = 600
_failures: deque = deque()


@router.post("/desktop/config")
def desktop_config(response: Response, x_desktop_password: str = Header(default="")) -> dict:
    expected = os.getenv("DESKTOP_PASSWORD", "")
    if len(expected) < MIN_PASSWORD_LENGTH:
        raise HTTPException(status_code=404, detail="Not found")

    # One shared counter: behind a proxy the client address cannot be trusted.
    now = time.monotonic()
    while _failures and _failures[0] <= now - WINDOW_SECONDS:
        _failures.popleft()
    if len(_failures) >= MAX_FAILURES:
        raise HTTPException(status_code=429, detail="Too many wrong passwords. Try again in 10 minutes.")

    if not hmac.compare_digest(x_desktop_password.encode(), expected.encode()):
        _failures.append(now)
        logger.warning("Wrong desktop password")
        raise HTTPException(status_code=401, detail="Wrong password.")

    response.headers["Cache-Control"] = "no-store"
    cfg = get_config()
    return {
        "DB_HOST": cfg.db_host,
        "DB_PORT": str(cfg.db_port),
        "DB_USER": cfg.db_user,
        "DB_PASSWORD": cfg.db_password,
        "DB_NAME": cfg.db_name,
    }
