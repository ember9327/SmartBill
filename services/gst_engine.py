"""Indian GST compliance engine for SmartBill AI.

Supports:
- Regular GST-registered, Composition, and Unregistered businesses
- Intra-state (CGST+SGST) vs Inter-state (IGST) vs Exempt/No-Tax determination
- Conditional document validation aligned with CGST Rule 46 particulars
- Document types: Tax Invoice, Bill of Supply, Credit Note, Debit Note, Proforma Invoice

Disclaimer: Automated checks help reduce errors but do NOT replace professional
CA/tax-advisor verification or constitute statutory GST compliance certification.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from utils.constants import get_state_code
from utils.helpers import normalize_state
from utils.validators import ValidationError, validate_optional_gstin


@dataclass
class GSTValidationReport:
    """Result of conditional GST document validation."""

    is_valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def determine_tax_regime(
    business_registration_type: str,
    document_type: str,
    business_state: str,
    place_of_supply_state: Optional[str] = None,
) -> str:
    """Determine ``INTRA_STATE``, ``INTER_STATE``, or ``EXEMPT_NO_TAX``.

    Composition taxpayers, Unregistered businesses, and Bills of Supply do NOT
    charge GST on issued documents.
    """
    reg = (business_registration_type or "REGULAR").upper()
    doc = (document_type or "TAX_INVOICE").upper()

    if reg in ("COMPOSITION", "UNREGISTERED") or doc == "BILL_OF_SUPPLY":
        return "EXEMPT_NO_TAX"

    b_state = normalize_state(business_state)
    pos_state = normalize_state(place_of_supply_state)
    if not pos_state or not b_state or b_state == pos_state:
        return "INTRA_STATE"
    return "INTER_STATE"


def resolve_place_of_supply(business_state: str, customer_state: Optional[str]) -> tuple[str, str]:
    """Return ``(state_name, two_digit_state_code)`` for Place of Supply."""
    state_name = (customer_state or "").strip() or (business_state or "Maharashtra").strip()
    return state_name, get_state_code(state_name)


def validate_document_for_gst(
    *,
    document_type: str,
    business: dict,
    customer_name: str,
    customer_address: str = "",
    customer_state: str = "",
    customer_gstin: str = "",
    customer_type: str = "B2C",
    has_hsn_missing: bool = False,
    related_invoice_id: Optional[int] = None,
    strict: bool = False,
) -> GSTValidationReport:
    """Perform conditional validation based on document type & registration status.

    Note: B2C retail transactions do NOT require customer GSTIN.
    """
    errors: List[str] = []
    warnings: List[str] = []

    doc = (document_type or "TAX_INVOICE").upper()
    reg = (business.get("gst_registration_type") or "REGULAR").upper()
    biz_name = (business.get("legal_name") or business.get("business_name") or "").strip()
    biz_gstin = (business.get("gstin") or "").strip()
    biz_state = (business.get("state") or "").strip()

    if not biz_name:
        errors.append("Supplier legal business name is required.")
    if not biz_state:
        errors.append("Supplier state is required for tax determination.")
    if not (customer_name or "").strip():
        errors.append("Recipient / customer name is required.")

    # Business GSTIN checks
    if reg == "REGULAR" and doc == "TAX_INVOICE":
        if not biz_gstin:
            warnings.append("Business GSTIN is not configured. Add it in Business Settings for a complete Tax Invoice.")
        else:
            try:
                validate_optional_gstin(biz_gstin)
            except ValidationError as exc:
                errors.append(f"Business GSTIN: {exc}")

    if reg == "COMPOSITION" and doc == "TAX_INVOICE":
        errors.append("Composition taxpayers cannot issue a GST Tax Invoice; please select 'Bill of Supply'.")

    if reg == "UNREGISTERED" and doc == "TAX_INVOICE":
        errors.append("Unregistered businesses cannot charge GST on a Tax Invoice; select 'Bill of Supply' or 'Proforma Invoice'.")

    # Customer GSTIN conditional validation (NOT mandatory for B2C!)
    if customer_gstin.strip():
        try:
            validate_optional_gstin(customer_gstin)
        except ValidationError as exc:
            errors.append(f"Customer GSTIN: {exc}")
    elif customer_type == "B2B" and doc == "TAX_INVOICE":
        warnings.append("Customer is marked B2B but has no GSTIN recorded.")

    if doc in ("CREDIT_NOTE", "DEBIT_NOTE") and not related_invoice_id:
        warnings.append("Linking a Credit/Debit Note to its original invoice is strongly recommended for GST reconciliation.")

    if doc == "TAX_INVOICE" and has_hsn_missing:
        warnings.append("One or more items do not have an HSN/SAC code configured.")

    if doc == "TAX_INVOICE" and not (customer_address or "").strip() and customer_type == "B2B":
        warnings.append("Recipient billing address is recommended for B2B Tax Invoices.")

    if business.get("e_invoicing_applicable") and doc in ("TAX_INVOICE", "CREDIT_NOTE", "DEBIT_NOTE"):
        warnings.append(
            "E-invoicing is marked applicable for this business. Unless submitted to an authorized "
            "IRP with a genuine IRN and signed QR code, this PDF is NOT a registered e-invoice."
        )

    if strict and errors:
        raise ValidationError("GST validation failed: " + " | ".join(errors))

    return GSTValidationReport(is_valid=len(errors) == 0, errors=errors, warnings=warnings)
