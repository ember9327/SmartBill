"""Professional A4 PDF invoice and payment receipt generator using ReportLab."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from utils.helpers import (
    ASSETS_DIR,
    INVOICES_DIR,
    RECEIPTS_DIR,
    ensure_unique_path,
    format_currency_ascii,
    format_date,
    format_datetime,
    sanitize_filename,
)

# Brand palette matching the Tkinter desktop UI
NAVY = colors.HexColor("#0F2942")
ACCENT_BLUE = colors.HexColor("#2563EB")
LIGHT_BG = colors.HexColor("#F4F6FA")
BORDER_GREY = colors.HexColor("#CBD5E1")
TEXT_DARK = colors.HexColor("#1E293B")
TEXT_MUTED = colors.HexColor("#64748B")
DANGER_RED = colors.HexColor("#B91C1C")
SUCCESS_GREEN = colors.HexColor("#15803D")


def _safe_text(value: Any) -> str:
    """Escape XML special characters for ReportLab Paragraphs."""
    text = "" if value is None else str(value)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )


def _find_logo_path() -> Optional[Path]:
    for name in ("logo.png", "logo.jpg", "logo.jpeg"):
        candidate = ASSETS_DIR / name
        if candidate.exists():
            return candidate
    return None


def _build_logo_cell():
    logo_path = _find_logo_path()
    if logo_path is not None:
        try:
            img = Image(str(logo_path), width=18 * mm, height=18 * mm, kind="proportional")
            return img
        except Exception:
            pass
    # Clean vector monogram badge when no custom logo image is provided.
    badge = Table([["SB"]], colWidths=[16 * mm], rowHeights=[16 * mm])
    badge.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 14),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ROUNDEDCORNERS", [4, 4, 4, 4]),
            ]
        )
    )
    return badge


def _styles():
    base = getSampleStyleSheet()
    return {
        "brand": ParagraphStyle(
            "Brand", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=16,
            leading=19, textColor=NAVY,
        ),
        "title": ParagraphStyle(
            "DocTitle", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=17,
            leading=20, textColor=NAVY, alignment=2,
        ),
        "normal": ParagraphStyle(
            "Body", parent=base["Normal"], fontName="Helvetica", fontSize=8.5,
            leading=11.5, textColor=TEXT_DARK,
        ),
        "small": ParagraphStyle(
            "Small", parent=base["Normal"], fontName="Helvetica", fontSize=7.5,
            leading=10, textColor=TEXT_MUTED,
        ),
        "bold": ParagraphStyle(
            "Bold", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.5,
            leading=11.5, textColor=TEXT_DARK,
        ),
        "label": ParagraphStyle(
            "Label", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.5,
            leading=10, textColor=ACCENT_BLUE,
        ),
        "right": ParagraphStyle(
            "Right", parent=base["Normal"], fontName="Helvetica", fontSize=8.5,
            leading=11.5, textColor=TEXT_DARK, alignment=2,
        ),
        "right_bold": ParagraphStyle(
            "RightBold", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=9,
            leading=12, textColor=NAVY, alignment=2,
        ),
        "void": ParagraphStyle(
            "Void", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=11,
            leading=14, textColor=colors.white, alignment=1,
        ),
    }


def generate_invoice_pdf(
    invoice: Dict[str, Any],
    business: Dict[str, Any],
    output_path: Optional[Path] = None,
) -> Path:
    """Generate a professional A4 GST invoice PDF.

    Never silently overwrites an existing file.
    """
    if output_path is not None:
        final_path = ensure_unique_path(Path(output_path))
    else:
        INVOICES_DIR.mkdir(parents=True, exist_ok=True)
        fname = f"Invoice_{sanitize_filename(invoice['invoice_number'])}.pdf"
        final_path = ensure_unique_path(INVOICES_DIR / fname)

    doc = SimpleDocTemplate(
        str(final_path),
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"Invoice {invoice['invoice_number']}",
        author=business.get("business_name", "SmartBill"),
    )

    st = _styles()
    elements = []
    usable_width = A4[0] - 28 * mm

    # Void watermark banner if cancelled
    if invoice.get("status") == "VOIDED":
        banner = Table(
            [[Paragraph(f"VOIDED / CANCELLED INVOICE — Reason: {_safe_text(invoice.get('void_reason') or 'Cancelled')}", st["void"])]],
            colWidths=[usable_width],
        )
        banner.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), DANGER_RED),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        elements.append(banner)
        elements.append(Spacer(1, 5 * mm))

    # Header section: Logo + Business info | TAX INVOICE metadata
    biz_lines = [f"<b>{_safe_text(business.get('business_name', 'SmartBill Retail Store'))}</b>"]
    if business.get("address"):
        biz_lines.append(_safe_text(business["address"]))
    contact_parts = []
    if business.get("phone"):
        contact_parts.append(f"Phone: {_safe_text(business['phone'])}")
    if business.get("email"):
        contact_parts.append(f"Email: {_safe_text(business['email'])}")
    if contact_parts:
        biz_lines.append(" | ".join(contact_parts))
    if business.get("state"):
        biz_lines.append(f"State: {_safe_text(business['state'])}")
    if business.get("gstin"):
        biz_lines.append(f"<b>GSTIN:</b> {_safe_text(business['gstin'])}")

    inv_meta_lines = [
        f"<b>Invoice No:</b> {_safe_text(invoice['invoice_number'])}",
        f"<b>Date:</b> {_safe_text(format_date(invoice.get('invoice_date')))}",
        f"<b>Payment Status:</b> {_safe_text(invoice.get('payment_status', 'Paid'))}",
        f"<b>Supply Type:</b> {'Intra-State (CGST+SGST)' if invoice.get('tax_type') == 'INTRA_STATE' else 'Inter-State (IGST)'}",
    ]

    header_table = Table(
        [
            [
                _build_logo_cell(),
                Paragraph("<br/>".join(biz_lines), st["normal"]),
                Paragraph(
                    f"<font size='15' color='#0F2942'><b>TAX INVOICE</b></font><br/><br/>"
                    + "<br/>".join(inv_meta_lines),
                    st["right"],
                ),
            ]
        ],
        colWidths=[20 * mm, usable_width * 0.48, usable_width * 0.52 - 20 * mm],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("LINEBELOW", (0, 0), (-1, 0), 1.5, NAVY),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, 5 * mm))

    # Bill To & Payment Summary cards
    cust_lines = [f"<b>{_safe_text(invoice.get('customer_name', 'Walk-in Customer'))}</b>"]
    if invoice.get("is_walk_in"):
        cust_lines.append("<font color='#64748B'><i>Walk-in Customer</i></font>")
    if invoice.get("customer_address"):
        cust_lines.append(_safe_text(invoice["customer_address"]))
    if invoice.get("customer_phone"):
        cust_lines.append(f"Phone: {_safe_text(invoice['customer_phone'])}")
    if invoice.get("customer_email"):
        cust_lines.append(f"Email: {_safe_text(invoice['customer_email'])}")
    if invoice.get("customer_state"):
        cust_lines.append(f"State: {_safe_text(invoice['customer_state'])}")

    pay_info = [
        f"<b>Method:</b> {_safe_text(invoice.get('payment_method', 'Cash'))}",
        f"<b>Status:</b> {_safe_text(invoice.get('payment_status', 'Paid'))}",
        f"<b>Amount Paid:</b> {format_currency_ascii(invoice.get('amount_paid', 0))}",
        f"<b>Balance Due:</b> {format_currency_ascii(invoice.get('balance_due', 0))}",
    ]

    info_table = Table(
        [
            [
                Paragraph("BILL TO", st["label"]),
                Paragraph("PAYMENT SUMMARY", st["label"]),
            ],
            [
                Paragraph("<br/>".join(cust_lines), st["normal"]),
                Paragraph("<br/>".join(pay_info), st["normal"]),
            ],
        ],
        colWidths=[usable_width * 0.56, usable_width * 0.44],
    )
    info_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
                ("BOX", (0, 0), (0, -1), 0.5, BORDER_GREY),
                ("BOX", (1, 0), (1, -1), 0.5, BORDER_GREY),
                ("TOPPADDING", (0, 0), (-1, 0), 6),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
                ("TOPPADDING", (0, 1), (-1, 1), 2),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    elements.append(info_table)
    elements.append(Spacer(1, 6 * mm))

    # Itemized product table
    is_intra = invoice.get("tax_type") == "INTRA_STATE"
    tax_col_header = "CGST/SGST" if is_intra else "IGST"
    item_rows = [[
        Paragraph("#", st["bold"]),
        Paragraph("Item Description", st["bold"]),
        Paragraph("Qty", st["right_bold"]),
        Paragraph("Unit Price", st["right_bold"]),
        Paragraph("Disc.", st["right_bold"]),
        Paragraph("Taxable", st["right_bold"]),
        Paragraph(f"GST %", st["right_bold"]),
        Paragraph(tax_col_header, st["right_bold"]),
        Paragraph("Total", st["right_bold"]),
    ]]

    # Make header text white on navy background
    header_style = ParagraphStyle("TblHdr", parent=st["bold"], textColor=colors.white, fontSize=7.5, leading=10)
    header_style_r = ParagraphStyle("TblHdrR", parent=header_style, alignment=2)
    item_rows[0] = [
        Paragraph("#", header_style),
        Paragraph("Product / Description", header_style),
        Paragraph("Qty", header_style_r),
        Paragraph("Rate", header_style_r),
        Paragraph("Disc.", header_style_r),
        Paragraph("Taxable", header_style_r),
        Paragraph("GST%", header_style_r),
        Paragraph(tax_col_header, header_style_r),
        Paragraph("Amount", header_style_r),
    ]

    for idx, item in enumerate(invoice.get("items", []), start=1):
        name = _safe_text(item.get("product_name_snapshot", ""))
        code = _safe_text(item.get("product_code_snapshot", ""))
        desc_html = f"<b>{name}</b><br/><font size='7' color='#64748B'>{code}</font>"
        tax_amt = Decimal(str(item.get("line_tax_total", 0)))
        if is_intra:
            gst_detail = (
                f"{format_currency_ascii(item.get('cgst_amount', 0))}<br/>"
                f"{format_currency_ascii(item.get('sgst_amount', 0))}"
            )
        else:
            gst_detail = format_currency_ascii(tax_amt)

        item_rows.append([
            Paragraph(str(idx), st["normal"]),
            Paragraph(desc_html, st["normal"]),
            Paragraph(str(item.get("quantity", 0)), st["right"]),
            Paragraph(format_currency_ascii(item.get("unit_price", 0)), st["right"]),
            Paragraph(format_currency_ascii(item.get("discount_amount", 0)), st["right"]),
            Paragraph(format_currency_ascii(item.get("taxable_value", 0)), st["right"]),
            Paragraph(f"{Decimal(str(item.get('gst_rate', 0))):.1f}%", st["right"]),
            Paragraph(gst_detail, st["right"]),
            Paragraph(format_currency_ascii(item.get("line_total", 0)), st["right_bold"]),
        ])

    col_widths = [
        8 * mm,
        usable_width - (8 + 11 + 22 + 19 + 23 + 13 + 23 + 25) * mm,
        11 * mm,
        22 * mm,
        19 * mm,
        23 * mm,
        13 * mm,
        23 * mm,
        25 * mm,
    ]
    items_table = Table(item_rows, colWidths=col_widths, repeatRows=1)
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
                ("GRID", (0, 0), (-1, -1), 0.4, BORDER_GREY),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(items_table)
    elements.append(Spacer(1, 5 * mm))

    # Totals panel (right side) + Terms (left side)
    totals_data = [
        ["Subtotal", format_currency_ascii(invoice.get("subtotal", 0))],
        ["Discount", f"- {format_currency_ascii(invoice.get('discount_amount', 0))}"],
        ["Taxable Value", format_currency_ascii(invoice.get("taxable_amount", 0))],
    ]
    if is_intra:
        totals_data.append(["CGST", format_currency_ascii(invoice.get("cgst_total", 0))])
        totals_data.append(["SGST", format_currency_ascii(invoice.get("sgst_total", 0))])
    else:
        totals_data.append(["IGST", format_currency_ascii(invoice.get("igst_total", 0))])

    round_off = Decimal(str(invoice.get("round_off", 0)))
    if round_off != Decimal("0.00"):
        totals_data.append(["Round Off", format_currency_ascii(round_off)])

    grand_idx = len(totals_data)
    totals_data.append(["GRAND TOTAL", format_currency_ascii(invoice.get("grand_total", 0))])
    totals_data.append(["Amount Paid", format_currency_ascii(invoice.get("amount_paid", 0))])
    totals_data.append(["Balance Due", format_currency_ascii(invoice.get("balance_due", 0))])

    totals_table = Table(totals_data, colWidths=[34 * mm, 36 * mm])
    totals_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("LINEBELOW", (0, grand_idx - 1), (-1, grand_idx - 1), 0.7, BORDER_GREY),
                ("BACKGROUND", (0, grand_idx), (-1, grand_idx), NAVY),
                ("TEXTCOLOR", (0, grand_idx), (-1, grand_idx), colors.white),
                ("FONTNAME", (0, grand_idx), (-1, grand_idx), "Helvetica-Bold"),
                ("FONTSIZE", (0, grand_idx), (-1, grand_idx), 9.5),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("TEXTCOLOR", (1, -1), (1, -1), DANGER_RED if Decimal(str(invoice.get("balance_due", 0))) > 0 else SUCCESS_GREEN),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER_GREY),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )

    notes_parts = []
    if invoice.get("notes"):
        notes_parts.append(f"<b>Notes:</b><br/>{_safe_text(invoice['notes'])}")
    terms_text = invoice.get("terms_and_conditions") or business.get("default_terms") or ""
    if terms_text:
        notes_parts.append(f"<b>Terms &amp; Conditions:</b><br/>{_safe_text(terms_text)}")
    notes_html = "<br/><br/>".join(notes_parts) if notes_parts else "Thank you for your business!"

    bottom_grid = Table(
        [[Paragraph(notes_html, st["small"]), totals_table]],
        colWidths=[usable_width - 74 * mm, 74 * mm],
    )
    bottom_grid.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(bottom_grid)
    elements.append(Spacer(1, 16 * mm))

    # Signature block
    sig_table = Table(
        [
            [
                Paragraph("Customer Signature", st["small"]),
                Paragraph(
                    f"For <b>{_safe_text(business.get('business_name', 'SmartBill'))}</b><br/><br/><br/>"
                    "___________________________<br/>Authorized Signatory",
                    ParagraphStyle("SigR", parent=st["small"], alignment=2),
                ),
            ]
        ],
        colWidths=[usable_width * 0.5, usable_width * 0.5],
    )
    sig_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                ("LINEABOVE", (0, 0), (0, 0), 0.5, BORDER_GREY),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(sig_table)
    elements.append(Spacer(1, 8 * mm))
    elements.append(
        Paragraph(
            "Computer-generated invoice created with SmartBill. Tax breakdown reflects configured rates; "
            "this document does not constitute automated GST compliance verification.",
            ParagraphStyle("Footer", parent=st["small"], alignment=1, textColor=TEXT_MUTED),
        )
    )

    doc.build(elements)
    return final_path


def generate_receipt_pdf(
    payment: Dict[str, Any],
    invoice: Dict[str, Any],
    business: Dict[str, Any],
    output_path: Optional[Path] = None,
) -> Path:
    """Generate a professional A4 payment receipt PDF without overwriting existing files."""
    if output_path is not None:
        final_path = ensure_unique_path(Path(output_path))
    else:
        RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
        fname = f"Receipt_{sanitize_filename(payment['receipt_number'])}.pdf"
        final_path = ensure_unique_path(RECEIPTS_DIR / fname)

    doc = SimpleDocTemplate(
        str(final_path),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Payment Receipt {payment['receipt_number']}",
        author=business.get("business_name", "SmartBill"),
    )

    st = _styles()
    usable_width = A4[0] - 32 * mm
    elements = []

    header = Table(
        [
            [
                _build_logo_cell(),
                Paragraph(
                    f"<b>{_safe_text(business.get('business_name', 'SmartBill Retail Store'))}</b><br/>"
                    f"{_safe_text(business.get('address', ''))}<br/>"
                    f"Phone: {_safe_text(business.get('phone', '-'))}",
                    st["normal"],
                ),
                Paragraph(
                    "<font size='15' color='#0F2942'><b>PAYMENT RECEIPT</b></font><br/>"
                    f"<b>Receipt No:</b> {_safe_text(payment['receipt_number'])}<br/>"
                    f"<b>Date:</b> {_safe_text(format_datetime(payment.get('payment_date')))}",
                    st["right"],
                ),
            ]
        ],
        colWidths=[20 * mm, usable_width * 0.45, usable_width * 0.55 - 20 * mm],
    )
    header.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, 0), 1.5, NAVY),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
            ]
        )
    )
    elements.append(header)
    elements.append(Spacer(1, 10 * mm))

    remaining = payment.get("remaining_balance", invoice.get("balance_due", Decimal("0.00")))
    details = [
        ["Receipt Number", _safe_text(payment["receipt_number"])],
        ["Related Invoice Number", _safe_text(invoice.get("invoice_number", payment.get("invoice_number", "")))],
        ["Customer Name", _safe_text(invoice.get("customer_name", payment.get("customer_name", "")))],
        ["Payment Date", _safe_text(format_datetime(payment.get("payment_date")))],
        ["Payment Method", _safe_text(payment.get("payment_method", ""))],
        ["Amount Received", format_currency_ascii(payment.get("amount_received", 0))],
        ["Invoice Grand Total", format_currency_ascii(invoice.get("grand_total", 0))],
        ["Remaining Balance", format_currency_ascii(remaining)],
    ]
    if payment.get("reference_note"):
        details.append(["Reference / Note", _safe_text(payment["reference_note"])])

    detail_table = Table(details, colWidths=[usable_width * 0.38, usable_width * 0.62])
    detail_table.setStyle(
        TableStyle(
            [
                ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, LIGHT_BG]),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (1, 5), (1, 5), "Helvetica-Bold"),
                ("TEXTCOLOR", (1, 5), (1, 5), SUCCESS_GREEN),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GREY),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    elements.append(detail_table)
    elements.append(Spacer(1, 20 * mm))

    sig = Table(
        [
            [
                Paragraph("Received With Thanks", st["bold"]),
                Paragraph(
                    f"For <b>{_safe_text(business.get('business_name', 'SmartBill'))}</b><br/><br/><br/>"
                    "___________________________<br/>Authorized Signatory",
                    ParagraphStyle("RecSig", parent=st["small"], alignment=2),
                ),
            ]
        ],
        colWidths=[usable_width * 0.5, usable_width * 0.5],
    )
    elements.append(sig)
    elements.append(Spacer(1, 10 * mm))
    elements.append(
        Paragraph(
            "This is a computer-generated payment receipt from SmartBill.",
            ParagraphStyle("RecFooter", parent=st["small"], alignment=1, textColor=TEXT_MUTED),
        )
    )

    doc.build(elements)
    return final_path
