"""MySQL connection management and transaction helpers for SmartBill.

Reads credentials strictly from environment variables or a local ``.env`` file
excluded from version control. Never hardcodes database passwords.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Generator, Optional, Tuple

from dotenv import load_dotenv

try:
    import mysql.connector
    from mysql.connector import Error as MySQLError
except ImportError as exc:  # pragma: no cover - surfaced clearly at runtime
    mysql = None  # type: ignore[assignment]
    MySQLError = Exception  # type: ignore[assignment,misc]
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"


class DatabaseError(Exception):
    """Raised when a database configuration, connection, or query error occurs."""


@dataclass(frozen=True)
class DBConfig:
    """Immutable MySQL connection configuration."""

    host: str = "localhost"
    port: int = 3306
    user: str = "root"
    password: str = ""
    database: str = "smartbill_db"


def load_env(env_path: Optional[Path] = None, override: bool = False) -> Path:
    """Load database settings from ``.env`` if the file exists."""
    target = Path(os.getenv("SMARTBILL_ENV_FILE", str(env_path or DEFAULT_ENV_PATH)))
    if target.exists():
        load_dotenv(dotenv_path=target, override=override)
    return target


def get_db_config(reload_env: bool = False) -> DBConfig:
    """Read MySQL connection configuration from environment variables."""
    load_env(override=reload_env)
    port_raw = os.getenv("DB_PORT", "3306").strip() or "3306"
    try:
        port = int(port_raw)
    except ValueError as exc:
        raise DatabaseError(f"Invalid DB_PORT value: '{port_raw}'. Must be an integer.") from exc

    return DBConfig(
        host=os.getenv("DB_HOST", "localhost").strip() or "localhost",
        port=port,
        user=os.getenv("DB_USER", "root").strip() or "root",
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "smartbill_db").strip() or "smartbill_db",
    )


def save_env_config(config: DBConfig, env_path: Optional[Path] = None) -> Path:
    """Persist database credentials to the local ``.env`` file."""
    target = Path(os.getenv("SMARTBILL_ENV_FILE", str(env_path or DEFAULT_ENV_PATH)))
    # Quote password safely so special characters survive dotenv parsing.
    escaped_pw = config.password.replace("\\", "\\\\").replace('"', '\\"')
    content = (
        "# Local SmartBill MySQL credentials (excluded from git)\n"
        f"DB_HOST={config.host}\n"
        f"DB_PORT={config.port}\n"
        f"DB_USER={config.user}\n"
        f'DB_PASSWORD="{escaped_pw}"\n'
        f"DB_NAME={config.database}\n"
    )
    target.write_text(content, encoding="utf-8")
    load_env(target, override=True)
    return target


def _ensure_driver() -> None:
    if mysql is None:
        raise DatabaseError(
            "mysql-connector-python is not installed. "
            "Run: pip install -r requirements.txt"
        ) from _IMPORT_ERROR


def get_connection(
    config: Optional[DBConfig] = None,
    include_database: bool = True,
    timeout: int = 5,
):
    """Open and return a new MySQL connection."""
    _ensure_driver()
    cfg = config or get_db_config()
    kwargs = {
        "host": cfg.host,
        "port": cfg.port,
        "user": cfg.user,
        "password": cfg.password,
        "connection_timeout": timeout,
        "charset": "utf8mb4",
        "collation": "utf8mb4_unicode_ci",
        "use_pure": True,
    }
    if include_database:
        kwargs["database"] = cfg.database
    try:
        return mysql.connector.connect(**kwargs)
    except MySQLError as exc:
        raise DatabaseError(format_mysql_error(exc, cfg)) from exc


def format_mysql_error(exc: Exception, cfg: Optional[DBConfig] = None) -> str:
    """Translate common MySQL error codes into clear user-facing guidance."""
    errno = getattr(exc, "errno", None)
    host_info = f"{cfg.host}:{cfg.port}" if cfg else "MySQL server"
    if errno == 1045:
        return (
            f"Access denied for user '{cfg.user if cfg else 'user'}' at {host_info}. "
            "Check DB_USER and DB_PASSWORD in your .env file."
        )
    if errno == 1049:
        return (
            f"Database '{cfg.database if cfg else ''}' does not exist. "
            "Run 'python -m database.db_setup' or initialize the database from Settings."
        )
    if errno in (2003, 2002):
        return (
            f"Cannot reach {host_info}. Ensure the MySQL service is running "
            "and DB_HOST/DB_PORT are correct."
        )
    if errno == 1062:
        return f"Duplicate record error: {exc}"
    if errno == 1451:
        return "This record is linked to existing transactions and cannot be deleted."
    return f"MySQL error: {exc}"


def test_connection(
    config: Optional[DBConfig] = None,
    include_database: bool = True,
) -> Tuple[bool, str]:
    """Check connectivity and return ``(success, message)``."""
    conn = None
    try:
        cfg = config or get_db_config()
        conn = get_connection(cfg, include_database=include_database, timeout=5)
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT VERSION()")
            version_row = cursor.fetchone()
            version = version_row[0] if version_row else "unknown"
        finally:
            cursor.close()
        target = f"{cfg.database} @ {cfg.host}:{cfg.port}" if include_database else f"{cfg.host}:{cfg.port}"
        return True, f"Connected to {target} (MySQL {version})."
    except DatabaseError as exc:
        return False, str(exc)
    except Exception as exc:
        return False, f"Unexpected connection error: {exc}"
    finally:
        if conn is not None and conn.is_connected():
            conn.close()


@contextmanager
def db_cursor(
    dictionary: bool = True,
    commit: bool = False,
    config: Optional[DBConfig] = None,
) -> Generator:
    """Yield a managed MySQL cursor and close resources cleanly."""
    conn = get_connection(config=config, include_database=True)
    cursor = conn.cursor(dictionary=dictionary)
    try:
        yield cursor
        if commit:
            conn.commit()
    except MySQLError as exc:
        if commit:
            conn.rollback()
        raise DatabaseError(format_mysql_error(exc, config)) from exc
    except Exception:
        if commit:
            conn.rollback()
        raise
    finally:
        cursor.close()
        if conn.is_connected():
            conn.close()


@contextmanager
def db_transaction(
    dictionary: bool = True,
    config: Optional[DBConfig] = None,
) -> Generator[Tuple, None, None]:
    """Execute multiple SQL statements atomically.

    Yields ``(connection, cursor)``. Commits only if the entire block succeeds;
    rolls back completely on any raised exception.
    """
    conn = get_connection(config=config, include_database=True)
    conn.autocommit = False
    cursor = conn.cursor(dictionary=dictionary)
    try:
        yield conn, cursor
        conn.commit()
    except MySQLError as exc:
        conn.rollback()
        raise DatabaseError(format_mysql_error(exc, config)) from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        if conn.is_connected():
            conn.close()


def schema_is_initialized(config: Optional[DBConfig] = None) -> Tuple[bool, str]:
    """Verify that all required SmartBill tables exist in the database."""
    required = {
        "businesses",
        "business_settings",
        "suppliers",
        "products",
        "inventory_movements",
        "customers",
        "invoices",
        "invoice_items",
        "payments",
        "document_files",
        "whatsapp_authorized_numbers",
        "whatsapp_messages",
        "whatsapp_sessions",
        "audit_logs",
    }
    try:
        with db_cursor(dictionary=False, config=config) as cur:
            cur.execute("SHOW TABLES")
            existing = {row[0].lower() for row in cur.fetchall()}
        missing = sorted(required - existing)
        if missing:
            return False, f"Missing tables: {', '.join(missing)}"
        return True, "All required tables are present."
    except DatabaseError as exc:
        return False, str(exc)
