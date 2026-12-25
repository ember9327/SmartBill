"""Payment recording and receipt service for SmartBill."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List

from database.db_connection import db_cursor, db_transaction
from utils.calculations import money
from utils.helpers import PAYMENT_METHODS
from utils.validators import ValidationError, parse_decimal


def record_payment(
    invoice_id: int,
    amount_received: object,
    payment_method: str,
    reference_note: str = "",
    payment_date: datetime | None = None,
    created_by: str = "desktop",
) -> Dict[str, Any]:
    """Record a full or partial payment against an ACTIVE invoice atomically."""
    amount = money(parse_decimal(amount_received, "Payment amount", min_value=Decimal("0.01")))
    if payment_method not in PAYMENT_METHODS:
        raise ValidationError(f"Unsupported payment method: {payment_method}")

    pay_dt = payment_date or datetime.now().replace(microsecond=0)

    with db_transaction() as (_conn, cur):
        # Lock the invoice first, then the settings row of the invoice's OWN business (receipt numbering).
        cur.execute("SELECT * FROM invoices WHERE invoice_id = %s FOR UPDATE", (invoice_id,))
        invoice = cur.fetchone()
        if invoice is None:
            raise ValidationError("Invoice not found.")
        if invoice["status"] != "ACTIVE":
            raise ValidationError("Cannot record a payment on a voided invoice.")
        bid = int(invoice.get("business_id") or 1)

        cur.execute("SELECT * FROM business_settings WHERE business_id = %s FOR UPDATE", (bid,))
        settings = cur.fetchone()
        rcp_prefix = settings["receipt_prefix"] if settings else "RCP-"
        next_rcp_seq = int(settings["next_receipt_seq"]) if settings else 1

        current_balance = money(Decimal(str(invoice["balance_due"])))
        if current_balance <= Decimal("0.00"):
            raise ValidationError(f"Invoice {invoice['invoice_number']} is already fully paid.")
        if amount > current_balance:
            raise ValidationError(
                f"Payment amount ({amount:.2f}) exceeds remaining balance ({current_balance:.2f})."
            )

        receipt_number = f"{rcp_prefix}{pay_dt.year}-{next_rcp_seq:04d}"
        cur.execute("SELECT 1 FROM payments WHERE business_id = %s AND receipt_number = %s", (bid, receipt_number))
        while cur.fetchone() is not None:
            next_rcp_seq += 1
            receipt_number = f"{rcp_prefix}{pay_dt.year}-{next_rcp_seq:04d}"
            cur.execute("SELECT 1 FROM payments WHERE business_id = %s AND receipt_number = %s", (bid, receipt_number))

        cur.execute(
            """
            INSERT INTO payments (
                business_id, receipt_number, invoice_id, payment_date,
                amount_received, payment_method, reference_note, created_by
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                bid,
                receipt_number,
                invoice_id,
                pay_dt,
                amount,
                payment_method,
                (reference_note or "").strip(),
                (created_by or "desktop")[:100],
            ),
        )
        payment_id = int(cur.lastrowid)

        new_paid = money(Decimal(str(invoice["amount_paid"])) + amount)
        new_balance = money(Decimal(str(invoice["grand_total"])) - new_paid)
        new_status = "Paid" if new_balance == Decimal("0.00") else "Partially Paid"

        cur.execute(
            """
            UPDATE invoices
            SET amount_paid = %s,
                balance_due = %s,
                payment_status = %s,
                payment_method = %s
            WHERE invoice_id = %s
            """,
            (new_paid, new_balance, new_status, payment_method, invoice_id),
        )

        cur.execute(
            "UPDATE business_settings SET next_receipt_seq = %s WHERE business_id = %s",
            (next_rcp_seq + 1, bid),
        )

    return {
        "payment_id": payment_id,
        "receipt_number": receipt_number,
        "invoice_id": invoice_id,
        "invoice_number": invoice["invoice_number"],
        "customer_name": invoice["customer_name"],
        "payment_date": pay_dt,
        "amount_received": amount,
        "payment_method": payment_method,
        "remaining_balance": new_balance,
        "reference_note": (reference_note or "").strip(),
    }


def list_payments_for_invoice(invoice_id: int) -> List[Dict[str, Any]]:
    """Fetch all payments recorded for a given invoice."""
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT * FROM payments
            WHERE invoice_id = %s
            ORDER BY payment_date DESC, payment_id DESC
            """,
            (invoice_id,),
        )
        return cur.fetchall()
