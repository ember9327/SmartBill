"""Multi-business account, GST settings, user auth & WhatsApp number authorization service."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from database.db_connection import db_cursor, db_transaction
from services.audit_service import log_audit_event
from utils.constants import GST_REGISTRATION_TYPES, get_state_code
from utils.security import hash_password, normalize_phone_e164, verify_password
from utils.validators import ValidationError, require_non_empty, validate_optional_email, validate_optional_gstin, validate_optional_phone


def list_businesses() -> List[Dict[str, Any]]:
    with db_cursor(dictionary=True) as cur:
        cur.execute("SELECT * FROM businesses WHERE is_active = 1 ORDER BY business_id ASC")
        return cur.fetchall()


def get_business_profile(business_id: int = 1) -> Dict[str, Any]:
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT b.*, bs.financial_year, bs.invoice_prefix, bs.bill_of_supply_prefix,
                   bs.credit_note_prefix, bs.debit_note_prefix, bs.proforma_prefix,
                   bs.receipt_prefix, bs.default_terms, bs.default_low_stock_threshold,
                   bs.apply_round_off, bs.allow_negative_stock,
                   bs.next_invoice_seq, bs.next_bos_seq, bs.next_cn_seq,
                   bs.next_dn_seq, bs.next_pi_seq, bs.next_receipt_seq
            FROM businesses b
            LEFT JOIN business_settings bs ON bs.business_id = b.business_id
            WHERE b.business_id = %s
            """,
            (int(business_id),),
        )
        row = cur.fetchone()
    if row is None:
        raise ValidationError(f"Business ID {business_id} not found.")
    row.setdefault("business_name", row.get("trade_name") or row.get("legal_name") or "SmartBill")
    row["business_name"] = row.get("trade_name") or row.get("legal_name") or "SmartBill"
    return row


def create_business(data: Dict[str, Any], actor: str = "desktop") -> Dict[str, Any]:
    legal_name = require_non_empty(data.get("legal_name"), "Legal business name", 180)
    trade_name = (data.get("trade_name") or legal_name).strip()
    reg_type = (data.get("gst_registration_type") or "REGULAR").upper()
    if reg_type not in GST_REGISTRATION_TYPES:
        raise ValidationError("Invalid GST registration type.")
    state = require_non_empty(data.get("state"), "State", 60)
    state_code = get_state_code(state)
    gstin = validate_optional_gstin(data.get("gstin"))
    phone = validate_optional_phone(data.get("phone"))
    email = validate_optional_email(data.get("email"))
    address = (data.get("address") or "").strip()

    with db_transaction() as (_conn, cur):
        cur.execute(
            """
            INSERT INTO businesses (
                legal_name, trade_name, gst_registration_type, gstin,
                address, state, state_code, phone, email, e_invoicing_applicable
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (legal_name, trade_name, reg_type, gstin, address, state, state_code, phone, email, 1 if data.get("e_invoicing_applicable") else 0),
        )
        bid = int(cur.lastrowid)
        cur.execute(
            """
            INSERT INTO business_settings (business_id, business_name, address, phone, email, gstin, state, state_code)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (bid, trade_name, address, phone, email, gstin, state, state_code),
        )
        log_audit_event(bid, "BUSINESS_CREATED", "business", bid, legal_name, actor=actor, cursor=cur)
    return get_business_profile(bid)


# -------------------- Authorized WhatsApp Numbers --------------------

def list_authorized_whatsapp_numbers(business_id: int = 1) -> List[Dict[str, Any]]:
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT * FROM whatsapp_authorized_numbers
            WHERE business_id = %s
            ORDER BY is_active DESC, auth_id ASC
            """,
            (int(business_id),),
        )
        return cur.fetchall()


def add_authorized_whatsapp_number(
    business_id: int,
    raw_phone: str,
    label: str,
    role: str = "OWNER",
    approved_by: str = "desktop_owner",
) -> Dict[str, Any]:
    e164 = normalize_phone_e164(raw_phone)
    if len(e164) < 10 or len(e164) > 15:
        raise ValidationError("Enter a valid phone number including country code (e.g., +91 9876543210).")
    clean_label = require_non_empty(label, "Owner/Staff Label", 120)
    role_clean = role.upper() if role.upper() in ("OWNER", "MANAGER", "BILLER") else "OWNER"

    with db_transaction() as (_conn, cur):
        cur.execute(
            "SELECT business_id FROM whatsapp_authorized_numbers WHERE phone_e164 = %s",
            (e164,),
        )
        existing = cur.fetchone()
        if existing is not None:
            raise ValidationError(
                f"Phone +{e164} is already registered to business ID {existing['business_id']}. "
                "Each WhatsApp number must map uniquely to one business for security."
            )
        cur.execute(
            """
            INSERT INTO whatsapp_authorized_numbers (business_id, phone_e164, label, role, approved_by)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (int(business_id), e164, clean_label, role_clean, approved_by),
        )
        aid = int(cur.lastrowid)
        log_audit_event(business_id, "WA_NUMBER_AUTHORIZED", "whatsapp_auth", aid, f"+{e164} ({clean_label})", actor=approved_by, cursor=cur)
        cur.execute("SELECT * FROM whatsapp_authorized_numbers WHERE auth_id = %s", (aid,))
        return cur.fetchone()


def remove_authorized_whatsapp_number(auth_id: int, business_id: int = 1, actor: str = "desktop_owner") -> None:
    with db_transaction() as (_conn, cur):
        cur.execute(
            "UPDATE whatsapp_authorized_numbers SET is_active = 0 WHERE auth_id = %s AND business_id = %s",
            (int(auth_id), int(business_id)),
        )
        log_audit_event(business_id, "WA_NUMBER_REVOKED", "whatsapp_auth", auth_id, "Access revoked", actor=actor, cursor=cur)


def resolve_business_for_whatsapp_sender(raw_sender_phone: str) -> Optional[Dict[str, Any]]:
    """Lookup verified Meta sender E.164 number -> authorized business mapping."""
    e164 = normalize_phone_e164(raw_sender_phone)
    if not e164:
        return None
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT w.*, b.legal_name, b.trade_name, b.gst_registration_type, b.state AS business_state,
                   b.state_code AS business_state_code, b.gstin AS business_gstin
            FROM whatsapp_authorized_numbers w
            INNER JOIN businesses b ON b.business_id = w.business_id
            WHERE w.phone_e164 = %s AND w.is_active = 1 AND b.is_active = 1
            """,
            (e164,),
        )
        return cur.fetchone()


# -------------------- User Account Authentication (scrypt) --------------------

def create_user_account(business_id: int, username: str, full_name: str, password: str, role: str = "STAFF") -> Dict[str, Any]:
    uname = require_non_empty(username, "Username", 80).lower()
    fname = require_non_empty(full_name, "Full name", 120)
    if len(password or "") < 8:
        raise ValidationError("Password must be at least 8 characters long.")
    pw_hash = hash_password(password)
    role_clean = role.upper() if role.upper() in ("OWNER", "STAFF", "ACCOUNTANT") else "STAFF"

    with db_transaction() as (_conn, cur):
        cur.execute(
            """
            INSERT INTO users (business_id, username, full_name, password_hash, role)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (int(business_id), uname, fname, pw_hash, role_clean),
        )
        uid = int(cur.lastrowid)
        log_audit_event(business_id, "USER_CREATED", "user", uid, f"{uname} ({role_clean})", cursor=cur)
        return {"user_id": uid, "business_id": business_id, "username": uname, "full_name": fname, "role": role_clean}


def authenticate_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    uname = (username or "").strip().lower()
    if not uname or not password:
        return None
    with db_cursor(dictionary=True, commit=True) as cur:
        cur.execute("SELECT * FROM users WHERE username = %s AND is_active = 1", (uname,))
        user = cur.fetchone()
        if not user or not verify_password(password, user["password_hash"]):
            return None
        cur.execute("UPDATE users SET last_login_at = NOW() WHERE user_id = %s", (user["user_id"],))
        user.pop("password_hash", None)
        return user
