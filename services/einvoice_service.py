"""Optional E-Invoicing / Authorized IRP integration interface (CGST Rule 48(4)).

CRITICAL: SmartBill AI NEVER fabricates IRNs, acknowledgement numbers, signed
QR codes, or government registration responses. Until genuine authorized IRP
credentials are configured in environment variables, submission is blocked with
an honest warning.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

import httpx

from database.db_connection import db_cursor, load_env
from services.audit_service import log_audit_event


class EInvoiceNotConfiguredError(RuntimeError):
    """Raised when e-invoicing is requested without authorized IRP credentials."""


def get_irp_config() -> Dict[str, str]:
    """Read authorized IRP / GSP API settings from environment variables."""
    load_env()
    return {
        "base_url": os.getenv("IRP_API_BASE_URL", "").strip(),
        "api_key": os.getenv("IRP_API_KEY", "").strip(),
        "client_id": os.getenv("IRP_CLIENT_ID", "").strip(),
        "client_secret": os.getenv("IRP_CLIENT_SECRET", "").strip(),
    }


def is_irp_configured() -> bool:
    """Return True only when genuine IRP API credentials are configured."""
    cfg = get_irp_config()
    return bool(cfg["base_url"] and cfg["api_key"])


def build_irp_payload(invoice: Dict[str, Any], business: Dict[str, Any]) -> Dict[str, Any]:
    """Prepare a structured payload aligned with standard NIC e-Invoice schema v1.1."""
    items_payload = []
    for idx, it in enumerate(invoice.get("items", []), start=1):
        items_payload.append({
            "SlNo": str(idx),
            "PrdDesc": it.get("product_name_snapshot", ""),
            "IsServc": "Y" if (it.get("unit_snapshot") or "").upper() == "SRV" else "N",
            "HsnCd": it.get("hsn_sac_snapshot") or "",
            "Qty": float(it.get("quantity", 0)),
            "Unit": it.get("unit_snapshot") or "PCS",
            "UnitPrice": float(it.get("unit_price", 0)),
            "TotAmt": float(it.get("line_subtotal", 0)),
            "Discount": float(it.get("discount_amount", 0)),
            "AssAmt": float(it.get("taxable_value", 0)),
            "GstRt": float(it.get("gst_rate", 0)),
            "CgstAmt": float(it.get("cgst_amount", 0)),
            "SgstAmt": float(it.get("sgst_amount", 0)),
            "IgstAmt": float(it.get("igst_amount", 0)),
            "CesAmt": float(it.get("cess_amount", 0)),
            "TotItemVal": float(it.get("line_total", 0)),
        })

    return {
        "Version": "1.1",
        "TranDtls": {
            "TaxSch": "GST",
            "SupTyp": "B2B" if invoice.get("customer_gstin") else "B2C",
            "RegRev": "Y" if invoice.get("reverse_charge") else "N",
        },
        "DocDtls": {
            "Typ": "INV" if invoice.get("document_type") == "TAX_INVOICE" else invoice.get("document_type"),
            "No": invoice.get("invoice_number"),
            "Dt": str(invoice.get("invoice_date"))[:10],
        },
        "SellerDtls": {
            "Gstin": business.get("gstin") or "",
            "LglNm": business.get("legal_name") or business.get("business_name") or "",
            "Addr1": business.get("address") or "",
            "Stcd": business.get("state_code") or "",
        },
        "BuyerDtls": {
            "Gstin": invoice.get("customer_gstin") or "URP",
            "LglNm": invoice.get("customer_name") or "",
            "Pos": invoice.get("place_of_supply_code") or invoice.get("customer_state_code") or "",
            "Addr1": invoice.get("customer_address") or "",
            "Stcd": invoice.get("customer_state_code") or "",
        },
        "ItemList": items_payload,
        "ValDtls": {
            "AssVal": float(invoice.get("taxable_amount", 0)),
            "CgstVal": float(invoice.get("cgst_total", 0)),
            "SgstVal": float(invoice.get("sgst_total", 0)),
            "IgstVal": float(invoice.get("igst_total", 0)),
            "CesVal": float(invoice.get("cess_total", 0)),
            "RndOffAmt": float(invoice.get("round_off", 0)),
            "TotInvVal": float(invoice.get("grand_total", 0)),
        },
    }


def submit_to_irp(invoice: Dict[str, Any], business: Dict[str, Any], actor: str = "desktop") -> Dict[str, Any]:
    """Submit an invoice to a configured authorized IRP API provider.

    Raises ``EInvoiceNotConfiguredError`` honestly if IRP credentials are not set.
    """
    if not is_irp_configured():
        raise EInvoiceNotConfiguredError(
            "E-invoicing IRP integration is NOT configured (IRP_API_BASE_URL / IRP_API_KEY missing in .env). "
            "SmartBill AI will NEVER fabricate an IRN or QR code. "
            "This document remains a regular generated PDF, not a registered e-invoice."
        )

    cfg = get_irp_config()
    payload = build_irp_payload(invoice, business)
    headers = {
        "Content-Type": "application/json",
        "X-API-Key": cfg["api_key"],
    }
    if cfg["client_id"]:
        headers["X-Client-Id"] = cfg["client_id"]
    if cfg["client_secret"]:
        headers["X-Client-Secret"] = cfg["client_secret"]

    response = httpx.post(f"{cfg['base_url'].rstrip('/')}/einvoice/generate", json=payload, headers=headers, timeout=20.0)
    data = response.json() if response.content else {}

    business_id = int(invoice.get("business_id", 1))
    invoice_id = int(invoice["invoice_id"])

    if response.status_code >= 200 and response.status_code < 300 and data.get("Irn"):
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO einvoice_records (
                    business_id, invoice_id, irp_provider, irn, ack_no,
                    signed_qr_code, status, irp_response_json
                )
                VALUES (%s, %s, %s, %s, %s, %s, 'REGISTERED', %s)
                ON DUPLICATE KEY UPDATE
                    irn = VALUES(irn), ack_no = VALUES(ack_no),
                    signed_qr_code = VALUES(signed_qr_code), status = 'REGISTERED',
                    irp_response_json = VALUES(irp_response_json), error_message = NULL
                """,
                (
                    business_id, invoice_id, cfg["base_url"],
                    data["Irn"], str(data.get("AckNo", "")),
                    data.get("SignedQRCode", ""), json.dumps(data),
                ),
            )
            log_audit_event(business_id, "EINVOICE_REGISTERED", "invoice", invoice_id, f"IRN: {data['Irn']}", actor=actor, cursor=cur)
        return data

    err_msg = data.get("message") or f"IRP HTTP {response.status_code}"
    with db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO einvoice_records (business_id, invoice_id, irp_provider, status, error_message, irp_response_json)
            VALUES (%s, %s, %s, 'FAILED', %s, %s)
            ON DUPLICATE KEY UPDATE status = 'FAILED', error_message = VALUES(error_message), irp_response_json = VALUES(irp_response_json)
            """,
            (business_id, invoice_id, cfg["base_url"], err_msg, json.dumps(data)),
        )
    raise RuntimeError(f"IRP submission failed: {err_msg}")


def get_einvoice_record(invoice_id: int) -> Optional[Dict[str, Any]]:
    """Fetch stored real IRP e-invoice record for an invoice, if any."""
    with db_cursor(dictionary=True) as cur:
        cur.execute("SELECT * FROM einvoice_records WHERE invoice_id = %s", (invoice_id,))
        return cur.fetchone()
