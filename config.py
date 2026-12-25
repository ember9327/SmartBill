"""Central, validated configuration for SmartBill AI (desktop app + FastAPI WhatsApp backend).

This is the single place that:
  * reads environment variables (process environment first, then a local ``.env`` file),
  * accepts the older variable names used by earlier SmartBill versions (aliases),
  * validates values and produces beginner-friendly error messages,
  * masks secrets so they are never printed or logged.

Check your setup any time with:

    python -m config                 # desktop-app checks
    python -m config --component api # WhatsApp backend checks
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from database.db_connection import load_env

# Meta's own current "Get started" guide (updated Nov 2026) uses Graph API v23.0 in its examples.
# Always check Meta's changelog before relying on this default; override with WHATSAPP_API_VERSION.
DEFAULT_GRAPH_API_VERSION = "v23.0"

VALID_APP_ENVS = ("development", "production")

# Canonical name -> older names that still work (so existing .env files keep working).
_ALIASES: Dict[str, Tuple[str, ...]] = {
    "WHATSAPP_APP_SECRET": ("META_APP_SECRET",),
    "WHATSAPP_API_VERSION": ("META_GRAPH_API_VERSION",),
    "API_HOST": ("BACKEND_HOST",),
    "API_PORT": ("BACKEND_PORT",),
}

SECRET_VARS = (
    "DB_PASSWORD",
    "GEMINI_API_KEY",
    "WHATSAPP_ACCESS_TOKEN",
    "WHATSAPP_VERIFY_TOKEN",
    "WHATSAPP_APP_SECRET",
    "IRP_API_KEY",
    "IRP_CLIENT_SECRET",
)

_PLACEHOLDER_PREFIXES = ("your_", "your-", "changeme", "change_me", "replace_", "paste_", "xxx", "<")


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


def _env(name: str, default: str = "") -> str:
    """Return a trimmed env value, trying the canonical name then legacy aliases."""
    load_env()
    for key in (name, *_ALIASES.get(name, ())):
        value = os.getenv(key)
        if value is not None and value.strip():
            return value.strip()
    return default


def _int(name: str, default: int) -> int:
    raw = _env(name)
    return int(raw) if re.fullmatch(r"\d+", raw or "") else default


@dataclass(frozen=True)
class AppConfig:
    app_env: str
    log_level: str
    db_host: str
    db_port: int
    db_user: str
    db_password: str
    db_name: str
    default_business_id: int
    gemini_api_key: str
    gemini_model: str
    wa_access_token: str
    wa_phone_number_id: str
    wa_business_account_id: str
    wa_verify_token: str
    wa_app_secret: str
    wa_api_version: str
    api_host: str
    api_port: int
    public_base_url: str
    confirmation_ttl_minutes: int
    rate_limit_per_minute: int

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


def get_config() -> AppConfig:
    """Build a fresh config snapshot from the current environment (never raises)."""
    return AppConfig(
        app_env=(_env("APP_ENV", "development") or "development").lower(),
        log_level=(_env("LOG_LEVEL", "INFO") or "INFO").upper(),
        db_host=_env("DB_HOST", "localhost"),
        db_port=_int("DB_PORT", 3306),
        db_user=_env("DB_USER", "root"),
        db_password=os.getenv("DB_PASSWORD", ""),
        db_name=_env("DB_NAME", "smartbill_db"),
        default_business_id=_int("DEFAULT_BUSINESS_ID", 1),
        gemini_api_key=_env("GEMINI_API_KEY"),
        gemini_model=_env("GEMINI_MODEL", "gemini-2.5-flash"),
        wa_access_token=_env("WHATSAPP_ACCESS_TOKEN"),
        wa_phone_number_id=_env("WHATSAPP_PHONE_NUMBER_ID"),
        wa_business_account_id=_env("WHATSAPP_BUSINESS_ACCOUNT_ID"),
        wa_verify_token=_env("WHATSAPP_VERIFY_TOKEN"),
        wa_app_secret=_env("WHATSAPP_APP_SECRET"),
        wa_api_version=_env("WHATSAPP_API_VERSION", DEFAULT_GRAPH_API_VERSION),
        api_host=_env("API_HOST", "0.0.0.0"),
        api_port=_int("API_PORT", 8000),
        public_base_url=_env("PUBLIC_BASE_URL").rstrip("/"),
        confirmation_ttl_minutes=_int("CONFIRMATION_TTL_MINUTES", 15),
        rate_limit_per_minute=_int("RATE_LIMIT_PER_MINUTE", 30),
    )


def default_business_id() -> int:
    """Business used by the single-business desktop app (``DEFAULT_BUSINESS_ID``, default 1)."""
    return get_config().default_business_id


def webhook_url() -> str:
    base = get_config().public_base_url
    return f"{base}/webhook" if base else ""


# ----------------------------------------------------------------------------- validation

_WHERE_TO_FIND = {
    "WHATSAPP_VERIFY_TOKEN": "any random string YOU invent; the same value goes into Meta's webhook settings",
    "WHATSAPP_APP_SECRET": "Meta App Dashboard > App settings > Basic > App secret",
    "WHATSAPP_ACCESS_TOKEN": "Meta App Dashboard > WhatsApp > API Setup > Generate access token",
    "WHATSAPP_PHONE_NUMBER_ID": "Meta App Dashboard > WhatsApp > API Setup (shown under the 'From' number)",
}


@dataclass
class ConfigReport:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def format_errors(self) -> str:
        lines = ["SmartBill configuration problem(s) - fix these in your .env file (see ENV_SETUP.md):"]
        lines += [f"  - {e}" for e in self.errors]
        return "\n".join(lines)


def _looks_like_placeholder(value: str) -> bool:
    return value.lower().startswith(_PLACEHOLDER_PREFIXES)


def validate(component: str = "desktop") -> ConfigReport:
    """Validate configuration for ``"desktop"`` or ``"api"`` (WhatsApp backend)."""
    if component not in ("desktop", "api"):
        raise ValueError("component must be 'desktop' or 'api'")
    cfg = get_config()
    rep = ConfigReport()

    if cfg.app_env not in VALID_APP_ENVS:
        rep.errors.append(f"APP_ENV must be one of {VALID_APP_ENVS}, got '{cfg.app_env}'.")
    if cfg.log_level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
        rep.errors.append(f"LOG_LEVEL '{cfg.log_level}' is not valid (use DEBUG, INFO, WARNING or ERROR).")

    for name in ("DB_PORT", "API_PORT", "DEFAULT_BUSINESS_ID", "CONFIRMATION_TTL_MINUTES", "RATE_LIMIT_PER_MINUTE"):
        raw = _env(name)
        if raw and not re.fullmatch(r"\d+", raw):
            rep.errors.append(f"{name} must be a whole number, got '{raw}'.")

    if cfg.is_production:
        if not cfg.db_password:
            rep.errors.append("DB_PASSWORD is empty. Production must use a password-protected MySQL user.")
        if cfg.db_user == "root":
            rep.warnings.append("DB_USER is 'root'. Create a dedicated MySQL user for SmartBill in production.")

    if component == "api":
        required = ("WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID")
        values = {
            "WHATSAPP_VERIFY_TOKEN": cfg.wa_verify_token,
            "WHATSAPP_APP_SECRET": cfg.wa_app_secret,
            "WHATSAPP_ACCESS_TOKEN": cfg.wa_access_token,
            "WHATSAPP_PHONE_NUMBER_ID": cfg.wa_phone_number_id,
        }
        for name in required:
            value = values[name]
            if not value:
                rep.errors.append(f"{name} is missing. Where to get it: {_WHERE_TO_FIND[name]}.")
            elif _looks_like_placeholder(value):
                rep.errors.append(f"{name} still contains a placeholder value. Replace it with the real value.")
        if not re.fullmatch(r"v\d+\.\d+", cfg.wa_api_version):
            rep.errors.append(f"WHATSAPP_API_VERSION must look like 'v23.0', got '{cfg.wa_api_version}'.")
        if cfg.wa_verify_token and len(cfg.wa_verify_token) < 8:
            (rep.errors if cfg.is_production else rep.warnings).append(
                "WHATSAPP_VERIFY_TOKEN is very short; use at least 16 random characters."
            )
        if cfg.is_production:
            if not cfg.public_base_url.startswith("https://"):
                rep.errors.append("PUBLIC_BASE_URL must be a public https:// address in production.")
        elif not cfg.public_base_url:
            rep.warnings.append("PUBLIC_BASE_URL is not set (optional in development; only used to print your webhook URL).")
        if not cfg.gemini_api_key:
            rep.warnings.append(
                "GEMINI_API_KEY is not set: natural-language invoicing is off; only exact commands "
                "(CONFIRM, CANCEL, 'today sales', 'low stock' ...) will work."
            )
    return rep


def require(component: str = "desktop") -> AppConfig:
    """Validate and return the config, or raise :class:`ConfigError` listing every problem."""
    report = validate(component)
    if not report.ok:
        raise ConfigError(report.format_errors())
    return get_config()


# ----------------------------------------------------------------------------- secrets & logging

def mask_secret(value: str) -> str:
    """Show only the last 4 characters of long secrets (never the whole value)."""
    if not value:
        return "(not set)"
    return f"****{value[-4:]}" if len(value) >= 12 else "****"


def _secret_values() -> List[str]:
    load_env()
    out: List[str] = []
    for name in SECRET_VARS:
        for key in (name, *_ALIASES.get(name, ())):
            val = os.getenv(key, "")
            if len(val) >= 6:
                out.append(val)
    return out


class SecretRedactingFilter(logging.Filter):
    """Replace any configured secret value found in a log line with ``***``."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        redacted = message
        for secret in _secret_values():
            if secret in redacted:
                redacted = redacted.replace(secret, "***")
        if redacted != message:
            record.msg, record.args = redacted, ()
        return True


_LOGGING_READY = False


def configure_logging() -> None:
    """Configure console logging at LOG_LEVEL with secret redaction (safe to call repeatedly)."""
    global _LOGGING_READY
    cfg = get_config()
    level = getattr(logging, cfg.log_level, logging.INFO)
    if not _LOGGING_READY:
        logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        _LOGGING_READY = True
    root = logging.getLogger()
    root.setLevel(level)
    redactor = SecretRedactingFilter()
    for handler in list(root.handlers):
        if not any(isinstance(f, SecretRedactingFilter) for f in handler.filters):
            handler.addFilter(redactor)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(f, SecretRedactingFilter) for f in handler.filters):
                handler.addFilter(redactor)


# ----------------------------------------------------------------------------- CLI

def _print_status(component: str) -> int:
    cfg = get_config()
    rows = [
        ("APP_ENV", cfg.app_env, False),
        ("DB_HOST", cfg.db_host, False),
        ("DB_PORT", str(cfg.db_port), False),
        ("DB_USER", cfg.db_user, False),
        ("DB_PASSWORD", cfg.db_password, True),
        ("DB_NAME", cfg.db_name, False),
        ("GEMINI_API_KEY", cfg.gemini_api_key, True),
        ("GEMINI_MODEL", cfg.gemini_model, False),
        ("WHATSAPP_ACCESS_TOKEN", cfg.wa_access_token, True),
        ("WHATSAPP_PHONE_NUMBER_ID", cfg.wa_phone_number_id, False),
        ("WHATSAPP_BUSINESS_ACCOUNT_ID", cfg.wa_business_account_id, False),
        ("WHATSAPP_VERIFY_TOKEN", cfg.wa_verify_token, True),
        ("WHATSAPP_APP_SECRET", cfg.wa_app_secret, True),
        ("WHATSAPP_API_VERSION", cfg.wa_api_version, False),
        ("PUBLIC_BASE_URL", cfg.public_base_url, False),
    ]
    print(f"SmartBill configuration check ({component})\n")
    for name, value, secret in rows:
        shown = mask_secret(value) if secret else (value or "(not set)")
        print(f"  {name:<30} {shown}")
    report = validate(component)
    print()
    for w in report.warnings:
        print(f"  WARNING: {w}")
    for e in report.errors:
        print(f"  ERROR:   {e}")
    if report.ok:
        print("Result: OK")
        if component == "api" and webhook_url():
            print(f"Webhook callback URL to paste into Meta: {webhook_url()}")
        return 0
    print("Result: FIX THE ERRORS ABOVE")
    return 1


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check SmartBill configuration (secrets are masked).")
    parser.add_argument("--component", choices=("desktop", "api"), default="desktop")
    args = parser.parse_args(argv)
    return _print_status(args.component)


if __name__ == "__main__":
    sys.exit(main())
