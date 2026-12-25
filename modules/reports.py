"""Sales analytics and reporting service powered by Pandas.

Distinguishes clearly between:
- Total Revenue (Billed Sales): sum of grand_total on ACTIVE invoices.
- Cash Collected: sum of amount_received on non-voided payments.
- Outstanding Balances: sum of balance_due on ACTIVE invoices.

Unpaid invoice balances are never counted as collected cash.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from database.db_connection import db_cursor
from utils.helpers import REPORTS_DIR, ensure_unique_path, sanitize_filename


def get_period_dates(period: str, custom_start: Optional[date] = None, custom_end: Optional[date] = None) -> Tuple[date, date]:
    """Resolve friendly period names into inclusive ``(start_date, end_date)`` pairs."""
    today = date.today()
    key = period.strip().lower()
    if key == "daily":
        return today, today
    if key == "weekly":
        return today - timedelta(days=6), today
    if key == "monthly":
        return today.replace(day=1), today
    if key == "all time":
        return date(2000, 1, 1), today
    if custom_start is not None and custom_end is not None:
        if custom_start > custom_end:
            return custom_end, custom_start
        return custom_start, custom_end
    return today.replace(day=1), today


def _fetch_invoices_df(start_date: date, end_date: date) -> pd.DataFrame:
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT
                invoice_id, invoice_number, invoice_date, customer_name,
                tax_type, subtotal, discount_amount, taxable_amount,
                cgst_total, sgst_total, igst_total, tax_total,
                grand_total, amount_paid, balance_due,
                payment_method, payment_status, status
            FROM invoices
            WHERE status = 'ACTIVE'
              AND DATE(invoice_date) BETWEEN %s AND %s
            ORDER BY invoice_date ASC
            """,
            (start_date, end_date),
        )
        rows = cur.fetchall()
    return _normalize_invoices_df(rows)


def _normalize_invoices_df(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    cols = [
        "invoice_id", "invoice_number", "invoice_date", "customer_name",
        "tax_type", "subtotal", "discount_amount", "taxable_amount",
        "cgst_total", "sgst_total", "igst_total", "tax_total",
        "grand_total", "amount_paid", "balance_due",
        "payment_method", "payment_status", "status",
    ]
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows)
    df["invoice_date"] = pd.to_datetime(df["invoice_date"])
    for c in [
        "subtotal", "discount_amount", "taxable_amount", "cgst_total",
        "sgst_total", "igst_total", "tax_total", "grand_total",
        "amount_paid", "balance_due",
    ]:
        df[c] = df[c].astype(float)
    return df


def _fetch_payments_df(start_date: date, end_date: date) -> pd.DataFrame:
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT
                p.payment_id, p.receipt_number, p.invoice_id, p.payment_date,
                p.amount_received, p.payment_method, i.invoice_number, i.customer_name
            FROM payments p
            INNER JOIN invoices i ON i.invoice_id = p.invoice_id
            WHERE p.is_voided = 0
              AND i.status = 'ACTIVE'
              AND DATE(p.payment_date) BETWEEN %s AND %s
            ORDER BY p.payment_date ASC
            """,
            (start_date, end_date),
        )
        rows = cur.fetchall()
    return _normalize_payments_df(rows)


def _normalize_payments_df(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    cols = [
        "payment_id", "receipt_number", "invoice_id", "payment_date",
        "amount_received", "payment_method", "invoice_number", "customer_name",
    ]
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows)
    df["payment_date"] = pd.to_datetime(df["payment_date"])
    df["amount_received"] = df["amount_received"].astype(float)
    return df


def _fetch_items_df(start_date: date, end_date: date) -> pd.DataFrame:
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT
                it.invoice_id, it.product_id, it.product_code_snapshot,
                it.product_name_snapshot, it.category_snapshot,
                it.quantity, it.unit_price, it.taxable_value,
                it.line_tax_total, it.line_total, i.invoice_date
            FROM invoice_items it
            INNER JOIN invoices i ON i.invoice_id = it.invoice_id
            WHERE i.status = 'ACTIVE'
              AND DATE(i.invoice_date) BETWEEN %s AND %s
            ORDER BY i.invoice_date ASC
            """,
            (start_date, end_date),
        )
        rows = cur.fetchall()
    return _normalize_items_df(rows)


def _normalize_items_df(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    cols = [
        "invoice_id", "product_id", "product_code_snapshot",
        "product_name_snapshot", "category_snapshot", "quantity",
        "unit_price", "taxable_value", "line_tax_total", "line_total", "invoice_date",
    ]
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows)
    df["quantity"] = df["quantity"].astype(int)
    for c in ["unit_price", "taxable_value", "line_tax_total", "line_total"]:
        df[c] = df[c].astype(float)
    df["invoice_date"] = pd.to_datetime(df["invoice_date"])
    return df


def build_sales_report_from_frames(
    invoices_df: pd.DataFrame,
    payments_df: pd.DataFrame,
    items_df: pd.DataFrame,
    low_stock_df: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """Compute all sales KPIs and breakdown DataFrames purely with Pandas.

    Separating this pure function makes financial reporting thoroughly unit-testable.
    """
    tx_count = int(len(invoices_df))
    total_revenue = round(float(invoices_df["grand_total"].sum()), 2) if tx_count else 0.0
    outstanding_balance = round(float(invoices_df["balance_due"].sum()), 2) if tx_count else 0.0
    avg_invoice_value = round(total_revenue / tx_count, 2) if tx_count else 0.0
    total_tax = round(float(invoices_df["tax_total"].sum()), 2) if tx_count else 0.0
    total_discount = round(float(invoices_df["discount_amount"].sum()), 2) if tx_count else 0.0

    cash_collected = round(float(payments_df["amount_received"].sum()), 2) if not payments_df.empty else 0.0

    # Daily revenue trend
    if not invoices_df.empty:
        daily_df = (
            invoices_df.assign(sale_date=invoices_df["invoice_date"].dt.date)
            .groupby("sale_date", as_index=False)
            .agg(
                invoices=("invoice_id", "count"),
                revenue=("grand_total", "sum"),
                outstanding=("balance_due", "sum"),
            )
            .sort_values("sale_date")
        )
        monthly_df = (
            invoices_df.assign(month=invoices_df["invoice_date"].dt.to_period("M").astype(str))
            .groupby("month", as_index=False)
            .agg(invoices=("invoice_id", "count"), revenue=("grand_total", "sum"))
            .sort_values("month")
        )
    else:
        daily_df = pd.DataFrame(columns=["sale_date", "invoices", "revenue", "outstanding"])
        monthly_df = pd.DataFrame(columns=["month", "invoices", "revenue"])

    # Product-wise & best-selling products
    if not items_df.empty:
        product_sales_df = (
            items_df.groupby(["product_code_snapshot", "product_name_snapshot", "category_snapshot"], as_index=False)
            .agg(
                quantity_sold=("quantity", "sum"),
                taxable_sales=("taxable_value", "sum"),
                tax_collected=("line_tax_total", "sum"),
                total_sales=("line_total", "sum"),
            )
            .rename(
                columns={
                    "product_code_snapshot": "product_code",
                    "product_name_snapshot": "product_name",
                    "category_snapshot": "category",
                }
            )
            .sort_values(["quantity_sold", "total_sales"], ascending=[False, False])
            .reset_index(drop=True)
        )
        category_sales_df = (
            items_df.groupby("category_snapshot", as_index=False)
            .agg(
                quantity_sold=("quantity", "sum"),
                total_sales=("line_total", "sum"),
            )
            .rename(columns={"category_snapshot": "category"})
            .sort_values("total_sales", ascending=False)
            .reset_index(drop=True)
        )
    else:
        product_sales_df = pd.DataFrame(
            columns=["product_code", "product_name", "category", "quantity_sold", "taxable_sales", "tax_collected", "total_sales"]
        )
        category_sales_df = pd.DataFrame(columns=["category", "quantity_sold", "total_sales"])

    # Payment-method distribution based on ACTUAL collected payments (never unpaid balances)
    if not payments_df.empty:
        payment_method_df = (
            payments_df.groupby("payment_method", as_index=False)
            .agg(
                receipt_count=("payment_id", "count"),
                amount_collected=("amount_received", "sum"),
            )
            .sort_values("amount_collected", ascending=False)
            .reset_index(drop=True)
        )
    else:
        payment_method_df = pd.DataFrame(columns=["payment_method", "receipt_count", "amount_collected"])

    return {
        "metrics": {
            "total_revenue": total_revenue,
            "cash_collected": cash_collected,
            "outstanding_balance": outstanding_balance,
            "transaction_count": tx_count,
            "average_invoice_value": avg_invoice_value,
            "total_tax": total_tax,
            "total_discount": total_discount,
        },
        "invoices_df": invoices_df,
        "payments_df": payments_df,
        "daily_sales_df": daily_df,
        "monthly_sales_df": monthly_df,
        "product_sales_df": product_sales_df,
        "best_sellers_df": product_sales_df.head(10).copy(),
        "category_sales_df": category_sales_df,
        "payment_method_df": payment_method_df,
        "low_stock_df": low_stock_df if low_stock_df is not None else pd.DataFrame(),
    }


def generate_sales_report(start_date: date, end_date: date) -> Dict[str, Any]:
    """Fetch MySQL records for ``[start_date, end_date]`` and analyze via Pandas."""
    invoices_df = _fetch_invoices_df(start_date, end_date)
    payments_df = _fetch_payments_df(start_date, end_date)
    items_df = _fetch_items_df(start_date, end_date)

    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT product_code, product_name, category, quantity, min_stock_threshold, selling_price
            FROM products
            WHERE is_active = 1 AND quantity <= min_stock_threshold
            ORDER BY quantity ASC, product_name ASC
            """
        )
        low_rows = cur.fetchall()
    low_stock_df = pd.DataFrame(low_rows) if low_rows else pd.DataFrame(
        columns=["product_code", "product_name", "category", "quantity", "min_stock_threshold", "selling_price"]
    )

    report = build_sales_report_from_frames(invoices_df, payments_df, items_df, low_stock_df)
    report["start_date"] = start_date
    report["end_date"] = end_date
    return report


def get_dashboard_summary() -> Dict[str, Any]:
    """Fetch live KPIs, recent invoices, low-stock items, and charts for Dashboard."""
    today = date.today()
    six_months_ago = (today.replace(day=1) - timedelta(days=180)).replace(day=1)

    with db_cursor(dictionary=True) as cur:
        cur.execute(
            """
            SELECT
                COUNT(*) AS invoice_count,
                COALESCE(SUM(grand_total), 0.00) AS total_sales,
                COALESCE(SUM(balance_due), 0.00) AS outstanding_balance
            FROM invoices
            WHERE status = 'ACTIVE'
            """
        )
        inv_totals = cur.fetchone() or {}

        cur.execute(
            """
            SELECT COALESCE(SUM(amount_received), 0.00) AS cash_collected
            FROM payments p
            INNER JOIN invoices i ON i.invoice_id = p.invoice_id
            WHERE p.is_voided = 0 AND i.status = 'ACTIVE'
            """
        )
        pay_totals = cur.fetchone() or {}

        cur.execute(
            """
            SELECT COALESCE(SUM(grand_total), 0.00) AS today_sales,
                   COUNT(*) AS today_invoices
            FROM invoices
            WHERE status = 'ACTIVE' AND DATE(invoice_date) = %s
            """,
            (today,),
        )
        today_totals = cur.fetchone() or {}

        cur.execute("SELECT COUNT(*) AS cnt FROM products WHERE is_active = 1")
        total_products = int((cur.fetchone() or {}).get("cnt", 0))

        cur.execute("SELECT COUNT(*) AS cnt FROM customers WHERE is_active = 1")
        total_customers = int((cur.fetchone() or {}).get("cnt", 0))

        cur.execute(
            """
            SELECT product_id, product_code, product_name, category, quantity, min_stock_threshold
            FROM products
            WHERE is_active = 1 AND quantity <= min_stock_threshold
            ORDER BY quantity ASC, product_name ASC
            LIMIT 10
            """
        )
        low_stock_items = cur.fetchall()

        cur.execute(
            """
            SELECT invoice_id, invoice_number, invoice_date, customer_name,
                   grand_total, amount_paid, balance_due, payment_status, status
            FROM invoices
            ORDER BY invoice_date DESC, invoice_id DESC
            LIMIT 10
            """
        )
        recent_invoices = cur.fetchall()

        cur.execute(
            """
            SELECT
                DATE_FORMAT(invoice_date, '%Y-%m') AS month,
                COALESCE(SUM(grand_total), 0.00) AS revenue
            FROM invoices
            WHERE status = 'ACTIVE' AND DATE(invoice_date) >= %s
            GROUP BY DATE_FORMAT(invoice_date, '%Y-%m')
            ORDER BY month ASC
            """,
            (six_months_ago,),
        )
        monthly_sales = cur.fetchall()

        cur.execute(
            """
            SELECT
                it.product_name_snapshot AS product_name,
                SUM(it.quantity) AS quantity_sold,
                SUM(it.line_total) AS total_sales
            FROM invoice_items it
            INNER JOIN invoices i ON i.invoice_id = it.invoice_id
            WHERE i.status = 'ACTIVE'
            GROUP BY it.product_name_snapshot
            ORDER BY quantity_sold DESC, total_sales DESC
            LIMIT 5
            """
        )
        best_sellers = cur.fetchall()

    return {
        "total_sales": Decimal(str(inv_totals.get("total_sales", "0.00"))),
        "cash_collected": Decimal(str(pay_totals.get("cash_collected", "0.00"))),
        "outstanding_balance": Decimal(str(inv_totals.get("outstanding_balance", "0.00"))),
        "today_sales": Decimal(str(today_totals.get("today_sales", "0.00"))),
        "today_invoices": int(today_totals.get("today_invoices", 0)),
        "total_products": total_products,
        "total_customers": total_customers,
        "invoice_count": int(inv_totals.get("invoice_count", 0)),
        "low_stock_items": low_stock_items,
        "recent_invoices": recent_invoices,
        "monthly_sales": monthly_sales,
        "best_sellers": best_sellers,
    }


def export_dataframe_to_csv(df: pd.DataFrame, suggested_name: str, target_path: Optional[Path] = None) -> Path:
    """Export a Pandas DataFrame to CSV without silently overwriting existing files."""
    if target_path is not None:
        final_path = ensure_unique_path(Path(target_path))
    else:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        fname = f"{sanitize_filename(suggested_name)}.csv"
        final_path = ensure_unique_path(REPORTS_DIR / fname)
    df.to_csv(final_path, index=False, encoding="utf-8-sig")
    return final_path
