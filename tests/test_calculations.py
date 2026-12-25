"""Unit tests for Decimal-exact invoice and GST calculations."""

from decimal import Decimal
import pytest

from utils.calculations import (
    InvoiceLineInput,
    calculate_invoice,
    determine_tax_type,
)
from utils.validators import ValidationError


def _line(name="Item", qty=1, price="100.00", gst="18.00", pid=1, code="PRD-0001"):
    return InvoiceLineInput(
        product_id=pid,
        product_code=code,
        product_name=name,
        category="General",
        description="",
        quantity=qty,
        unit_price=Decimal(price),
        gst_rate=Decimal(gst),
    )


def test_determine_tax_type():
    assert determine_tax_type("Maharashtra", "Maharashtra") == "INTRA_STATE"
    assert determine_tax_type("maharashtra", "  MAHARASHTRA ") == "INTRA_STATE"
    assert determine_tax_type("Maharashtra", "") == "INTRA_STATE"
    assert determine_tax_type("Maharashtra", "Gujarat") == "INTER_STATE"


def test_intra_state_cgst_sgst_split():
    calc = calculate_invoice(
        lines=[_line(qty=2, price="500.00", gst="18.00")],
        business_state="Maharashtra",
        customer_state="Maharashtra",
        apply_round_off=False,
    )
    assert calc.tax_type == "INTRA_STATE"
    assert calc.subtotal == Decimal("1000.00")
    assert calc.taxable_amount == Decimal("1000.00")
    assert calc.cgst_total == Decimal("90.00")
    assert calc.sgst_total == Decimal("90.00")
    assert calc.igst_total == Decimal("0.00")
    assert calc.tax_total == Decimal("180.00")
    assert calc.grand_total == Decimal("1180.00")
    assert calc.payment_status == "Paid"
    assert calc.balance_due == Decimal("0.00")


def test_inter_state_igst():
    calc = calculate_invoice(
        lines=[_line(qty=1, price="1000.00", gst="12.00")],
        business_state="Maharashtra",
        customer_state="Karnataka",
        apply_round_off=False,
    )
    assert calc.tax_type == "INTER_STATE"
    assert calc.cgst_total == Decimal("0.00")
    assert calc.sgst_total == Decimal("0.00")
    assert calc.igst_total == Decimal("120.00")
    assert calc.grand_total == Decimal("1120.00")


def test_multi_item_mixed_gst_rates_with_flat_discount():
    calc = calculate_invoice(
        lines=[
            _line("Paper", qty=1, price="300.00", gst="12.00", pid=1),
            _line("Mouse", qty=1, price="700.00", gst="18.00", pid=2),
        ],
        business_state="Delhi",
        customer_state="Delhi",
        discount_amount=Decimal("100.00"),
        apply_round_off=False,
    )
    # 10% proportional discount: Paper -30 -> 270 @12% (32.40), Mouse -70 -> 630 @18% (113.40)
    assert calc.subtotal == Decimal("1000.00")
    assert calc.discount_amount == Decimal("100.00")
    assert calc.taxable_amount == Decimal("900.00")
    assert calc.tax_total == Decimal("145.80")
    assert calc.grand_total == Decimal("1045.80")
    assert calc.cgst_total + calc.sgst_total == calc.tax_total


def test_decimal_precision_and_round_off():
    # Classic float trap: 0.1 + 0.2
    calc = calculate_invoice(
        lines=[
            _line("A", qty=1, price="19.99", gst="5.00", pid=1),
            _line("B", qty=3, price="0.10", gst="5.00", pid=2),
        ],
        business_state="Gujarat",
        customer_state="Gujarat",
        apply_round_off=True,
    )
    assert calc.subtotal == Decimal("20.29")
    # 20.29 + 5% (CGST 0.51 + SGST 0.51 = 1.02) -> 21.31 -> rounded to 21.00 (-0.31)
    assert calc.grand_total == Decimal("21.00")
    assert calc.taxable_amount + calc.tax_total + calc.round_off == calc.grand_total


def test_percentage_discount_and_partial_payment():
    calc = calculate_invoice(
        lines=[_line(qty=2, price="500.00", gst="18.00")],
        business_state="Maharashtra",
        customer_state="Maharashtra",
        discount_percent=Decimal("10.00"),
        apply_round_off=False,
        amount_paid=Decimal("500.00"),
    )
    assert calc.discount_amount == Decimal("100.00")
    assert calc.taxable_amount == Decimal("900.00")
    assert calc.grand_total == Decimal("1062.00")
    assert calc.amount_paid == Decimal("500.00")
    assert calc.balance_due == Decimal("562.00")
    assert calc.payment_status == "Partially Paid"


def test_pending_payment_status():
    calc = calculate_invoice(
        lines=[_line(qty=1, price="200.00", gst="0.00")],
        business_state="Maharashtra",
        payment_status_override="Pending",
    )
    assert calc.amount_paid == Decimal("0.00")
    assert calc.balance_due == Decimal("200.00")
    assert calc.payment_status == "Pending"


def test_validation_errors():
    with pytest.raises(ValidationError):
        calculate_invoice(lines=[], business_state="Maharashtra")

    with pytest.raises(ValidationError):
        calculate_invoice(
            lines=[_line(qty=1, price="100.00", gst="18.00")],
            business_state="Maharashtra",
            discount_amount=Decimal("200.00"),
        )

    with pytest.raises(ValidationError):
        calculate_invoice(
            lines=[_line(qty=1, price="100.00", gst="18.00")],
            business_state="Maharashtra",
            amount_paid=Decimal("999.00"),
        )
