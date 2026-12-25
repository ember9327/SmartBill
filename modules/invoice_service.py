"""Transactional invoice creation, history lookup, and safe voiding service.

Used by BOTH the desktop app and the WhatsApp backend so every invoice goes through the same
GST engine, numbering, stock deduction and snapshot rules.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional, Sequence

from config import default_business_id
from database.db_connection import db_cursor, db_transaction
from utils.calculations import InvoiceCalculation, InvoiceLineInput, calculate_invoice, money
from utils.constants import get_state_code
from utils.helpers import PAYMENT_METHODS
from utils.validators import ValidationError, require_non_empty, validate_optional_email, validate_optional_phone

# (prefix column, next-sequence column, fallback prefix) per document type this service can issue.
# These are fixed internal names (never user input), so interpolating them into SQL is safe.
_NUMBERING = {
    "TAX_INVOICE": ("invoice_prefix", "next_invoice_seq", "SB-"),
    "BILL_OF_SUPPLY": ("bill_of_supply_prefix", "next_bos_seq", "BOS-"),
}


def financial_year_for(when: datetime) -> str:
    """Indian financial year label for a date, e.g. 2026-10-05 -> '2026-27', 2027-02-01 -> '2026-27'."""
    start = when.year if when.month >= 4 else when.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def peek_next_invoice_number(business_id: Optional[int] = None) -> str:
    """Preview the next invoice number without incrementing the counter."""
    bid = int(business_id) if business_id is not None else default_business_id()
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            "SELECT invoice_prefix, next_invoice_seq FROM business_settings WHERE business_id = %s",
            (bid,),
        )
        row = cur.fetchone()
    prefix = (row["invoice_prefix"] if row else "SB-").strip()
    seq = int(row["next_invoice_seq"]) if row else 1
    year = datetime.now().year
    return f"{prefix}{year}-{seq:04d}"


def _format_invoice_number(prefix: str, seq: int, inv_date: datetime) -> str:
    return f"{prefix}{inv_date.year}-{seq:04d}"


def _format_receipt_number(prefix: str, seq: int, pay_date: datetime) -> str:
    return f"{prefix}{pay_date.year}-{seq:04d}"


def create_invoice(
    items: Sequence[Dict[str, Any]],
    customer_id: Optional[int] = None,
    walk_in_customer: Optional[Dict[str, str]] = None,
    discount_amount: Decimal = Decimal("0.00"),
    discount_percent: Decimal = Decimal("0.00"),
    payment_method: str = "Cash",
    amount_paid: Optional[Decimal] = None,
    payment_status_override: Optional[str] = None,
    notes: str = "",
    terms_and_conditions: Optional[str] = None,
    apply_round_off: Optional[bool] = None,
    invoice_date: Optional[datetime] = None,
    *,
    business_id: Optional[int] = None,
    source: str = "DESKTOP",
    created_by: str = "desktop",
    expected_grand_total: Optional[Decimal] = None,
    before_write: Optional[Callable[[Any], None]] = None,
    after_write: Optional[Callable[[Any, int, str], None]] = None,
) -> Dict[str, Any]:
    """Create an invoice, record optional initial payment, and deduct stock atomically.

    If ANY step fails (insufficient stock, invalid input, duplicate number, DB error, a price/tax
    change versus ``expected_grand_total``, or a failing hook) the whole transaction rolls back, so
    inventory, counters and any hook-written rows stay consistent.

    ``before_write(cursor)`` runs inside the transaction after the settings row is locked (used by
    WhatsApp to claim its confirmation session exactly once). ``after_write(cursor, invoice_id,
    invoice_number)`` runs inside the same transaction just before commit (audit log, session link).
    """
    if not items:
        raise ValidationError("Please add at least one product to create an invoice.")
    if payment_method not in PAYMENT_METHODS:
        raise ValidationError(f"Unsupported payment method: {payment_method}")
    if source not in ("DESKTOP", "WHATSAPP_AI"):
        raise ValidationError(f"Unsupported invoice source: {source}")

    bid = int(business_id) if business_id is not None else default_business_id()
    inv_dt = invoice_date or datetime.now().replace(microsecond=0)

    # Combine duplicate product IDs to prevent bypassing stock checks across split lines.
    requested_by_product: Dict[int, int] = {}
    for entry in items:
        pid = int(entry["product_id"])
        qty = int(entry["quantity"])
        if qty <= 0:
            raise ValidationError("Every item quantity must be greater than zero.")
        requested_by_product[pid] = requested_by_product.get(pid, 0) + qty

    with db_transaction() as (_conn, cur):
        # 1. Lock this business's settings row (sequential numbering) and read its GST registration type.
        cur.execute(
            """
            SELECT bs.*, b.gst_registration_type
            FROM business_settings bs
            LEFT JOIN businesses b ON b.business_id = bs.business_id
            WHERE bs.business_id = %s
            FOR UPDATE
            """,
            (bid,),
        )
        settings = cur.fetchone()
        if settings is None:
            raise ValidationError("Business settings are not initialized. Run database setup first.")

        if before_write is not None:
            before_write(cur)

        business_state = settings["state"]
        registration = (settings.get("gst_registration_type") or "REGULAR").upper()
        # Same rule for desktop and WhatsApp: only REGULAR taxpayers issue Tax Invoices.
        doc_type = "TAX_INVOICE" if registration == "REGULAR" else "BILL_OF_SUPPLY"
        prefix_col, seq_col, fallback_prefix = _NUMBERING[doc_type]
        inv_prefix = settings.get(prefix_col) or fallback_prefix
        next_seq_value = settings.get(seq_col)
        next_inv_seq = int(next_seq_value) if next_seq_value is not None else 1
        rcp_prefix = settings["receipt_prefix"]
        next_rcp_seq = int(settings["next_receipt_seq"])
        use_round_off = bool(settings["apply_round_off"]) if apply_round_off is None else bool(apply_round_off)
        terms = terms_and_conditions if terms_and_conditions is not None else (settings.get("default_terms") or "")

        # 2. Resolve customer snapshot (registered customer of THIS business OR walk-in details).
        is_walk_in = 0
        resolved_customer_id: Optional[int] = None
        cust_gstin: Optional[str] = None
        if customer_id is not None:
            cur.execute(
                "SELECT * FROM customers WHERE customer_id = %s AND business_id = %s AND is_active = 1",
                (customer_id, bid),
            )
            cust = cur.fetchone()
            if cust is None:
                raise ValidationError("Selected customer was not found or is inactive.")
            resolved_customer_id = cust["customer_id"]
            cust_name = cust["customer_name"]
            cust_phone = cust.get("phone") or ""
            cust_email = cust.get("email") or ""
            cust_address = cust.get("address") or ""
            cust_state = cust.get("state") or business_state
            cust_state_code = cust.get("state_code") or get_state_code(cust_state)
            cust_gstin = cust.get("gstin") or None
        else:
            is_walk_in = 1
            wc = walk_in_customer or {}
            cust_name = (wc.get("customer_name") or "").strip() or "Walk-in Customer"
            cust_phone = validate_optional_phone(wc.get("phone"))
            cust_email = validate_optional_email(wc.get("email"))
            cust_address = (wc.get("address") or "").strip()
            cust_state = (wc.get("state") or "").strip() or business_state
            cust_state_code = get_state_code(cust_state)

        # 3. Lock all referenced product rows of THIS business & validate available stock.
        product_rows: Dict[int, Dict[str, Any]] = {}
        for pid in sorted(requested_by_product.keys()):
            cur.execute(
                "SELECT * FROM products WHERE product_id = %s AND business_id = %s AND is_active = 1 FOR UPDATE",
                (pid, bid),
            )
            prod = cur.fetchone()
            if prod is None:
                raise ValidationError(f"Product ID {pid} was not found for this business or has been removed.")
            available = int(prod["quantity"])
            needed = requested_by_product[pid]
            if needed > available:
                raise ValidationError(
                    f"Insufficient stock for '{prod['product_name']}'. "
                    f"Available: {available}, Requested: {needed}."
                )
            product_rows[pid] = prod

        # 4. Build calculation inputs using authoritative DB snapshots (incl. HSN, unit, cess, exempt).
        calc_lines: List[InvoiceLineInput] = []
        for entry in items:
            pid = int(entry["product_id"])
            prod = product_rows[pid]
            qty = int(entry["quantity"])
            unit_price = Decimal(str(entry.get("unit_price", prod["selling_price"])))
            gst_rate = Decimal(str(entry.get("gst_rate", prod["gst_rate"])))
            item_disc = Decimal(str(entry.get("item_discount", "0.00")))
            calc_lines.append(
                InvoiceLineInput(
                    product_id=pid,
                    product_code=prod["product_code"],
                    product_name=prod["product_name"],
                    category=prod["category"],
                    description=prod.get("description") or "",
                    quantity=qty,
                    unit_price=unit_price,
                    gst_rate=gst_rate,
                    item_discount=item_disc,
                    hsn_sac=prod.get("hsn_sac") or "",
                    unit=prod.get("unit") or "PCS",
                    cess_rate=Decimal(str(prod.get("cess_rate") or "0.00")),
                    is_exempt=bool(prod.get("is_exempt")),
                )
            )

        calc: InvoiceCalculation = calculate_invoice(
            lines=calc_lines,
            business_state=business_state,
            customer_state=cust_state,
            discount_amount=Decimal(str(discount_amount)),
            discount_percent=Decimal(str(discount_percent)),
            apply_round_off=use_round_off,
            amount_paid=Decimal(str(amount_paid)) if amount_paid is not None else None,
            payment_status_override=payment_status_override,
            business_registration_type=registration,
            document_type=doc_type,
        )

        # Revalidate against what the customer/owner was shown (WhatsApp preview): never issue a
        # different total than the one that was confirmed.
        if expected_grand_total is not None and money(Decimal(str(expected_grand_total))) != calc.grand_total:
            raise ValidationError(
                "Prices, tax or discounts changed since the preview "
                f"(previewed {money(Decimal(str(expected_grand_total))):.2f}, now {calc.grand_total:.2f})."
            )

        # 5. Generate guaranteed unique invoice number (unique per business).
        invoice_number = _format_invoice_number(inv_prefix, next_inv_seq, inv_dt)
        cur.execute(
            "SELECT 1 FROM invoices WHERE business_id = %s AND invoice_number = %s",
            (bid, invoice_number),
        )
        while cur.fetchone() is not None:
            next_inv_seq += 1
            invoice_number = _format_invoice_number(inv_prefix, next_inv_seq, inv_dt)
            cur.execute(
                "SELECT 1 FROM invoices WHERE business_id = %s AND invoice_number = %s",
                (bid, invoice_number),
            )

        # 6. Insert invoice header (full snapshot of business + customer details at issue time).
        header: Dict[str, Any] = {
            "business_id": bid,
            "document_type": doc_type,
            "invoice_number": invoice_number,
            "financial_year": financial_year_for(inv_dt),
            "customer_id": resolved_customer_id,
            "customer_name": cust_name,
            "customer_phone": cust_phone,
            "customer_email": cust_email,
            "customer_address": cust_address,
            "customer_state": cust_state,
            "customer_state_code": cust_state_code or None,
            "customer_gstin": cust_gstin,
            "is_walk_in": is_walk_in,
            "invoice_date": inv_dt,
            "business_state": business_state,
            "business_state_code": settings.get("state_code") or get_state_code(business_state) or "",
            "business_gstin": settings.get("gstin") or None,
            "place_of_supply": cust_state,
            "place_of_supply_code": cust_state_code or None,
            "tax_type": calc.tax_type,
            "subtotal": calc.subtotal,
            "discount_percent": calc.discount_percent,
            "discount_amount": calc.discount_amount,
            "taxable_amount": calc.taxable_amount,
            "cgst_total": calc.cgst_total,
            "sgst_total": calc.sgst_total,
            "igst_total": calc.igst_total,
            "cess_total": calc.cess_total,
            "tax_total": calc.tax_total,
            "round_off": calc.round_off,
            "grand_total": calc.grand_total,
            "amount_paid": calc.amount_paid,
            "balance_due": calc.balance_due,
            "payment_method": payment_method,
            "payment_status": calc.payment_status,
            "status": "ACTIVE",
            "source": source,
            "notes": (notes or "").strip(),
            "terms_and_conditions": terms,
            "created_by": (created_by or "desktop")[:100],
        }
        columns = ", ".join(header.keys())  # fixed literal column names above
        placeholders = ", ".join(["%s"] * len(header))
        cur.execute(f"INSERT INTO invoices ({columns}) VALUES ({placeholders})", tuple(header.values()))
        invoice_id = int(cur.lastrowid)

        # 7. Insert historical line-item snapshots (later product edits never change these rows).
        cur.executemany(
            """
            INSERT INTO invoice_items (
                invoice_id, product_id, product_code_snapshot, product_name_snapshot,
                category_snapshot, hsn_sac_snapshot, unit_snapshot, description_snapshot,
                is_exempt, quantity, unit_price,
                line_subtotal, discount_amount, taxable_value, gst_rate,
                cgst_rate, sgst_rate, igst_rate, cess_rate,
                cgst_amount, sgst_amount, igst_amount, cess_amount,
                line_tax_total, line_total
            )
            VALUES (
                %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s
            )
            """,
            [
                (
                    invoice_id,
                    ln.product_id,
                    ln.product_code,
                    ln.product_name,
                    ln.category,
                    ln.hsn_sac or None,
                    ln.unit or "PCS",
                    ln.description,
                    1 if ln.is_exempt else 0,
                    ln.quantity,
                    ln.unit_price,
                    ln.line_subtotal,
                    ln.discount_amount,
                    ln.taxable_value,
                    ln.gst_rate,
                    ln.cgst_rate,
                    ln.sgst_rate,
                    ln.igst_rate,
                    ln.cess_rate,
                    ln.cgst_amount,
                    ln.sgst_amount,
                    ln.igst_amount,
                    ln.cess_amount,
                    ln.line_tax_total,
                    ln.line_total,
                )
                for ln in calc.items
            ],
        )

        # 8. Deduct sold quantities from inventory (only inside the committed txn).
        for pid, qty in requested_by_product.items():
            cur.execute(
                """
                UPDATE products
                SET quantity = quantity - %s
                WHERE product_id = %s AND quantity >= %s
                """,
                (qty, pid, qty),
            )
            if cur.rowcount != 1:
                raise ValidationError("Stock changed concurrently; invoice was rolled back safely.")

        # 9. Record initial payment receipt if money was actually received.
        initial_payment: Optional[Dict[str, Any]] = None
        if calc.amount_paid > Decimal("0.00"):
            receipt_number = _format_receipt_number(rcp_prefix, next_rcp_seq, inv_dt)
            cur.execute(
                "SELECT 1 FROM payments WHERE business_id = %s AND receipt_number = %s",
                (bid, receipt_number),
            )
            while cur.fetchone() is not None:
                next_rcp_seq += 1
                receipt_number = _format_receipt_number(rcp_prefix, next_rcp_seq, inv_dt)
                cur.execute(
                    "SELECT 1 FROM payments WHERE business_id = %s AND receipt_number = %s",
                    (bid, receipt_number),
                )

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
                    inv_dt,
                    money(calc.amount_paid),
                    payment_method,
                    "Payment recorded during invoice creation",
                    (created_by or "desktop")[:100],
                ),
            )
            payment_id = int(cur.lastrowid)
            next_rcp_seq += 1
            initial_payment = {
                "payment_id": payment_id,
                "receipt_number": receipt_number,
                "invoice_id": invoice_id,
                "invoice_number": invoice_number,
                "customer_name": cust_name,
                "payment_date": inv_dt,
                "amount_received": money(calc.amount_paid),
                "payment_method": payment_method,
                "remaining_balance": money(calc.balance_due),
                "reference_note": "Payment recorded during invoice creation",
            }

        # 10. Advance numbering counters for this business (seq_col is a fixed internal name).
        cur.execute(
            f"""
            UPDATE business_settings
            SET {seq_col} = %s,
                next_receipt_seq = %s
            WHERE business_id = %s
            """,
            (next_inv_seq + 1, next_rcp_seq, bid),
        )

        # 11. Caller-supplied work that must commit atomically with the invoice.
        if after_write is not None:
            after_write(cur, invoice_id, invoice_number)

    full_invoice = get_invoice_details(invoice_id)
    full_invoice["initial_payment"] = initial_payment
    return full_invoice


def list_invoices(
    search: str = "",
    payment_status: str = "All",
    status_filter: str = "All",
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Query invoice headers with flexible search and filtering."""
    clauses = ["1=1"]
    params: List[Any] = []

    search_clean = (search or "").strip()
    if search_clean:
        like = f"%{search_clean}%"
        clauses.append("(invoice_number LIKE %s OR customer_name LIKE %s OR customer_phone LIKE %s)")
        params.extend([like, like, like])

    if payment_status and payment_status != "All":
        clauses.append("payment_status = %s")
        params.append(payment_status)

    if status_filter and status_filter != "All":
        clauses.append("status = %s")
        params.append(status_filter)

    if start_date is not None:
        clauses.append("DATE(invoice_date) >= %s")
        params.append(start_date)

    if end_date is not None:
        clauses.append("DATE(invoice_date) <= %s")
        params.append(end_date)

    where_sql = " AND ".join(clauses)
    limit_sql = f" LIMIT {int(limit)}" if limit is not None and limit > 0 else ""

    query = f"""
        SELECT *
        FROM invoices
        WHERE {where_sql}
        ORDER BY invoice_date DESC, invoice_id DESC
        {limit_sql}
    """
    with db_cursor(dictionary=True) as cur:
        cur.execute(query, tuple(params))
        return cur.fetchall()


def get_invoice_details(invoice_id: int) -> Dict[str, Any]:
    """Retrieve a complete invoice with item snapshots and payment history."""
    with db_cursor(dictionary=True) as cur:
        cur.execute("SELECT * FROM invoices WHERE invoice_id = %s", (invoice_id,))
        invoice = cur.fetchone()
        if invoice is None:
            raise ValidationError("Invoice not found.")

        cur.execute(
            "SELECT * FROM invoice_items WHERE invoice_id = %s ORDER BY item_id ASC",
            (invoice_id,),
        )
        items = cur.fetchall()

        cur.execute(
            """
            SELECT * FROM payments
            WHERE invoice_id = %s
            ORDER BY payment_date DESC, payment_id DESC
            """,
            (invoice_id,),
        )
        payments = cur.fetchall()

    invoice["items"] = items
    invoice["payments"] = payments
    return invoice


def void_invoice(invoice_id: int, reason: str) -> Dict[str, Any]:
    """Safely void an invoice, restore inventory stock, and preserve audit trail."""
    clean_reason = require_non_empty(reason, "Cancellation/void reason", 255)

    with db_transaction() as (_conn, cur):
        cur.execute("SELECT * FROM invoices WHERE invoice_id = %s FOR UPDATE", (invoice_id,))
        invoice = cur.fetchone()
        if invoice is None:
            raise ValidationError("Invoice not found.")
        if invoice["status"] == "VOIDED":
            raise ValidationError(f"Invoice {invoice['invoice_number']} is already voided.")

        cur.execute(
            "SELECT product_id, quantity FROM invoice_items WHERE invoice_id = %s",
            (invoice_id,),
        )
        lines = cur.fetchall()

        for ln in lines:
            pid = ln["product_id"]
            if pid is not None:
                cur.execute(
                    "UPDATE products SET quantity = quantity + %s WHERE product_id = %s",
                    (int(ln["quantity"]), int(pid)),
                )

        cur.execute(
            "UPDATE payments SET is_voided = 1 WHERE invoice_id = %s",
            (invoice_id,),
        )

        cur.execute(
            """
            UPDATE invoices
            SET status = 'VOIDED',
                void_reason = %s,
                voided_at = %s
            WHERE invoice_id = %s
            """,
            (clean_reason, datetime.now().replace(microsecond=0), invoice_id),
        )

    return get_invoice_details(invoice_id)
