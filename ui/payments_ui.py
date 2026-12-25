"""Payments ledger & outstanding receivables management page."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from database.db_connection import DatabaseError, db_cursor
from ui.theme import COLORS, Card, StatCard, create_treeview
from utils.helpers import format_currency, format_datetime


class PaymentsFrame(tk.Frame):
    """Unified view of collected payments, refunds, and outstanding invoice receivables."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="Record Payment (History)", style="Primary.TButton", command=lambda: self.app.navigate("history")).pack(side="left", padx=4)
        ttk.Button(container, text="Refresh", style="Secondary.TButton", command=self.refresh).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        kpis = tk.Frame(self, bg=COLORS["bg"])
        kpis.pack(fill="x", pady=(0, 10))
        for i in range(4):
            kpis.grid_columnconfigure(i, weight=1, uniform="pk")
        self.c_collected = StatCard(kpis, "Total Collected", "₹0.00", "Valid receipts", COLORS["success"])
        self.c_collected.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.c_outstanding = StatCard(kpis, "Outstanding Receivables", "₹0.00", "Unpaid invoice balances", COLORS["danger"])
        self.c_outstanding.grid(row=0, column=1, sticky="nsew", padx=3)
        self.c_pending_cnt = StatCard(kpis, "Pending Invoices", "0", "Awaiting payment", COLORS["warning"])
        self.c_pending_cnt.grid(row=0, column=2, sticky="nsew", padx=3)
        self.c_receipts = StatCard(kpis, "Total Receipts", "0", "Payment transactions", COLORS["navy"])
        self.c_receipts.grid(row=0, column=3, sticky="nsew", padx=(6, 0))

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True)

        t1 = tk.Frame(nb, bg=COLORS["bg"])
        nb.add(t1, text="Payment Receipts Ledger")
        w1, self.pay_tree = create_treeview(
            t1,
            columns=[
                ("rcp", "Receipt #", 130, "w"),
                ("inv", "Invoice #", 130, "w"),
                ("cust", "Customer", 180, "w"),
                ("date", "Date", 145, "w"),
                ("method", "Method", 110, "center"),
                ("amt", "Amount", 115, "e"),
                ("note", "Reference / Note", 200, "w"),
                ("status", "Status", 80, "center"),
            ],
            height=14,
        )
        w1.pack(fill="both", expand=True, padx=6, pady=6)

        t2 = tk.Frame(nb, bg=COLORS["bg"])
        nb.add(t2, text="Outstanding Invoices")
        w2, self.due_tree = create_treeview(
            t2,
            columns=[
                ("inv", "Invoice #", 135, "w"),
                ("cust", "Customer", 200, "w"),
                ("date", "Invoice Date", 145, "w"),
                ("total", "Grand Total", 115, "e"),
                ("paid", "Paid", 115, "e"),
                ("due", "Balance Due", 120, "e"),
                ("status", "Payment Status", 115, "center"),
            ],
            height=14,
        )
        w2.pack(fill="both", expand=True, padx=6, pady=6)

    def show_disconnected(self) -> None:
        self.c_collected.update_metric("—", "MySQL disconnected")
        self.c_outstanding.update_metric("—", "")
        self.c_pending_cnt.update_metric("—", "")
        self.c_receipts.update_metric("—", "")

    def refresh(self) -> None:
        if not self.app.db_ready:
            self.show_disconnected()
            return
        try:
            with db_cursor(dictionary=True) as cur:
                cur.execute(
                    """
                    SELECT p.*, i.invoice_number, i.customer_name
                    FROM payments p
                    INNER JOIN invoices i ON i.invoice_id = p.invoice_id
                    ORDER BY p.payment_date DESC, p.payment_id DESC
                    LIMIT 250
                    """
                )
                payments = cur.fetchall()
                cur.execute(
                    """
                    SELECT invoice_number, customer_name, invoice_date, grand_total, amount_paid, balance_due, payment_status
                    FROM invoices
                    WHERE status = 'ACTIVE' AND balance_due > 0
                    ORDER BY invoice_date DESC
                    """
                )
                dues = cur.fetchall()
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return

        valid_payments = [p for p in payments if not p.get("is_voided")]
        collected = sum(float(p["amount_received"]) for p in valid_payments)
        outstanding = sum(float(d["balance_due"]) for d in dues)

        self.c_collected.update_metric(format_currency(collected), "Actual receipts received")
        self.c_outstanding.update_metric(format_currency(outstanding), "Unpaid balances")
        self.c_pending_cnt.update_metric(str(len(dues)), "Pending / Partially Paid")
        self.c_receipts.update_metric(str(len(valid_payments)), "Active receipts")

        for r in self.pay_tree.get_children():
            self.pay_tree.delete(r)
        for idx, p in enumerate(payments):
            tag = "voided" if p.get("is_voided") else ("odd" if idx % 2 == 0 else "even")
            self.pay_tree.insert(
                "", "end",
                values=(
                    p["receipt_number"], p["invoice_number"], p["customer_name"],
                    format_datetime(p["payment_date"]), p["payment_method"],
                    format_currency(p["amount_received"]), p.get("reference_note") or "-",
                    "VOIDED" if p.get("is_voided") else "Valid",
                ),
                tags=(tag,),
            )

        for r in self.due_tree.get_children():
            self.due_tree.delete(r)
        for idx, d in enumerate(dues):
            tag = "pending" if d["payment_status"] == "Pending" else "partial"
            self.due_tree.insert(
                "", "end",
                values=(
                    d["invoice_number"], d["customer_name"], format_datetime(d["invoice_date"]),
                    format_currency(d["grand_total"]), format_currency(d["amount_paid"]),
                    format_currency(d["balance_due"]), d["payment_status"],
                ),
                tags=(tag,),
            )
