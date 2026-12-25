"""Supplier management CRUD and stock-purchase recording service."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from database.db_connection import db_cursor, db_transaction
from services.audit_service import log_audit_event
from utils.constants import get_state_code
from utils.validators import (
    ValidationError,
    parse_decimal,
    parse_positive_int,
    require_non_empty,
    validate_optional_email,
    validate_optional_gstin,
    validate_optional_phone,
)


def validate_supplier_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    name = require_non_empty(data.get("supplier_name"), "Supplier name", 150)
    contact_person = (data.get("contact_person") or "").strip()
    phone = validate_optional_phone(data.get("phone"))
    email = validate_optional_email(data.get("email"))
    address = (data.get("address") or "").strip()
    gstin = validate_optional_gstin(data.get("gstin"))
    state = (data.get("state") or "").strip()
    category = (data.get("category") or "General").strip()
    return {
        "supplier_name": name,
        "contact_person": contact_person,
        "phone": phone,
        "email": email,
        "address": address,
        "gstin": gstin,
        "state": state,
        "state_code": get_state_code(state),
        "category": category or "General",
    }


def _generate_supplier_code(cur, business_id: int) -> str:
    cur.execute("SELECT COALESCE(MAX(supplier_id), 0) AS max_id FROM suppliers WHERE business_id = %s", (business_id,))
    row = cur.fetchone()
    num = int(row["max_id"] if isinstance(row, dict) else row[0]) + 1
    while True:
        code = f"SUP-{num:04d}"
        cur.execute("SELECT 1 FROM suppliers WHERE business_id = %s AND supplier_code = %s", (business_id, code))
        if cur.fetchone() is None:
            return code
        num += 1


def add_supplier(data: Dict[str, Any], business_id: int = 1, actor: str = "desktop") -> Dict[str, Any]:
    cleaned = validate_supplier_payload(data)
    with db_transaction() as (_conn, cur):
        code = _generate_supplier_code(cur, business_id)
        cur.execute(
            """
            INSERT INTO suppliers (
                business_id, supplier_code, supplier_name, contact_person,
                phone, email, address, gstin, state, state_code, category
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                business_id, code, cleaned["supplier_name"], cleaned["contact_person"],
                cleaned["phone"], cleaned["email"], cleaned["address"], cleaned["gstin"],
                cleaned["state"], cleaned["state_code"], cleaned["category"],
            ),
        )
        sid = int(cur.lastrowid)
        log_audit_event(business_id, "SUPPLIER_CREATED", "supplier", sid, cleaned["supplier_name"], actor=actor, cursor=cur)
        cur.execute("SELECT * FROM suppliers WHERE supplier_id = %s", (sid,))
        return cur.fetchone()


def update_supplier(supplier_id: int, data: Dict[str, Any], business_id: int = 1, actor: str = "desktop") -> Dict[str, Any]:
    cleaned = validate_supplier_payload(data)
    with db_transaction() as (_conn, cur):
        cur.execute("SELECT supplier_id FROM suppliers WHERE supplier_id = %s AND business_id = %s AND is_active = 1", (supplier_id, business_id))
        if cur.fetchone() is None:
            raise ValidationError("Supplier not found.")
        cur.execute(
            """
            UPDATE suppliers
            SET supplier_name = %s, contact_person = %s, phone = %s, email = %s,
                address = %s, gstin = %s, state = %s, state_code = %s, category = %s
            WHERE supplier_id = %s AND business_id = %s
            """,
            (
                cleaned["supplier_name"], cleaned["contact_person"], cleaned["phone"], cleaned["email"],
                cleaned["address"], cleaned["gstin"], cleaned["state"], cleaned["state_code"],
                cleaned["category"], supplier_id, business_id,
            ),
        )
        log_audit_event(business_id, "SUPPLIER_UPDATED", "supplier", supplier_id, cleaned["supplier_name"], actor=actor, cursor=cur)
        cur.execute("SELECT * FROM suppliers WHERE supplier_id = %s", (supplier_id,))
        return cur.fetchone()


def list_suppliers(search: str = "", business_id: int = 1) -> List[Dict[str, Any]]:
    clauses = ["s.business_id = %s", "s.is_active = 1"]
    params: List[Any] = [business_id]
    s = (search or "").strip()
    if s:
        like = f"%{s}%"
        clauses.append("(s.supplier_code LIKE %s OR s.supplier_name LIKE %s OR s.phone LIKE %s OR s.category LIKE %s)")
        params.extend([like, like, like, like])
    where_sql = " AND ".join(clauses)
    query = f"""
        SELECT
            s.*,
            COUNT(DISTINCT p.product_id) AS product_count,
            COALESCE(SUM(CASE WHEN m.movement_type = 'PURCHASE' THEN m.quantity_change ELSE 0 END), 0) AS total_units_purchased
        FROM suppliers s
        LEFT JOIN products p ON p.supplier_id = s.supplier_id AND p.is_active = 1
        LEFT JOIN inventory_movements m ON m.supplier_id = s.supplier_id
        WHERE {where_sql}
        GROUP BY s.supplier_id
        ORDER BY s.supplier_name ASC
    """
    with db_cursor(dictionary=True) as cur:
        cur.execute(query, tuple(params))
        return cur.fetchall()


def record_supplier_purchase(
    supplier_id: Optional[int],
    product_id: int,
    quantity_added: object,
    unit_cost: object,
    reason: str = "Stock purchase received",
    business_id: int = 1,
    actor: str = "desktop",
) -> Dict[str, Any]:
    """Record a stock purchase atomically and log it in ``inventory_movements``."""
    qty = parse_positive_int(quantity_added, "Purchase quantity", min_value=1)
    cost = parse_decimal(unit_cost, "Unit cost", min_value=Decimal("0"))
    clean_reason = require_non_empty(reason, "Purchase reason / bill reference", 255)

    with db_transaction() as (_conn, cur):
        cur.execute(
            "SELECT * FROM products WHERE product_id = %s AND business_id = %s AND is_active = 1 FOR UPDATE",
            (product_id, business_id),
        )
        prod = cur.fetchone()
        if prod is None:
            raise ValidationError("Product not found for this business.")

        before = int(prod["quantity"])
        after = before + qty

        cur.execute(
            """
            UPDATE products
            SET quantity = %s,
                purchase_price = %s,
                supplier_id = COALESCE(%s, supplier_id)
            WHERE product_id = %s AND business_id = %s
            """,
            (after, cost, supplier_id, product_id, business_id),
        )
        cur.execute(
            """
            INSERT INTO inventory_movements (
                business_id, product_id, supplier_id, movement_type,
                quantity_change, quantity_before, quantity_after,
                unit_cost, reference_type, reason, created_by
            )
            VALUES (%s, %s, %s, 'PURCHASE', %s, %s, %s, %s, 'SUPPLIER_PURCHASE', %s, %s)
            """,
            (business_id, product_id, supplier_id, qty, before, after, cost, clean_reason, actor),
        )
        mov_id = int(cur.lastrowid)
        log_audit_event(
            business_id, "STOCK_PURCHASE", "product", product_id,
            f"+{qty} units of {prod['product_name']} @ {cost:.2f} ({clean_reason})",
            actor=actor, cursor=cur,
        )
    return {"movement_id": mov_id, "product_name": prod["product_name"], "before": before, "after": after, "added": qty}


def get_supplier_history(supplier_id: int, business_id: int = 1) -> List[Dict[str, Any]]:
    """Return recorded purchase movements for a supplier."""
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT m.*, p.product_code, p.product_name
            FROM inventory_movements m
            INNER JOIN products p ON p.product_id = m.product_id
            WHERE m.supplier_id = %s AND m.business_id = %s
            ORDER BY m.created_at DESC, m.movement_id DESC
            """,
            (supplier_id, business_id),
        )
        return cur.fetchall()
