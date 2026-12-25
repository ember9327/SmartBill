"""Tests for Pandas sales analytics and CSV export."""

from datetime import datetime
from pathlib import Path
import pandas as pd

from modules.reports import build_sales_report_from_frames, export_dataframe_to_csv


def test_revenue_vs_cash_collected_vs_outstanding():
    invoices_df = pd.DataFrame([
        {
            "invoice_id": 1, "invoice_number": "SB-2026-0001",
            "invoice_date": pd.Timestamp("2026-12-10"), "customer_name": "A",
            "tax_type": "INTRA_STATE", "subtotal": 1000.0, "discount_amount": 0.0,
            "taxable_amount": 1000.0, "cgst_total": 90.0, "sgst_total": 90.0,
            "igst_total": 0.0, "tax_total": 180.0, "grand_total": 1180.0,
            "amount_paid": 1180.0, "balance_due": 0.0, "payment_method": "UPI",
            "payment_status": "Paid", "status": "ACTIVE",
        },
        {
            "invoice_id": 2, "invoice_number": "SB-2026-0002",
            "invoice_date": pd.Timestamp("2026-12-15"), "customer_name": "B",
            "tax_type": "INTRA_STATE", "subtotal": 500.0, "discount_amount": 0.0,
            "taxable_amount": 500.0, "cgst_total": 45.0, "sgst_total": 45.0,
            "igst_total": 0.0, "tax_total": 90.0, "grand_total": 590.0,
            "amount_paid": 200.0, "balance_due": 390.0, "payment_method": "Cash",
            "payment_status": "Partially Paid", "status": "ACTIVE",
        },
    ])
    payments_df = pd.DataFrame([
        {"payment_id": 1, "receipt_number": "RCP-1", "invoice_id": 1, "payment_date": pd.Timestamp("2026-12-10"), "amount_received": 1180.0, "payment_method": "UPI", "invoice_number": "SB-2026-0001", "customer_name": "A"},
        {"payment_id": 2, "receipt_number": "RCP-2", "invoice_id": 2, "payment_date": pd.Timestamp("2026-12-15"), "amount_received": 200.0, "payment_method": "Cash", "invoice_number": "SB-2026-0002", "customer_name": "B"},
    ])
    items_df = pd.DataFrame([
        {"invoice_id": 1, "product_id": 1, "product_code_snapshot": "P1", "product_name_snapshot": "Mouse", "category_snapshot": "Electronics", "quantity": 2, "unit_price": 500.0, "taxable_value": 1000.0, "line_tax_total": 180.0, "line_total": 1180.0, "invoice_date": pd.Timestamp("2026-12-10")},
        {"invoice_id": 2, "product_id": 2, "product_code_snapshot": "P2", "product_name_snapshot": "Paper", "category_snapshot": "Stationery", "quantity": 5, "unit_price": 100.0, "taxable_value": 500.0, "line_tax_total": 90.0, "line_total": 590.0, "invoice_date": pd.Timestamp("2026-12-15")},
    ])

    report = build_sales_report_from_frames(invoices_df, payments_df, items_df)
    m = report["metrics"]

    # CRITICAL financial integrity check:
    assert m["total_revenue"] == 1770.0
    assert m["cash_collected"] == 1380.0
    assert m["outstanding_balance"] == 390.0
    assert m["cash_collected"] + m["outstanding_balance"] == m["total_revenue"]
    assert m["transaction_count"] == 2
    assert m["average_invoice_value"] == 885.0
    assert report["best_sellers_df"].iloc[0]["product_name"] == "Paper"
    assert set(report["payment_method_df"]["payment_method"]) == {"UPI", "Cash"}
    assert float(report["payment_method_df"]["amount_collected"].sum()) == 1380.0


def test_export_dataframe_to_csv_no_overwrite(tmp_path: Path):
    df = pd.DataFrame([{"col": "val", "num": 123}])
    target = tmp_path / "report.csv"
    p1 = export_dataframe_to_csv(df, "report", target_path=target)
    p2 = export_dataframe_to_csv(df, "report", target_path=target)
    assert p1.exists() and p2.exists() and p1 != p2
    assert "col,num" in p1.read_text(encoding="utf-8-sig")
