"""Unit tests for config.py (no network, no database)."""
import logging

import pytest

import config

ALL_VARS = [
    "APP_ENV", "LOG_LEVEL", "DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME", "DEFAULT_BUSINESS_ID",
    "GEMINI_API_KEY", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_VERIFY_TOKEN",
    "WHATSAPP_APP_SECRET", "META_APP_SECRET", "WHATSAPP_API_VERSION", "META_GRAPH_API_VERSION",
    "API_HOST", "BACKEND_HOST", "API_PORT", "BACKEND_PORT", "PUBLIC_BASE_URL",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    for name in ALL_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SMARTBILL_ENV_FILE", str(tmp_path / "missing.env"))


def _full_api_env(monkeypatch):
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verify-token-123456")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret-abcdef123456")
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "EAAB-access-token-xyz-987654")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123456789012345")


def test_defaults_and_desktop_needs_nothing_extra():
    cfg = config.get_config()
    assert cfg.app_env == "development" and cfg.db_port == 3306 and cfg.wa_api_version == "v23.0"
    assert config.validate("desktop").ok


def test_api_reports_every_missing_variable_with_guidance():
    rep = config.validate("api")
    text = rep.format_errors()
    for name in ("WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID"):
        assert name in text
    assert "API Setup" in text
    with pytest.raises(config.ConfigError):
        config.require("api")


def test_legacy_aliases_still_work_and_canonical_wins(monkeypatch):
    monkeypatch.setenv("META_APP_SECRET", "legacy-secret-value")
    assert config.get_config().wa_app_secret == "legacy-secret-value"
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "new-secret-value")
    assert config.get_config().wa_app_secret == "new-secret-value"
    monkeypatch.setenv("BACKEND_PORT", "9000")
    assert config.get_config().api_port == 9000


def test_valid_api_config_passes_with_warnings_only(monkeypatch):
    _full_api_env(monkeypatch)
    rep = config.validate("api")
    assert rep.ok
    assert any("GEMINI_API_KEY" in w for w in rep.warnings)


def test_placeholder_and_bad_values_rejected(monkeypatch):
    _full_api_env(monkeypatch)
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "your_access_token_here")
    monkeypatch.setenv("DB_PORT", "abc")
    monkeypatch.setenv("WHATSAPP_API_VERSION", "23")
    text = config.validate("api").format_errors()
    assert "placeholder" in text and "DB_PORT" in text and "WHATSAPP_API_VERSION" in text


def test_production_is_strict(monkeypatch):
    _full_api_env(monkeypatch)
    monkeypatch.setenv("APP_ENV", "production")
    text = config.validate("api").format_errors()
    assert "DB_PASSWORD" in text and "PUBLIC_BASE_URL" in text
    monkeypatch.setenv("DB_PASSWORD", "s3cret-db-pass")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://billing.example.com/")
    assert config.validate("api").ok
    assert config.webhook_url() == "https://billing.example.com/webhook"


def test_invalid_app_env(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    assert not config.validate("desktop").ok


def test_mask_secret_never_returns_full_value():
    assert config.mask_secret("") == "(not set)"
    assert config.mask_secret("short") == "****"
    assert config.mask_secret("EAAB-access-token-xyz-987654") == "****7654"


def test_log_filter_redacts_secrets(monkeypatch):
    _full_api_env(monkeypatch)
    rec = logging.LogRecord("t", logging.INFO, __file__, 1, "token is %s", ("EAAB-access-token-xyz-987654",), None)
    config.SecretRedactingFilter().filter(rec)
    assert "EAAB-access-token" not in rec.getMessage() and "***" in rec.getMessage()


def test_cli_exit_codes(monkeypatch, capsys):
    assert config.main(["--component", "api"]) == 1
    out = capsys.readouterr().out
    assert "FIX THE ERRORS" in out
    _full_api_env(monkeypatch)
    assert config.main(["--component", "api"]) == 0
    out = capsys.readouterr().out
    assert "abcdef123456" not in out and "EAAB-access-token-xyz" not in out  # secrets masked
