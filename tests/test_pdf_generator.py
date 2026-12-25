"""Tests for ReportLab PDF invoice and payment receipt generation."""

from datetime import datetime
from decimal import Decimal
from pathlib import Path

from utils.pdf_generator import generate_invoice_pdf, generate_receipt_pdf


def _sample_business():
    return {
        "business_name": "SmartBill Test Store",
        "address": "101 MG Road, Pune",
        "phone": "+91 98765 43210",
        "email": "shop@example.com",
        "gstin": "27ABCDE1234F1Z5",
        "state": "Maharashtra",
        "default_terms": "Goods once sold will not be taken back without invoice.",
    }


def _sample_invoice(tax_type="INTRA_STATE", status="ACTIVE"):
    return {
        "invoice_number": "SB-2026-0001",
        "invoice_date": datetime(2026, 12, 20, 14, 30),
        "customer_name": "Aarav Sharma",
        "customer_phone": "9876543210",
        "customer_email": "aarav@example.com",
        "customer_address": "14 FC Road, Pune",
        "customer_state": "Maharashtra" if tax_type == "INTRA_STATE" else "Gujarat",
        "is_walk_in": 0,
        "tax_type": tax_type,
        "subtotal": Decimal("1000.00"),
        "discount_amount": Decimal("0.00"),
        "taxable_amount": Decimal("1000.00"),
        "cgst_total": Decimal("90.00") if tax_type == "INTRA_STATE" else Decimal("0.00"),
        "sgst_total": Decimal("90.00") if tax_type == "INTRA_STATE" else Decimal("0.00"),
        "igst_total": Decimal("0.00") if tax_type == "INTRA_STATE" else Decimal("180.00"),
        "tax_total": Decimal("180.00"),
        "round_off": Decimal("0.00"),
        "grand_total": Decimal("1180.00"),
        "amount_paid": Decimal("500.00"),
        "balance_due": Decimal("680.00"),
        "payment_method": "UPI",
        "payment_status": "Partially Paid",
        "status": status,
        "void_reason": "Cancelled for test" if status == "VOIDED" else "",
        "items": [
            {
                "product_code_snapshot": "PRD-0001",
                "product_name_snapshot": "Wireless Optical Mouse",
                "quantity": 2,
                "unit_price": Decimal("500.00"),
                "discount_amount": Decimal("0.00"),
                "taxable_value": Decimal("1000.00"),
                "gst_rate": Decimal("18.00"),
                "cgst_amount": Decimal("90.00") if tax_type == "INTRA_STATE" else Decimal("0.00"),
                "sgst_amount": Decimal("90.00") if tax_type == "INTRA_STATE" else Decimal("0.00"),
                "igst_amount": Decimal("0.00") if tax_type == "INTRA_STATE" else Decimal("180.00"),
                "line_tax_total": Decimal("180.00"),
                "line_total": Decimal("1180.00"),
            }
        ],
    }


def test_generate_invoice_pdf_and_no_overwrite(tmp_path: Path):
    target = tmp_path / "Invoice_SB-2026-0001.pdf"
    p1 = generate_invoice_pdf(_sample_invoice("INTRA_STATE"), _sample_business(), output_path=target)
    p2 = generate_invoice_pdf(_sample_invoice("INTER_STATE", status="VOIDED"), _sample_business(), output_path=target)

    assert p1.exists() and p1.read_bytes().startswith(b"%PDF")
    assert p2.exists() and p2.read_bytes().startswith(b"%PDF")
    assert p1 != p2
    assert "_copy_2" in p2.name


def test_generate_receipt_pdf(tmp_path: Path):
    payment = {
        "receipt_number": "RCP-2026-0001",
        "payment_date": datetime(2026, 12, 20, 14, 35),
        "amount_received": Decimal("500.00"),
        "payment_method": "UPI",
        "remaining_balance": Decimal("680.00"),
        "reference_note": "UPI Ref #123456",
    }
    pdf_path = generate_receipt_pdf(payment, _sample_invoice(), _sample_business(), output_path=tmp_path / "rcp.pdf")
    assert pdf_path.exists()
    assert pdf_path.read_bytes().startswith(b"%PDF")
    assert pdf_path.stat().st_size > 1500
