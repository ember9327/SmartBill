"""Immutable audit-log service for tracking critical business & security actions."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from database.db_connection import db_cursor


def log_audit_event(
    business_id: int,
    action: str,
    entity_type: str,
    entity_id: Optional[object] = None,
    details: str = "",
    actor: str = "desktop",
    cursor=None,
) -> None:
    """Write an audit entry either inside an active transaction cursor or standalone."""
    query = """
        INSERT INTO audit_logs (business_id, actor, action, entity_type, entity_id, details)
        VALUES (%s, %s, %s, %s, %s, %s)
    """
    params = (
        int(business_id),
        (actor or "desktop")[:120],
        action[:80],
        entity_type[:50],
        str(entity_id)[:60] if entity_id is not None else None,
        details[:2000],
    )
    if cursor is not None:
        cursor.execute(query, params)
        return
    try:
        with db_cursor(dictionary=False, commit=True) as cur:
            cur.execute(query, params)
    except Exception:
        # Audit logging fallback must never silently hide real business errors
        raise


def list_audit_logs(business_id: int = 1, limit: int = 200) -> List[Dict[str, Any]]:
    """Return recent audit log entries scoped strictly to ``business_id``."""
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT log_id, business_id, actor, action, entity_type, entity_id, details, created_at
            FROM audit_logs
            WHERE business_id = %s
            ORDER BY log_id DESC
            LIMIT %s
            """,
            (int(business_id), int(limit)),
        )
        return cur.fetchall()
