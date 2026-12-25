"""GST Summary & Accountant-Review Reports powered by Pandas.

NOTE: These reports help business owners and accountants review tax data.
They are NOT automatically filed GST returns.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict

import pandas as pd

from database.db_connection import db_cursor


def generate_gst_summary_report(start_date: date, end_date: date, business_id: int = 1) -> Dict[str, Any]:
    """Build rate-wise GST breakdown, invoice summary, B2B/B2C, and Credit/Debit Note DataFrames."""
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT
                invoice_id, invoice_number, document_type, financial_year, invoice_date,
                customer_name, customer_gstin, place_of_supply, place_of_supply_code,
                tax_type, taxable_amount, cgst_total, sgst_total, igst_total,
                cess_total, tax_total, grand_total, status
            FROM invoices
            WHERE business_id = %s AND status = 'ACTIVE'
              AND document_type != 'PROFORMA_INVOICE'
              AND DATE(invoice_date) BETWEEN %s AND %s
            ORDER BY invoice_date ASC, invoice_id ASC
            """,
            (int(business_id), start_date, end_date),
        )
        inv_rows = cur.fetchall()

        cur.execute(
            """
            SELECT
                it.gst_rate, it.is_exempt, it.hsn_sac_snapshot, it.taxable_value,
                it.cgst_amount, it.sgst_amount, it.igst_amount, it.cess_amount,
                it.line_total, i.document_type
            FROM invoice_items it
            INNER JOIN invoices i ON i.invoice_id = it.invoice_id
            WHERE i.business_id = %s AND i.status = 'ACTIVE'
              AND i.document_type != 'PROFORMA_INVOICE'
              AND DATE(i.invoice_date) BETWEEN %s AND %s
            """,
            (int(business_id), start_date, end_date),
        )
        item_rows = cur.fetchall()

    inv_df = pd.DataFrame(inv_rows) if inv_rows else pd.DataFrame(columns=[
        "invoice_id", "invoice_number", "document_type", "financial_year", "invoice_date",
        "customer_name", "customer_gstin", "place_of_supply", "place_of_supply_code",
        "tax_type", "taxable_amount", "cgst_total", "sgst_total", "igst_total",
        "cess_total", "tax_total", "grand_total", "status",
    ])
    for c in ("taxable_amount", "cgst_total", "sgst_total", "igst_total", "cess_total", "tax_total", "grand_total"):
        if c in inv_df.columns and not inv_df.empty:
            inv_df[c] = inv_df[c].astype(float)

    item_df = pd.DataFrame(item_rows) if item_rows else pd.DataFrame(columns=[
        "gst_rate", "is_exempt", "hsn_sac_snapshot", "taxable_value",
        "cgst_amount", "sgst_amount", "igst_amount", "cess_amount", "line_total", "document_type",
    ])
    if not item_df.empty:
        for c in ("gst_rate", "taxable_value", "cgst_amount", "sgst_amount", "igst_amount", "cess_amount", "line_total"):
            item_df[c] = item_df[c].astype(float)
        rate_summary_df = (
            item_df.groupby(["gst_rate", "is_exempt"], as_index=False)
            .agg(
                taxable_value=("taxable_value", "sum"),
                cgst=("cgst_amount", "sum"),
                sgst=("sgst_amount", "sum"),
                igst=("igst_amount", "sum"),
                cess=("cess_amount", "sum"),
                total_value=("line_total", "sum"),
            )
            .sort_values("gst_rate")
        )
        hsn_df = (
            item_df.assign(hsn_sac=item_df["hsn_sac_snapshot"].fillna("UNSPECIFIED").replace("", "UNSPECIFIED"))
            .groupby("hsn_sac", as_index=False)
            .agg(
                taxable_value=("taxable_value", "sum"),
                cgst=("cgst_amount", "sum"),
                sgst=("sgst_amount", "sum"),
                igst=("igst_amount", "sum"),
                cess=("cess_amount", "sum"),
                total_value=("line_total", "sum"),
            )
            .sort_values("total_value", ascending=False)
        )
    else:
        rate_summary_df = pd.DataFrame(columns=["gst_rate", "is_exempt", "taxable_value", "cgst", "sgst", "igst", "cess", "total_value"])
        hsn_df = pd.DataFrame(columns=["hsn_sac", "taxable_value", "cgst", "sgst", "igst", "cess", "total_value"])

    credit_notes_df = inv_df[inv_df["document_type"] == "CREDIT_NOTE"].copy() if not inv_df.empty else inv_df.copy()
    debit_notes_df = inv_df[inv_df["document_type"] == "DEBIT_NOTE"].copy() if not inv_df.empty else inv_df.copy()
    sales_df = inv_df[inv_df["document_type"].isin(["TAX_INVOICE", "BILL_OF_SUPPLY"])].copy() if not inv_df.empty else inv_df.copy()

    def _sum(df: pd.DataFrame, col: str) -> float:
        return round(float(df[col].sum()), 2) if (not df.empty and col in df.columns) else 0.0

    metrics = {
        "taxable_sales": _sum(sales_df, "taxable_amount"),
        "cgst_collected": _sum(sales_df, "cgst_total"),
        "sgst_collected": _sum(sales_df, "sgst_total"),
        "igst_collected": _sum(sales_df, "igst_total"),
        "cess_collected": _sum(sales_df, "cess_total"),
        "credit_notes_total": _sum(credit_notes_df, "grand_total"),
        "debit_notes_total": _sum(debit_notes_df, "grand_total"),
        "exempt_sales": round(float(item_df[item_df["is_exempt"] == 1]["taxable_value"].sum()), 2) if not item_df.empty else 0.0,
        "b2b_count": int((sales_df["customer_gstin"].fillna("").str.strip() != "").sum()) if not sales_df.empty else 0,
        "b2c_count": int((sales_df["customer_gstin"].fillna("").str.strip() == "").sum()) if not sales_df.empty else 0,
    }

    return {
        "start_date": start_date,
        "end_date": end_date,
        "metrics": metrics,
        "rate_summary_df": rate_summary_df,
        "hsn_summary_df": hsn_df,
        "invoices_df": inv_df,
        "credit_notes_df": credit_notes_df,
        "debit_notes_df": debit_notes_df,
    }
