"""Compatibility wrapper delegating to central SmartBill AI billing & GST engines."""

from services.billing_engine import (
    InvoiceCalculation,
    InvoiceLineInput,
    InvoiceLineResult,
    calculate_document as calculate_invoice,
)
from services.gst_engine import determine_tax_regime
from utils.money import HUNDRED, ONE_RUPEE, TWO_PLACES, ZERO, money, to_decimal


def determine_tax_type(business_state: str, customer_state: str | None = None) -> str:
    """Backward-compatible wrapper for intra-state vs inter-state GST determination."""
    return determine_tax_regime("REGULAR", "TAX_INVOICE", business_state, customer_state)

__all__ = [
    "HUNDRED",
    "ONE_RUPEE",
    "TWO_PLACES",
    "ZERO",
    "InvoiceCalculation",
    "InvoiceLineInput",
    "InvoiceLineResult",
    "calculate_invoice",
    "determine_tax_type",
    "money",
    "to_decimal",
]
