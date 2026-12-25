"""Customer management CRUD and purchase-history service for SmartBill."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from database.db_connection import db_cursor, db_transaction
from utils.validators import (
    ValidationError,
    require_non_empty,
    validate_optional_email,
    validate_optional_phone,
)


def validate_customer_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    """Validate and normalize customer input fields."""
    name = require_non_empty(data.get("customer_name"), "Customer name", 150)
    phone = validate_optional_phone(data.get("phone"))
    email = validate_optional_email(data.get("email"))
    address = (data.get("address") or "").strip()
    state = (data.get("state") or "").strip()
    return {
        "customer_name": name,
        "phone": phone,
        "email": email,
        "address": address,
        "state": state,
    }


def _generate_customer_code(cur) -> str:
    """Generate the next unique human-readable customer code (CUST-0001)."""
    cur.execute("SELECT COALESCE(MAX(customer_id), 0) AS max_id FROM customers")
    row = cur.fetchone()
    next_num = int(row["max_id"] if isinstance(row, dict) else row[0]) + 1
    candidate = f"CUST-{next_num:04d}"
    while True:
        cur.execute("SELECT 1 FROM customers WHERE customer_code = %s", (candidate,))
        if cur.fetchone() is None:
            return candidate
        next_num += 1
        candidate = f"CUST-{next_num:04d}"


def add_customer(data: Dict[str, Any]) -> Dict[str, Any]:
    """Create a new customer profile with an auto-generated code."""
    cleaned = validate_customer_payload(data)
    with db_transaction() as (_conn, cur):
        code = _generate_customer_code(cur)
        cur.execute(
            """
            INSERT INTO customers (customer_code, customer_name, phone, email, address, state)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                code,
                cleaned["customer_name"],
                cleaned["phone"],
                cleaned["email"],
                cleaned["address"],
                cleaned["state"],
            ),
        )
        new_id = cur.lastrowid
        cur.execute("SELECT * FROM customers WHERE customer_id = %s", (new_id,))
        return cur.fetchone()


def update_customer(customer_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
    """Update an existing customer's profile details."""
    cleaned = validate_customer_payload(data)
    with db_cursor(dictionary=True, commit=True) as cur:
        cur.execute(
            "SELECT customer_id FROM customers WHERE customer_id = %s AND is_active = 1",
            (customer_id,),
        )
        if cur.fetchone() is None:
            raise ValidationError("Customer not found.")

        cur.execute(
            """
            UPDATE customers
            SET customer_name = %s,
                phone = %s,
                email = %s,
                address = %s,
                state = %s
            WHERE customer_id = %s
            """,
            (
                cleaned["customer_name"],
                cleaned["phone"],
                cleaned["email"],
                cleaned["address"],
                cleaned["state"],
                customer_id,
            ),
        )
        cur.execute("SELECT * FROM customers WHERE customer_id = %s", (customer_id,))
        return cur.fetchone()


def delete_customer(customer_id: int) -> str:
    """Safely delete a customer (archives if linked to invoices)."""
    with db_transaction() as (_conn, cur):
        cur.execute(
            "SELECT customer_name FROM customers WHERE customer_id = %s AND is_active = 1",
            (customer_id,),
        )
        cust = cur.fetchone()
        if cust is None:
            raise ValidationError("Customer not found.")

        cur.execute("SELECT COUNT(*) AS cnt FROM invoices WHERE customer_id = %s", (customer_id,))
        ref_count = cur.fetchone()["cnt"]
        if ref_count > 0:
            cur.execute("UPDATE customers SET is_active = 0 WHERE customer_id = %s", (customer_id,))
            return (
                f"'{cust['customer_name']}' was archived "
                f"(linked to {ref_count} invoice(s); historical invoices remain intact)."
            )

        cur.execute("DELETE FROM customers WHERE customer_id = %s", (customer_id,))
        return f"'{cust['customer_name']}' was permanently deleted."


def get_customer_by_id(customer_id: int) -> Optional[Dict[str, Any]]:
    """Fetch a single active customer by ID."""
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            "SELECT * FROM customers WHERE customer_id = %s AND is_active = 1",
            (customer_id,),
        )
        return cur.fetchone()


def list_customers(search: str = "") -> List[Dict[str, Any]]:
    """List active customers enriched with total billed purchases and invoice count."""
    clauses = ["c.is_active = 1"]
    params: List[Any] = []
    search_clean = (search or "").strip()
    if search_clean:
        like = f"%{search_clean}%"
        clauses.append("(c.customer_code LIKE %s OR c.customer_name LIKE %s OR c.phone LIKE %s OR c.email LIKE %s)")
        params.extend([like, like, like, like])

    where_sql = " AND ".join(clauses)
    query = f"""
        SELECT
            c.*,
            COUNT(CASE WHEN i.status = 'ACTIVE' THEN 1 END) AS invoice_count,
            COALESCE(SUM(CASE WHEN i.status = 'ACTIVE' THEN i.grand_total ELSE 0 END), 0.00) AS total_purchases,
            COALESCE(SUM(CASE WHEN i.status = 'ACTIVE' THEN i.balance_due ELSE 0 END), 0.00) AS total_due
        FROM customers c
        LEFT JOIN invoices i ON i.customer_id = c.customer_id
        WHERE {where_sql}
        GROUP BY c.customer_id
        ORDER BY c.customer_name ASC
    """
    with db_cursor(dictionary=True) as cur:
        cur.execute(query, tuple(params))
        return cur.fetchall()


def get_customer_purchase_history(customer_id: int) -> Dict[str, Any]:
    """Return customer profile, summary metrics, and full invoice history."""
    with db_cursor(dictionary=True) as cur:
        cur.execute("SELECT * FROM customers WHERE customer_id = %s", (customer_id,))
        customer = cur.fetchone()
        if customer is None:
            raise ValidationError("Customer not found.")

        cur.execute(
            """
            SELECT
                invoice_id, invoice_number, invoice_date, grand_total,
                amount_paid, balance_due, payment_method, payment_status, status
            FROM invoices
            WHERE customer_id = %s
            ORDER BY invoice_date DESC, invoice_id DESC
            """,
            (customer_id,),
        )
        invoices = cur.fetchall()

    active_invoices = [inv for inv in invoices if inv["status"] == "ACTIVE"]
    total_billed = sum((Decimal(str(inv["grand_total"])) for inv in active_invoices), Decimal("0.00"))
    total_paid = sum((Decimal(str(inv["amount_paid"])) for inv in active_invoices), Decimal("0.00"))
    total_due = sum((Decimal(str(inv["balance_due"])) for inv in active_invoices), Decimal("0.00"))

    return {
        "customer": customer,
        "invoices": invoices,
        "summary": {
            "invoice_count": len(active_invoices),
            "total_billed": total_billed,
            "total_paid": total_paid,
            "total_due": total_due,
        },
    }


def count_active_customers() -> int:
    """Return the count of active customers."""
    with db_cursor(dictionary=False) as cur:
        cur.execute("SELECT COUNT(*) FROM customers WHERE is_active = 1")
        row = cur.fetchone()
        return int(row[0]) if row else 0
