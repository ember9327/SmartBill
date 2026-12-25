"""Tests for Indian GST compliance engine, multi-template PDFs, thermal receipts & IRP safety."""

from datetime import datetime
from decimal import Decimal
from pathlib import Path
import pytest

from documents.pdf_generator import generate_document_pdf, generate_thermal_receipt_pdf
from services.billing_engine import InvoiceLineInput, calculate_document
from services.einvoice_service import EInvoiceNotConfiguredError, submit_to_irp
from services.gst_engine import determine_tax_regime, validate_document_for_gst
from utils.money import amount_in_words_inr


def test_amount_in_words_inr():
    assert amount_in_words_inr(Decimal("1250.00")) == "Rupees One Thousand Two Hundred Fifty Only"
    assert "Paise" in amount_in_words_inr(Decimal("99.50"))
    assert amount_in_words_inr(Decimal("100000.00")) == "Rupees One Lakh Only"


def test_tax_regime_for_registration_types():
    assert determine_tax_regime("REGULAR", "TAX_INVOICE", "Maharashtra", "Maharashtra") == "INTRA_STATE"
    assert determine_tax_regime("REGULAR", "TAX_INVOICE", "Maharashtra", "Gujarat") == "INTER_STATE"
    assert determine_tax_regime("COMPOSITION", "BILL_OF_SUPPLY", "Maharashtra", "Gujarat") == "EXEMPT_NO_TAX"
    assert determine_tax_regime("UNREGISTERED", "BILL_OF_SUPPLY", "Maharashtra", "Maharashtra") == "EXEMPT_NO_TAX"


def test_conditional_gst_validation():
    # B2C does NOT require customer GSTIN
    rep_b2c = validate_document_for_gst(
        document_type="TAX_INVOICE",
        business={"legal_name": "Shop", "state": "Maharashtra", "gst_registration_type": "REGULAR", "gstin": "27ABCDE1234F1Z5"},
        customer_name="Walk-in",
        customer_type="B2C",
        customer_gstin="",
    )
    assert rep_b2c.is_valid is True

    # Composition dealer cannot issue TAX_INVOICE
    rep_comp = validate_document_for_gst(
        document_type="TAX_INVOICE",
        business={"legal_name": "Shop", "state": "Maharashtra", "gst_registration_type": "COMPOSITION"},
        customer_name="Customer",
    )
    assert rep_comp.is_valid is False
    assert any("Bill of Supply" in e for e in rep_comp.errors)


def test_cess_and_exempt_line_calculation():
    calc = calculate_document(
        lines=[
            InvoiceLineInput(1, "P1", "Exempt Milk", "Grocery", "", 2, Decimal("60.00"), Decimal("0.00"), is_exempt=True),
            InvoiceLineInput(2, "P2", "Luxury Drink", "Grocery", "", 1, Decimal("100.00"), Decimal("28.00"), cess_rate=Decimal("12.00")),
        ],
        business_state="Maharashtra",
        customer_state="Maharashtra",
        apply_round_off=False,
    )
    assert calc.items[0].line_tax_total == Decimal("0.00")
    assert calc.items[1].cgst_amount == Decimal("14.00")
    assert calc.items[1].sgst_amount == Decimal("14.00")
    assert calc.items[1].cess_amount == Decimal("12.00")
    assert calc.cess_total == Decimal("12.00")
    assert calc.grand_total == Decimal("260.00")


def test_all_document_pdf_templates_and_thermal(tmp_path: Path):
    biz = {"legal_name": "SmartBill Traders", "address": "Pune", "state": "Maharashtra", "state_code": "27", "gstin": "27ABCDE1234F1Z5"}
    inv_base = {
        "invoice_number": "SB-2026-27/0001",
        "invoice_date": datetime(2026, 12, 20),
        "financial_year": "2026-27",
        "customer_name": "Rahul Sharma",
        "customer_state": "Maharashtra",
        "customer_state_code": "27",
        "tax_type": "INTRA_STATE",
        "subtotal": Decimal("1000.00"),
        "discount_amount": Decimal("0.00"),
        "taxable_amount": Decimal("1000.00"),
        "cgst_total": Decimal("90.00"),
        "sgst_total": Decimal("90.00"),
        "igst_total": Decimal("0.00"),
        "cess_total": Decimal("0.00"),
        "tax_total": Decimal("180.00"),
        "round_off": Decimal("0.00"),
        "grand_total": Decimal("1180.00"),
        "amount_paid": Decimal("1180.00"),
        "balance_due": Decimal("0.00"),
        "payment_method": "UPI",
        "payment_status": "Paid",
        "status": "ACTIVE",
        "items": [
            {
                "product_code_snapshot": "PRD-0001",
                "product_name_snapshot": "Gold-Plated Bangle",
                "hsn_sac_snapshot": "7117",
                "unit_snapshot": "PCS",
                "quantity": 2,
                "unit_price": Decimal("500.00"),
                "discount_amount": Decimal("0.00"),
                "taxable_value": Decimal("1000.00"),
                "gst_rate": Decimal("18.00"),
                "cgst_amount": Decimal("90.00"),
                "sgst_amount": Decimal("90.00"),
                "igst_amount": Decimal("0.00"),
                "line_tax_total": Decimal("180.00"),
                "line_total": Decimal("1180.00"),
            }
        ],
    }

    for dtype in ("TAX_INVOICE", "BILL_OF_SUPPLY", "CREDIT_NOTE", "DEBIT_NOTE", "PROFORMA_INVOICE"):
        inv = dict(inv_base, document_type=dtype)
        pdf = generate_document_pdf(inv, biz, output_path=tmp_path / f"{dtype}.pdf")
        assert pdf.exists() and pdf.read_bytes().startswith(b"%PDF")

    th80 = generate_thermal_receipt_pdf(inv_base, biz, width_mm=80, output_path=tmp_path / "t80.pdf")
    th58 = generate_thermal_receipt_pdf(inv_base, biz, width_mm=58, output_path=tmp_path / "t58.pdf")
    assert th80.exists() and th80.read_bytes().startswith(b"%PDF")
    assert th58.exists() and th58.read_bytes().startswith(b"%PDF")


def test_einvoice_never_fabricates_irn(monkeypatch):
    monkeypatch.delenv("IRP_API_BASE_URL", raising=False)
    monkeypatch.delenv("IRP_API_KEY", raising=False)
    with pytest.raises(EInvoiceNotConfiguredError, match="NEVER fabricate"):
        submit_to_irp({"invoice_id": 1, "invoice_number": "SB-1"}, {"legal_name": "Shop"})
