"""Two-step WhatsApp invoice workflow reusing SmartBill's central DB & billing engine.

Safety model (the database and the billing engine are the only sources of truth):
  * Gemini only *extracts* intent, names and quantities. It never supplies prices, GST, stock,
    invoice numbers or payment status that the user did not state.
  * A natural-language request creates a PREVIEW only. Nothing is written to invoices or stock.
  * Only an exact CONFIRM from the same authorized sender issues the invoice. The confirmation is
    claimed with a compare-and-set on the session row and committed in the SAME transaction as the
    invoice, stock deduction and audit entry, so a retry or a double CONFIRM cannot create two invoices.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from config import get_config
from database.db_connection import DatabaseError, db_cursor
from documents.pdf_generator import generate_document_pdf
from modules.invoice_service import create_invoice
from services.audit_service import log_audit_event
from services.billing_engine import InvoiceLineInput, calculate_document
from services.business_service import get_business_profile, resolve_business_for_whatsapp_sender
from utils.helpers import INVOICES_DIR, format_currency, sanitize_filename
from utils.security import normalize_phone_e164
from utils.validators import ValidationError
from whatsapp.gemini_service import ParsedWhatsAppIntent, parse_whatsapp_message
from whatsapp.meta_client import MetaWhatsAppClient

logger = logging.getLogger("smartbill.workflow")


class _AlreadyProcessed(ValidationError):
    """The confirmation session was already confirmed, cancelled or expired (e.g. double CONFIRM)."""


def _confirmation_ttl_minutes() -> int:
    return get_config().confirmation_ttl_minutes


def _record_webhook_message(
    meta_message_id: str,
    sender_phone: str,
    business_id: Optional[int],
    summary: str,
) -> bool:
    """Insert ``meta_message_id`` for idempotency. Returns False if Meta re-delivered a known message.

    Relies on the UNIQUE key (uq_wa_meta_msg_id) so two simultaneous deliveries cannot both succeed.
    """
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO whatsapp_messages (meta_message_id, business_id, sender_phone, direction, status, summary_text)
                VALUES (%s, %s, %s, 'INBOUND', 'RECEIVED', %s)
                """,
                (meta_message_id, business_id, sender_phone[:25], summary[:490]),
            )
        return True
    except DatabaseError as exc:
        if "Duplicate record error" in str(exc):
            return False
        raise


def _match_products_for_business(business_id: int, query_text: str) -> List[Dict[str, Any]]:
    q = (query_text or "").strip()
    if not q:
        return []
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT * FROM products
            WHERE business_id = %s AND is_active = 1
              AND (LOCATE(LOWER(%s), LOWER(product_name)) > 0
                   OR LOWER(product_code) = LOWER(%s)
                   OR LOCATE(LOWER(%s), LOWER(COALESCE(description, ''))) > 0)
            ORDER BY CASE WHEN LOWER(product_name) = LOWER(%s) OR LOWER(product_code) = LOWER(%s) THEN 0 ELSE 1 END,
                     product_name ASC
            LIMIT 5
            """,
            (business_id, q, q, q, q, q),
        )
        return cur.fetchall()


def _resolve_customer(
    business_id: int, customer_name: Optional[str], customer_phone: Optional[str]
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Find the customer of THIS business. Returns ``(customer, ambiguous_candidates, match_note)``.

    Never silently picks one of several similar customers.
    """
    name = (customer_name or "").strip()
    phone_digits = normalize_phone_e164(customer_phone or "")[-10:] if customer_phone else ""
    if not name and not phone_digits:
        return None, [], ""
    with db_cursor(dictionary=True) as cur:
        if phone_digits:
            cur.execute(
                "SELECT * FROM customers WHERE business_id = %s AND is_active = 1 AND phone LIKE %s LIMIT 3",
                (business_id, f"%{phone_digits}"),
            )
            rows = cur.fetchall()
            if len(rows) == 1:
                return rows[0], [], "matched by phone number"
            if len(rows) > 1:
                return None, rows, ""
        if name:
            cur.execute(
                "SELECT * FROM customers WHERE business_id = %s AND is_active = 1 AND LOWER(customer_name) = LOWER(%s) LIMIT 3",
                (business_id, name),
            )
            rows = cur.fetchall()
            if len(rows) == 1:
                return rows[0], [], ""
            if len(rows) > 1:
                return None, rows, ""
            cur.execute(
                "SELECT * FROM customers WHERE business_id = %s AND is_active = 1 AND LOCATE(LOWER(%s), LOWER(customer_name)) > 0 LIMIT 4",
                (business_id, name),
            )
            rows = cur.fetchall()
            if len(rows) == 1:
                return rows[0], [], f"matched from '{name}'"
            if len(rows) > 1:
                return None, rows, ""
    return None, [], "not in your customer list - will be billed as a walk-in customer"


def _doc_type_for(biz: Dict[str, Any]) -> Tuple[str, str]:
    registration = (biz.get("gst_registration_type") or "REGULAR").upper()
    return registration, ("TAX_INVOICE" if registration == "REGULAR" else "BILL_OF_SUPPLY")


def _build_preview_text(
    customer_name: str,
    calc,
    biz_name: str,
    lines: List[InvoiceLineInput],
    customer_note: str = "",
    payment_method: str = "Cash",
    payment_method_stated: bool = True,
) -> str:
    cust_line = f"Customer: {customer_name}" + (f" ({customer_note})" if customer_note else "")
    rows = [f"*{biz_name} — Invoice Preview*", cust_line, ""]
    for idx, ln in enumerate(calc.items, start=1):
        rows.append(
            f"{idx}. {ln.product_name} x {ln.quantity} {ln.unit} "
            f"@ {format_currency(ln.unit_price)} (GST {ln.gst_rate:.1f}%) = {format_currency(ln.line_total)}"
        )
    rows.append("")
    rows.append(f"Subtotal: {format_currency(calc.subtotal)}")
    if calc.discount_amount > 0:
        rows.append(f"Discount: -{format_currency(calc.discount_amount)}")
    rows.append(f"Taxable Value: {format_currency(calc.taxable_amount)}")
    if calc.tax_type == "INTRA_STATE":
        rows.append(f"CGST: {format_currency(calc.cgst_total)} | SGST: {format_currency(calc.sgst_total)}")
    elif calc.tax_type == "INTER_STATE":
        rows.append(f"IGST: {format_currency(calc.igst_total)}")
    if calc.cess_total > 0:
        rows.append(f"Cess: {format_currency(calc.cess_total)}")
    if calc.round_off != 0:
        rows.append(f"Round Off: {format_currency(calc.round_off)}")
    rows.append(f"*Grand Total: {format_currency(calc.grand_total)}*")
    if calc.payment_status == "Paid":
        method_note = "" if payment_method_stated else " (method not stated, recorded as Cash)"
        rows.append(f"Payment: Paid in full via {payment_method}{method_note}")
    elif calc.payment_status == "Partially Paid":
        rows.append(f"Payment: {format_currency(calc.amount_paid)} received, balance {format_currency(calc.balance_due)}")
    else:
        rows.append(f"Payment: Pending (not stated as paid), balance {format_currency(calc.balance_due)}")
    rows.append("")
    rows.append("Please confirm invoice generation.\nReply *CONFIRM* to issue & send PDF, or *CANCEL* to discard.")
    return "\n".join(rows)


def reject_unidentified_sender(
    *,
    meta_message_id: str,
    sender_user_id: str,
    meta_client: Optional[MetaWhatsAppClient] = None,
) -> Dict[str, Any]:
    """Fail closed for senders whose phone number Meta did not include (WhatsApp usernames / BSUID).

    SmartBill authorizes senders by phone number, so such a sender can never be verified. Nothing is
    created; the user gets an explanation instead of silence.
    """
    client = meta_client or MetaWhatsAppClient()
    if not _record_webhook_message(meta_message_id, "bsuid-only", None, "Message from a sender without a visible phone number"):
        return {"status": "duplicate_ignored", "meta_message_id": meta_message_id}
    reply = (
        "SmartBill could not verify your phone number because your WhatsApp username hides it, "
        "so no action was taken. Ask the SmartBill owner how to proceed."
    )
    client.send_text_message("", reply, recipient_bsuid=sender_user_id)
    return {"status": "unidentified_sender", "reply": reply}


def process_incoming_message(
    *,
    meta_message_id: str,
    verified_sender_phone: str,
    message_text: str,
    meta_client: Optional[MetaWhatsAppClient] = None,
    parser_fn: Callable[[str], ParsedWhatsAppIntent] = parse_whatsapp_message,
) -> Dict[str, Any]:
    """Process a verified Meta WhatsApp message strictly scoped to its authorized business."""
    sender_e164 = normalize_phone_e164(verified_sender_phone)
    client = meta_client or MetaWhatsAppClient()

    # 1. Verify sender authorization -> map to business_id (the number comes from Meta's signed payload)
    auth = resolve_business_for_whatsapp_sender(sender_e164)
    business_id = int(auth["business_id"]) if auth else None

    # 2. Idempotency check (duplicate webhook protection)
    if not _record_webhook_message(meta_message_id, sender_e164, business_id, message_text):
        return {"status": "duplicate_ignored", "meta_message_id": meta_message_id}

    if auth is None:
        msg = "Unauthorized sender. Ask the SmartBill business owner to authorize this WhatsApp number in SmartBill -> WhatsApp AI settings."
        client.send_text_message(sender_e164, msg)
        return {"status": "unauthorized", "reply": msg}

    # 3. Parse intent (exact CONFIRM/CANCEL never reach Gemini; AI never supplies prices/GST/stock)
    parsed = parser_fn(message_text)
    biz = get_business_profile(business_id)
    biz_name = biz.get("trade_name") or biz.get("legal_name") or "SmartBill"

    # ---------------- CONFIRM STEP (STEP 2 OF 2) ----------------
    if parsed.intent == "confirm":
        return _handle_confirmation(business_id, sender_e164, biz, client)

    if parsed.intent == "cancel":
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE whatsapp_sessions
                SET status = 'CANCELLED'
                WHERE business_id = %s AND sender_phone = %s AND status IN ('AWAITING_INFO', 'AWAITING_CONFIRMATION')
                """,
                (business_id, sender_e164),
            )
            cancelled = cur.rowcount
        reply = (
            "Draft invoice cancelled. No invoice was created and no stock was changed."
            if cancelled else "There was no pending invoice preview to cancel."
        )
        client.send_text_message(sender_e164, reply)
        return {"status": "cancelled", "reply": reply}

    # ---------------- QUICK QUERIES ----------------
    if parsed.intent == "sales_today":
        with db_cursor(dictionary=True) as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS cnt, COALESCE(SUM(grand_total), 0) AS total, COALESCE(SUM(balance_due), 0) AS due
                FROM invoices WHERE business_id = %s AND status = 'ACTIVE' AND DATE(invoice_date) = %s
                """,
                (business_id, date.today()),
            )
            r = cur.fetchone() or {}
        reply = (
            f"*{biz_name} — Today's Sales*\n"
            f"Invoices: {r.get('cnt', 0)}\n"
            f"Billed Revenue: {format_currency(r.get('total', 0))}\n"
            f"Outstanding: {format_currency(r.get('due', 0))}"
        )
        client.send_text_message(sender_e164, reply)
        return {"status": "replied", "reply": reply}

    if parsed.intent == "sales_month":
        month_start = date.today().replace(day=1)
        with db_cursor(dictionary=True) as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS cnt, COALESCE(SUM(grand_total), 0) AS total, COALESCE(SUM(balance_due), 0) AS due
                FROM invoices WHERE business_id = %s AND status = 'ACTIVE' AND DATE(invoice_date) >= %s
                """,
                (business_id, month_start),
            )
            r = cur.fetchone() or {}
        reply = (
            f"*{biz_name} — This Month's Sales*\n"
            f"Invoices: {r.get('cnt', 0)}\n"
            f"Billed Revenue: {format_currency(r.get('total', 0))}\n"
            f"Outstanding: {format_currency(r.get('due', 0))}"
        )
        client.send_text_message(sender_e164, reply)
        return {"status": "replied", "reply": reply}

    if parsed.intent == "low_stock":
        with db_cursor(dictionary=True) as cur:
            cur.execute(
                """
                SELECT product_name, quantity, min_stock_threshold
                FROM products
                WHERE business_id = %s AND is_active = 1 AND quantity <= min_stock_threshold
                ORDER BY quantity ASC LIMIT 10
                """,
                (business_id,),
            )
            items = cur.fetchall()
        if not items:
            reply = f"All products in {biz_name} are above their minimum stock threshold."
        else:
            lines = [f"*{biz_name} — Low-Stock Alerts*"]
            for it in items:
                lines.append(f"• {it['product_name']}: {it['quantity']} left (min {it['min_stock_threshold']})")
            reply = "\n".join(lines)
        client.send_text_message(sender_e164, reply)
        return {"status": "replied", "reply": reply}

    if parsed.intent == "outstanding":
        with db_cursor(dictionary=True) as cur:
            cur.execute(
                """
                SELECT invoice_number, customer_name, balance_due
                FROM invoices
                WHERE business_id = %s AND status = 'ACTIVE' AND balance_due > 0
                ORDER BY invoice_date DESC LIMIT 10
                """,
                (business_id,),
            )
            rows = cur.fetchall()
        if not rows:
            reply = f"No outstanding customer balances for {biz_name}."
        else:
            total_due = sum(Decimal(str(r["balance_due"])) for r in rows)
            lines = [f"*{biz_name} — Outstanding Payments* (Total shown: {format_currency(total_due)})"]
            for r in rows:
                lines.append(f"• {r['invoice_number']} ({r['customer_name']}): {format_currency(r['balance_due'])}")
            reply = "\n".join(lines)
        client.send_text_message(sender_e164, reply)
        return {"status": "replied", "reply": reply}

    if parsed.intent == "find_invoice" and parsed.invoice_number:
        with db_cursor(dictionary=True) as cur:
            cur.execute(
                """
                SELECT invoice_number, customer_name, grand_total, balance_due, payment_status, status
                FROM invoices WHERE business_id = %s AND LOCATE(%s, invoice_number) > 0 LIMIT 3
                """,
                (business_id, parsed.invoice_number.strip()),
            )
            rows = cur.fetchall()
        if not rows:
            reply = f"No invoice matching '{parsed.invoice_number}' found for {biz_name}."
        else:
            reply = "\n".join(
                f"• {r['invoice_number']} | {r['customer_name']} | {format_currency(r['grand_total'])} | Due {format_currency(r['balance_due'])} | {r['status'] if r['status']=='VOIDED' else r['payment_status']}"
                for r in rows
            )
        client.send_text_message(sender_e164, reply)
        return {"status": "replied", "reply": reply}

    # ---------------- CREATE INVOICE (STEP 1: PREVIEW ONLY!) ----------------
    if parsed.intent == "create_invoice":
        if parsed.clarification_needed or not parsed.items:
            reply = parsed.clarification_needed or "Please specify the product names and quantities to create an invoice."
            client.send_text_message(sender_e164, reply)
            return {"status": "needs_clarification", "reply": reply}

        if parsed.payment_status == "Partially Paid" and parsed.amount_paid is None:
            reply = "You said the payment is partial. How much has the customer paid? (e.g. 'paid 500 by UPI')"
            client.send_text_message(sender_e164, reply)
            return {"status": "needs_clarification", "reply": reply}

        matched_lines: List[InvoiceLineInput] = []
        draft_items: List[Dict[str, Any]] = []
        requested_by_pid: Dict[int, int] = {}
        stock_by_pid: Dict[int, Tuple[str, int]] = {}
        for item in parsed.items:
            matches = _match_products_for_business(business_id, item.product_query)
            if len(matches) == 0:
                reply = f"Product '{item.product_query}' was not found in {biz_name} inventory. Please check the name or SKU."
                client.send_text_message(sender_e164, reply)
                return {"status": "product_not_found", "reply": reply}
            exact = matches[0]["product_name"].lower() == item.product_query.strip().lower() or \
                matches[0]["product_code"].lower() == item.product_query.strip().lower()
            if len(matches) > 1 and not exact:
                options = "\n".join(f"• {m['product_code']} — {m['product_name']} ({format_currency(m['selling_price'])}, Stock: {m['quantity']})" for m in matches)
                reply = f"Multiple products matched '{item.product_query}'. Please reply more specifically:\n{options}"
                client.send_text_message(sender_e164, reply)
                return {"status": "ambiguous_product", "reply": reply}

            prod = matches[0]
            pid = int(prod["product_id"])
            requested_by_pid[pid] = requested_by_pid.get(pid, 0) + int(item.quantity)
            stock_by_pid[pid] = (prod["product_name"], int(prod["quantity"]))
            if requested_by_pid[pid] > stock_by_pid[pid][1]:
                reply = (
                    f"Insufficient stock for '{prod['product_name']}'. "
                    f"Available: {prod['quantity']}, Requested: {requested_by_pid[pid]}."
                )
                client.send_text_message(sender_e164, reply)
                return {"status": "insufficient_stock", "reply": reply}

            matched_lines.append(
                InvoiceLineInput(
                    product_id=pid,
                    product_code=prod["product_code"],
                    product_name=prod["product_name"],
                    category=prod["category"],
                    description=prod.get("description") or "",
                    quantity=int(item.quantity),
                    unit_price=Decimal(str(prod["selling_price"])),
                    gst_rate=Decimal(str(prod["gst_rate"])),
                    hsn_sac=prod.get("hsn_sac") or "",
                    unit=prod.get("unit") or "PCS",
                    cess_rate=Decimal(str(prod.get("cess_rate") or "0.00")),
                    is_exempt=bool(prod.get("is_exempt")),
                )
            )
            draft_items.append({"product_id": pid, "quantity": int(item.quantity)})

        cust, ambiguous, cust_note = _resolve_customer(business_id, parsed.customer_name, parsed.customer_phone)
        if ambiguous:
            options = "\n".join(f"• {c['customer_name']} ({c.get('phone') or 'no phone'})" for c in ambiguous)
            reply = f"Several customers match. Please repeat the request with the full name or phone number:\n{options}"
            client.send_text_message(sender_e164, reply)
            return {"status": "ambiguous_customer", "reply": reply}

        cust_id = int(cust["customer_id"]) if cust else None
        cust_name = cust["customer_name"] if cust else (parsed.customer_name or "Walk-in Customer")
        cust_state = (cust.get("state") if cust else None) or biz.get("state") or "Maharashtra"
        registration, doc_type = _doc_type_for(biz)

        # Payment is only what the sender stated; nothing is assumed to be paid.
        if parsed.amount_paid is not None:
            amount_paid_arg: Optional[Decimal] = Decimal(str(parsed.amount_paid))
            status_override: Optional[str] = None
        elif parsed.payment_status == "Paid":
            amount_paid_arg, status_override = None, "Paid"
        else:
            amount_paid_arg, status_override = None, "Pending"
        payment_method = parsed.payment_method or "Cash"

        try:
            calc = calculate_document(
                lines=matched_lines,
                business_state=biz.get("state") or "Maharashtra",
                customer_state=cust_state,
                discount_amount=Decimal(str(parsed.discount_amount or 0)),
                discount_percent=Decimal(str(parsed.discount_percent or 0)),
                apply_round_off=bool(biz.get("apply_round_off", 1)),
                amount_paid=amount_paid_arg,
                payment_status_override=status_override,
                business_registration_type=registration,
                document_type=doc_type,
            )
        except ValidationError as exc:
            reply = f"I could not prepare that invoice: {exc}"
            client.send_text_message(sender_e164, reply)
            return {"status": "needs_clarification", "reply": reply}

        preview_text = _build_preview_text(
            cust_name, calc, biz_name, matched_lines,
            customer_note=cust_note,
            payment_method=payment_method,
            payment_method_stated=bool(parsed.payment_method) or calc.payment_status != "Paid",
        )
        draft_payload = {
            "customer_id": cust_id,
            "walk_in_customer": None if cust_id else {"customer_name": cust_name, "phone": parsed.customer_phone or "", "state": cust_state},
            "items": draft_items,
            "discount_amount": str(parsed.discount_amount or 0),
            "discount_percent": str(parsed.discount_percent or 0),
            "payment_method": payment_method,
            "payment_status_override": status_override,
            "amount_paid": str(amount_paid_arg) if amount_paid_arg is not None else None,
            "expected_grand_total": str(calc.grand_total),
        }

        expires_at = datetime.now() + timedelta(minutes=_confirmation_ttl_minutes())
        with db_cursor(commit=True) as cur:
            # Expire older pending drafts for this sender+business
            cur.execute(
                """
                UPDATE whatsapp_sessions
                SET status = 'EXPIRED'
                WHERE business_id = %s AND sender_phone = %s AND status = 'AWAITING_CONFIRMATION'
                """,
                (business_id, sender_e164),
            )
            cur.execute(
                """
                INSERT INTO whatsapp_sessions (business_id, sender_phone, status, draft_json, preview_text, expires_at)
                VALUES (%s, %s, 'AWAITING_CONFIRMATION', %s, %s, %s)
                """,
                (business_id, sender_e164, json.dumps(draft_payload), preview_text, expires_at),
            )

        client.send_text_message(sender_e164, preview_text)
        return {"status": "awaiting_confirmation", "reply": preview_text, "expected_total": str(calc.grand_total)}

    # Help / fallback
    reply = (
        f"*{biz_name} — SmartBill AI Assistant*\n"
        "Try:\n"
        "• \"Create invoice for Rahul Sharma: 2 Gold-Plated Bangles\"\n"
        "• \"Show today's sales\" / \"Monthly sales\"\n"
        "• \"Show low stock products\"\n"
        "• \"Show outstanding payments\"\n"
        "• \"Find invoice SB-2026-0001\""
    )
    client.send_text_message(sender_e164, reply)
    return {"status": "help", "reply": reply}


def _handle_confirmation(
    business_id: int,
    sender_e164: str,
    biz: Dict[str, Any],
    client: MetaWhatsAppClient,
) -> Dict[str, Any]:
    """Revalidate the draft, create the invoice atomically, generate the PDF and deliver it."""
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT * FROM whatsapp_sessions
            WHERE business_id = %s AND sender_phone = %s AND status = 'AWAITING_CONFIRMATION'
            ORDER BY session_id DESC LIMIT 1
            """,
            (business_id, sender_e164),
        )
        sess = cur.fetchone()

    if sess is None:
        reply = "No active invoice preview found to confirm. Please send your billing request first."
        client.send_text_message(sender_e164, reply)
        return {"status": "no_draft", "reply": reply}

    session_id = int(sess["session_id"])
    if sess["expires_at"] < datetime.now():
        with db_cursor(commit=True) as cur:
            cur.execute(
                "UPDATE whatsapp_sessions SET status = 'EXPIRED' WHERE session_id = %s AND status = 'AWAITING_CONFIRMATION'",
                (session_id,),
            )
        reply = "That invoice preview expired. Please create a fresh preview so stock and prices are rechecked."
        client.send_text_message(sender_e164, reply)
        return {"status": "expired", "reply": reply}

    draft = json.loads(sess["draft_json"])
    actor = f"whatsapp:+{sender_e164}"

    def claim_session(cur) -> None:
        # Compare-and-set inside the invoice transaction: only ONE confirmation can ever win.
        cur.execute(
            """
            UPDATE whatsapp_sessions
            SET status = 'CONFIRMED', idempotency_key = %s
            WHERE session_id = %s AND status = 'AWAITING_CONFIRMATION' AND expires_at > %s
            """,
            (f"confirm_{session_id}", session_id, datetime.now()),
        )
        if cur.rowcount != 1:
            raise _AlreadyProcessed("This preview was already confirmed, cancelled or has expired.")

    def finalize(cur, invoice_id: int, invoice_number: str) -> None:
        cur.execute("UPDATE whatsapp_sessions SET created_invoice_id = %s WHERE session_id = %s", (invoice_id, session_id))
        log_audit_event(
            business_id, "WHATSAPP_INVOICE_CREATED", "invoice", invoice_id,
            f"{invoice_number} created by +{sender_e164}", actor=actor, cursor=cur,
        )

    paid_raw = draft.get("amount_paid")
    try:
        saved = create_invoice(
            items=draft["items"],
            customer_id=draft.get("customer_id"),
            walk_in_customer=draft.get("walk_in_customer"),
            discount_amount=Decimal(draft.get("discount_amount", "0")),
            discount_percent=Decimal(draft.get("discount_percent", "0")),
            payment_method=draft.get("payment_method", "Cash"),
            amount_paid=Decimal(paid_raw) if paid_raw not in (None, "") else None,
            payment_status_override=draft.get("payment_status_override") or draft.get("payment_status"),
            business_id=business_id,
            source="WHATSAPP_AI",
            created_by=actor,
            expected_grand_total=Decimal(draft["expected_grand_total"]) if draft.get("expected_grand_total") else None,
            before_write=claim_session,
            after_write=finalize,
        )
    except _AlreadyProcessed as exc:
        reply = f"{exc} No second invoice was created."
        client.send_text_message(sender_e164, reply)
        return {"status": "already_processed", "reply": reply}
    except Exception as exc:
        # The transaction rolled back (no invoice, no stock change); close the preview so it cannot be reused.
        with db_cursor(commit=True) as cur:
            cur.execute(
                "UPDATE whatsapp_sessions SET status = 'CANCELLED' WHERE session_id = %s AND status = 'AWAITING_CONFIRMATION'",
                (session_id,),
            )
        reply = (
            f"Invoice was NOT created and stock was not changed: {exc}\n"
            "Please send your request again to get a fresh preview."
        )
        client.send_text_message(sender_e164, reply)
        return {"status": "failed_revalidation", "reply": reply}

    # Invoice is committed. PDF/delivery problems must never undo or duplicate it.
    pdf_path: Optional[Path] = None
    sent_ok, send_info = False, ""
    try:
        INVOICES_DIR.mkdir(parents=True, exist_ok=True)
        pdf_path = generate_document_pdf(
            saved, biz,
            output_path=INVOICES_DIR / f"Invoice_{sanitize_filename(saved['invoice_number'])}.pdf",
        )
        with db_cursor(commit=True) as cur:
            cur.execute(
                "UPDATE invoices SET pdf_path = %s WHERE invoice_id = %s AND business_id = %s",
                (str(pdf_path)[:255], saved["invoice_id"], business_id),
            )
        caption = (
            f"Invoice {saved['invoice_number']} issued for {saved['customer_name']}.\n"
            f"Total: {format_currency(saved['grand_total'])} | Status: {saved['payment_status']}"
        )
        sent_ok, send_info = client.send_pdf_document(sender_e164, pdf_path, caption=caption)
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("PDF generation/delivery failed for %s", saved["invoice_number"])
        send_info = f"PDF generation failed: {exc}"

    if not sent_ok:
        client.send_text_message(
            sender_e164,
            f"Invoice {saved['invoice_number']} was saved in SmartBill, but the PDF could not be sent: {send_info}",
        )
    return {
        "status": "invoice_created",
        "invoice_number": saved["invoice_number"],
        "pdf_path": str(pdf_path) if pdf_path else None,
        "pdf_delivered": sent_ok,
    }
