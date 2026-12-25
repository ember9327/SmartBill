"""Inventory movement ledger, adjustments, and valuation service."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from database.db_connection import db_cursor, db_transaction
from services.audit_service import log_audit_event
from utils.validators import ValidationError, parse_positive_int, require_non_empty


def record_stock_movement_in_tx(
    cur,
    *,
    business_id: int,
    product_id: int,
    movement_type: str,
    quantity_change: int,
    quantity_before: int,
    quantity_after: int,
    reason: str,
    reference_type: str = "",
    reference_id: Optional[int] = None,
    unit_cost: Optional[Decimal] = None,
    supplier_id: Optional[int] = None,
    actor: str = "desktop",
) -> None:
    """Write an immutable movement record using an existing DB transaction cursor."""
    cur.execute(
        """
        INSERT INTO inventory_movements (
            business_id, product_id, supplier_id, movement_type,
            quantity_change, quantity_before, quantity_after,
            unit_cost, reference_type, reference_id, reason, created_by
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            business_id, product_id, supplier_id, movement_type,
            int(quantity_change), int(quantity_before), int(quantity_after),
            unit_cost, reference_type[:40] if reference_type else None,
            reference_id, reason[:255], actor[:100],
        ),
    )


def adjust_stock(
    product_id: int,
    new_quantity: object,
    reason: str,
    business_id: int = 1,
    actor: str = "desktop",
) -> Dict[str, Any]:
    """Adjust a product's stock level explicitly with a mandatory reason."""
    target_qty = parse_positive_int(new_quantity, "New stock quantity", min_value=0)
    clean_reason = require_non_empty(reason, "Adjustment reason", 255)

    with db_transaction() as (_conn, cur):
        cur.execute(
            "SELECT * FROM products WHERE product_id = %s AND business_id = %s AND is_active = 1 FOR UPDATE",
            (product_id, business_id),
        )
        prod = cur.fetchone()
        if prod is None:
            raise ValidationError("Product not found.")
        before = int(prod["quantity"])
        delta = target_qty - before
        if delta == 0:
            raise ValidationError("New quantity matches current stock; no adjustment needed.")

        cur.execute(
            "UPDATE products SET quantity = %s WHERE product_id = %s AND business_id = %s",
            (target_qty, product_id, business_id),
        )
        record_stock_movement_in_tx(
            cur,
            business_id=business_id,
            product_id=product_id,
            movement_type="ADJUSTMENT",
            quantity_change=delta,
            quantity_before=before,
            quantity_after=target_qty,
            reason=clean_reason,
            reference_type="MANUAL_ADJUSTMENT",
            actor=actor,
        )
        log_audit_event(
            business_id, "STOCK_ADJUSTMENT", "product", product_id,
            f"{prod['product_name']}: {before} -> {target_qty} ({clean_reason})",
            actor=actor, cursor=cur,
        )
    return {"product_id": product_id, "before": before, "after": target_qty, "delta": delta}


def list_stock_movements(
    business_id: int = 1,
    product_id: Optional[int] = None,
    limit: int = 200,
) -> List[Dict[str, Any]]:
    """Return inventory movement history scoped to ``business_id``."""
    clauses = ["m.business_id = %s"]
    params: List[Any] = [business_id]
    if product_id is not None:
        clauses.append("m.product_id = %s")
        params.append(product_id)
    params.append(int(limit))
    where_sql = " AND ".join(clauses)
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            f"""
            SELECT m.*, p.product_code, p.product_name, s.supplier_name
            FROM inventory_movements m
            INNER JOIN products p ON p.product_id = m.product_id
            LEFT JOIN suppliers s ON s.supplier_id = m.supplier_id
            WHERE {where_sql}
            ORDER BY m.created_at DESC, m.movement_id DESC
            LIMIT %s
            """,
            tuple(params),
        )
        return cur.fetchall()


def get_inventory_valuation(business_id: int = 1) -> Dict[str, Any]:
    """Compute cost value, retail value, low-stock and out-of-stock counts."""
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT
                COUNT(*) AS total_skus,
                COALESCE(SUM(quantity), 0) AS total_units,
                COALESCE(SUM(quantity * purchase_price), 0.00) AS cost_value,
                COALESCE(SUM(quantity * selling_price), 0.00) AS retail_value,
                SUM(CASE WHEN quantity = 0 THEN 1 ELSE 0 END) AS out_of_stock_count,
                SUM(CASE WHEN quantity > 0 AND quantity <= min_stock_threshold THEN 1 ELSE 0 END) AS low_stock_count
            FROM products
            WHERE business_id = %s AND is_active = 1
            """,
            (business_id,),
        )
        row = cur.fetchone() or {}
    return {
        "total_skus": int(row.get("total_skus") or 0),
        "total_units": int(row.get("total_units") or 0),
        "cost_value": Decimal(str(row.get("cost_value") or "0.00")),
        "retail_value": Decimal(str(row.get("retail_value") or "0.00")),
        "out_of_stock_count": int(row.get("out_of_stock_count") or 0),
        "low_stock_count": int(row.get("low_stock_count") or 0),
    }
