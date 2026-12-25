"""Business settings service for SmartBill."""

from __future__ import annotations

from typing import Any, Dict

from config import default_business_id
from database.db_connection import db_cursor
from utils.constants import get_state_code
from utils.validators import ValidationError
from utils.validators import (
    parse_positive_int,
    require_non_empty,
    validate_optional_email,
    validate_optional_gstin,
    validate_optional_phone,
    validate_prefix,
)

DEFAULT_SETTINGS: Dict[str, Any] = {
    "id": 1,
    "business_name": "SmartBill Retail Store",
    "address": "",
    "phone": "",
    "email": "",
    "gstin": "",
    "state": "Maharashtra",
    "invoice_prefix": "SB-",
    "receipt_prefix": "RCP-",
    "default_terms": (
        "1. Goods once sold will not be taken back without a valid invoice.\n"
        "2. All disputes are subject to local jurisdiction.\n"
        "3. Thank you for your business!"
    ),
    "default_low_stock_threshold": 10,
    "next_invoice_seq": 1,
    "next_receipt_seq": 1,
    "apply_round_off": 1,
}


def get_business_settings(business_id: int | None = None) -> Dict[str, Any]:
    """Fetch the business_settings row of one business (default: ``DEFAULT_BUSINESS_ID``)."""
    bid = int(business_id) if business_id is not None else default_business_id()
    with db_cursor(dictionary=True) as cur:
        cur.execute("SELECT * FROM business_settings WHERE business_id = %s", (bid,))
        row = cur.fetchone()
    if row is None:
        raise ValidationError(
            f"Business settings for business {bid} were not found. "
            "Run 'python -m database.db_setup' to create the default business."
        )
    return row


def update_business_settings(data: Dict[str, Any], business_id: int | None = None) -> Dict[str, Any]:
    """Validate and persist updated business configuration.

    Identity fields (name, address, phone, email, GSTIN, state) are written to BOTH
    ``business_settings`` (used by the desktop) and ``businesses`` (used by the WhatsApp backend and
    its PDFs) in one transaction, so every invoice shows the same business details.
    """
    bid = int(business_id) if business_id is not None else default_business_id()
    business_name = require_non_empty(data.get("business_name"), "Business name", 150)
    address = (data.get("address") or "").strip()
    phone = validate_optional_phone(data.get("phone"))
    email = validate_optional_email(data.get("email"))
    gstin = validate_optional_gstin(data.get("gstin"))
    state = require_non_empty(data.get("state"), "Business state", 60)
    state_code = get_state_code(state) or "27"
    invoice_prefix = validate_prefix(data.get("invoice_prefix"), "Invoice prefix")
    receipt_prefix = validate_prefix(data.get("receipt_prefix", "RCP-"), "Receipt prefix")
    default_terms = (data.get("default_terms") or "").strip()
    low_stock_threshold = parse_positive_int(
        data.get("default_low_stock_threshold", 10),
        "Default low-stock threshold",
        min_value=0,
        max_value=100000,
    )
    apply_round_off = 1 if data.get("apply_round_off", True) else 0

    with db_cursor(dictionary=True, commit=True) as cur:
        cur.execute(
            """
            UPDATE business_settings
            SET business_name = %s,
                address = %s,
                phone = %s,
                email = %s,
                gstin = %s,
                state = %s,
                state_code = %s,
                invoice_prefix = %s,
                receipt_prefix = %s,
                default_terms = %s,
                default_low_stock_threshold = %s,
                apply_round_off = %s
            WHERE business_id = %s
            """,
            (
                business_name, address, phone, email, gstin, state, state_code,
                invoice_prefix, receipt_prefix, default_terms, low_stock_threshold,
                apply_round_off, bid,
            ),
        )
        cur.execute(
            """
            UPDATE businesses
            SET trade_name = %s, address = %s, phone = %s, email = %s,
                gstin = %s, state = %s, state_code = %s
            WHERE business_id = %s
            """,
            (business_name, address, phone, email, gstin, state, state_code, bid),
        )
        cur.execute("SELECT * FROM business_settings WHERE business_id = %s", (bid,))
        return cur.fetchone()
