"""Single trusted Decimal-based billing calculation engine for SmartBill AI.

Reused identically by:
- Tkinter Desktop GUI
- FastAPI WhatsApp AI Backend
- ReportLab PDF Generator
- Pandas Reporting Module
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional, Sequence

from services.gst_engine import determine_tax_regime
from utils.money import HUNDRED, TWO_PLACES, ZERO, money, round_to_rupee, to_decimal
from utils.validators import ValidationError


@dataclass
class InvoiceLineInput:
    """Line item supplied to the central billing engine."""

    product_id: Optional[int]
    product_code: str
    product_name: str
    category: str
    description: str
    quantity: int
    unit_price: Decimal
    gst_rate: Decimal
    item_discount: Decimal = ZERO
    hsn_sac: str = ""
    unit: str = "PCS"
    cess_rate: Decimal = ZERO
    is_exempt: bool = False


@dataclass
class InvoiceLineResult:
    """Authoritative calculated line item snapshot."""

    product_id: Optional[int]
    product_code: str
    product_name: str
    category: str
    description: str
    quantity: int
    unit_price: Decimal
    line_subtotal: Decimal
    discount_amount: Decimal
    taxable_value: Decimal
    gst_rate: Decimal
    cgst_rate: Decimal
    sgst_rate: Decimal
    igst_rate: Decimal
    cess_rate: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    cess_amount: Decimal
    line_tax_total: Decimal
    line_total: Decimal
    hsn_sac: str = ""
    unit: str = "PCS"
    is_exempt: bool = False


@dataclass
class InvoiceCalculation:
    """Complete authoritative totals for any SmartBill document."""

    tax_type: str
    items: List[InvoiceLineResult] = field(default_factory=list)
    subtotal: Decimal = ZERO
    discount_percent: Decimal = ZERO
    discount_amount: Decimal = ZERO
    taxable_amount: Decimal = ZERO
    cgst_total: Decimal = ZERO
    sgst_total: Decimal = ZERO
    igst_total: Decimal = ZERO
    cess_total: Decimal = ZERO
    tax_total: Decimal = ZERO
    round_off: Decimal = ZERO
    grand_total: Decimal = ZERO
    amount_paid: Decimal = ZERO
    balance_due: Decimal = ZERO
    payment_status: str = "Paid"


def calculate_document(
    lines: Sequence[InvoiceLineInput],
    business_state: str,
    customer_state: Optional[str] = None,
    discount_amount: Decimal = ZERO,
    discount_percent: Decimal = ZERO,
    apply_round_off: bool = True,
    amount_paid: Optional[Decimal] = None,
    payment_status_override: Optional[str] = None,
    business_registration_type: str = "REGULAR",
    document_type: str = "TAX_INVOICE",
) -> InvoiceCalculation:
    """Calculate line-level and document-level GST, Cess, discounts, and balances."""
    if not lines:
        raise ValidationError("Add at least one product to the document.")

    tax_type = determine_tax_regime(
        business_registration_type=business_registration_type,
        document_type=document_type,
        business_state=business_state,
        place_of_supply_state=customer_state,
    )

    disc_pct = to_decimal(discount_percent)
    disc_flat = to_decimal(discount_amount)

    if disc_pct < ZERO or disc_pct > HUNDRED:
        raise ValidationError("Discount percentage must be between 0% and 100%.")
    if disc_flat < ZERO:
        raise ValidationError("Discount amount cannot be negative.")
    if disc_pct > ZERO and disc_flat > ZERO:
        raise ValidationError("Specify either a discount percentage or a flat discount amount, not both.")

    prepared_subtotals: List[Decimal] = []
    after_item_disc: List[Decimal] = []
    subtotal_sum = ZERO
    item_disc_sum = ZERO

    for line in lines:
        if line.quantity <= 0:
            raise ValidationError(f"Quantity for '{line.product_name}' must be greater than zero.")
        price = money(line.unit_price)
        rate = to_decimal(line.gst_rate)
        cess_r = to_decimal(line.cess_rate)
        item_disc = money(line.item_discount)

        if price < ZERO:
            raise ValidationError(f"Unit price for '{line.product_name}' cannot be negative.")
        if rate < ZERO or rate > HUNDRED:
            raise ValidationError(f"GST rate for '{line.product_name}' must be between 0% and 100%.")
        if cess_r < ZERO or cess_r > HUNDRED:
            raise ValidationError(f"Cess rate for '{line.product_name}' must be between 0% and 100%.")

        line_sub = money(price * Decimal(line.quantity))
        if item_disc < ZERO or item_disc > line_sub:
            raise ValidationError(f"Discount for '{line.product_name}' cannot exceed line subtotal.")
        prepared_subtotals.append(line_sub)
        after_item_disc.append(money(line_sub - item_disc))
        subtotal_sum += line_sub
        item_disc_sum += item_disc

    net_before_inv_disc = money(subtotal_sum - item_disc_sum)
    inv_discount_total = money(net_before_inv_disc * disc_pct / HUNDRED) if disc_pct > ZERO else money(disc_flat)
    if inv_discount_total > net_before_inv_disc:
        raise ValidationError("Discount cannot exceed the invoice subtotal.")

    # Proportional invoice-level discount allocation across lines (exact penny sum)
    allocated_inv_discounts: List[Decimal] = [ZERO] * len(lines)
    if inv_discount_total > ZERO and net_before_inv_disc > ZERO:
        running = ZERO
        last_nonzero_idx = max(i for i, val in enumerate(after_item_disc) if val > ZERO)
        for i, line_net in enumerate(after_item_disc):
            if i == last_nonzero_idx:
                allocated_inv_discounts[i] = money(inv_discount_total - running)
            elif line_net > ZERO:
                share = money(inv_discount_total * line_net / net_before_inv_disc)
                allocated_inv_discounts[i] = share
                running += share

    results: List[InvoiceLineResult] = []
    taxable_sum = ZERO
    cgst_sum = ZERO
    sgst_sum = ZERO
    igst_sum = ZERO
    cess_sum = ZERO
    total_discount_sum = ZERO

    for i, line in enumerate(lines):
        price = money(line.unit_price)
        line_sub = prepared_subtotals[i]
        line_disc = money(money(line.item_discount) + allocated_inv_discounts[i])
        taxable = max(ZERO, money(line_sub - line_disc))

        if tax_type == "EXEMPT_NO_TAX" or line.is_exempt:
            rate = ZERO
            cess_r = ZERO
            cgst_rate = sgst_rate = igst_rate = ZERO
            cgst_amt = sgst_amt = igst_amt = cess_amt = ZERO
        elif tax_type == "INTRA_STATE":
            rate = money(line.gst_rate)
            cess_r = money(line.cess_rate)
            cgst_rate = (rate / Decimal("2")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            sgst_rate = money(rate - cgst_rate)
            igst_rate = ZERO
            cgst_amt = money(taxable * cgst_rate / HUNDRED)
            sgst_amt = money(taxable * sgst_rate / HUNDRED)
            igst_amt = ZERO
            cess_amt = money(taxable * cess_r / HUNDRED)
        else:  # INTER_STATE
            rate = money(line.gst_rate)
            cess_r = money(line.cess_rate)
            cgst_rate = sgst_rate = ZERO
            igst_rate = rate
            cgst_amt = sgst_amt = ZERO
            igst_amt = money(taxable * igst_rate / HUNDRED)
            cess_amt = money(taxable * cess_r / HUNDRED)

        line_tax = money(cgst_amt + sgst_amt + igst_amt + cess_amt)
        line_total = money(taxable + line_tax)

        total_discount_sum += line_disc
        taxable_sum += taxable
        cgst_sum += cgst_amt
        sgst_sum += sgst_amt
        igst_sum += igst_amt
        cess_sum += cess_amt

        results.append(
            InvoiceLineResult(
                product_id=line.product_id,
                product_code=line.product_code,
                product_name=line.product_name,
                category=line.category,
                description=line.description,
                quantity=line.quantity,
                unit_price=price,
                line_subtotal=line_sub,
                discount_amount=line_disc,
                taxable_value=taxable,
                gst_rate=rate,
                cgst_rate=cgst_rate,
                sgst_rate=sgst_rate,
                igst_rate=igst_rate,
                cess_rate=cess_r,
                cgst_amount=cgst_amt,
                sgst_amount=sgst_amt,
                igst_amount=igst_amt,
                cess_amount=cess_amt,
                line_tax_total=line_tax,
                line_total=line_total,
                hsn_sac=line.hsn_sac,
                unit=line.unit,
                is_exempt=bool(line.is_exempt),
            )
        )

    tax_total = money(cgst_sum + sgst_sum + igst_sum + cess_sum)
    exact_grand = money(taxable_sum + tax_total)

    if apply_round_off:
        grand_total, round_off = round_to_rupee(exact_grand)
    else:
        grand_total, round_off = exact_grand, ZERO

    if amount_paid is None:
        paid = ZERO if payment_status_override == "Pending" or document_type == "PROFORMA_INVOICE" else grand_total
    else:
        paid = money(amount_paid)

    if paid < ZERO:
        raise ValidationError("Amount paid cannot be negative.")
    if paid > grand_total:
        raise ValidationError(
            f"Amount paid ({paid:.2f}) cannot exceed document grand total ({grand_total:.2f})."
        )

    balance = money(grand_total - paid)
    if balance == ZERO and grand_total >= ZERO:
        status = "Paid"
    elif paid == ZERO:
        status = "Pending"
    else:
        status = "Partially Paid"

    return InvoiceCalculation(
        tax_type=tax_type,
        items=results,
        subtotal=money(subtotal_sum),
        discount_percent=money(disc_pct),
        discount_amount=money(total_discount_sum),
        taxable_amount=money(taxable_sum),
        cgst_total=money(cgst_sum),
        sgst_total=money(sgst_sum),
        igst_total=money(igst_sum),
        cess_total=money(cess_sum),
        tax_total=tax_total,
        round_off=round_off,
        grand_total=grand_total,
        amount_paid=paid,
        balance_due=balance,
        payment_status=status,
    )
