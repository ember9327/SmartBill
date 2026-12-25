"""Live business dashboard view for SmartBill."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any, Dict

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from database.db_connection import DatabaseError
from modules.reports import get_dashboard_summary
from ui.theme import COLORS, FONTS, Card, StatCard, create_treeview
from utils.helpers import format_currency, format_date


class DashboardFrame(tk.Frame):
    """Dashboard displaying live KPIs, charts, low-stock alerts, and recent invoices."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(
            container, text="+ New Invoice", style="Primary.TButton",
            command=lambda: self.app.navigate("invoice"),
        ).pack(side="left", padx=4)
        ttk.Button(
            container, text="Refresh", style="Secondary.TButton",
            command=self.refresh,
        ).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        # Scrollable canvas wrapper for smaller laptop heights
        canvas = tk.Canvas(self, bg=COLORS["bg"], highlightthickness=0)
        vsb = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        self.inner = tk.Frame(canvas, bg=COLORS["bg"])

        self.inner.bind(
            "<Configure>",
            lambda _e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        self._win_id = canvas.create_window((0, 0), window=self.inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(self._win_id, width=e.width))
        canvas.configure(yscrollcommand=vsb.set)

        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # Row 1: Primary KPI cards
        kpi_row = tk.Frame(self.inner, bg=COLORS["bg"])
        kpi_row.pack(fill="x", pady=(0, 12))
        for i in range(5):
            kpi_row.grid_columnconfigure(i, weight=1, uniform="kpi")

        self.card_total_sales = StatCard(kpi_row, "Total Sales (Billed)", "₹0.00", "Active invoices", COLORS["navy"])
        self.card_total_sales.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        self.card_today_sales = StatCard(kpi_row, "Today's Sales", "₹0.00", "0 invoices today", COLORS["blue"])
        self.card_today_sales.grid(row=0, column=1, sticky="nsew", padx=4)

        self.card_collected = StatCard(kpi_row, "Cash Collected", "₹0.00", "Pending: ₹0.00", COLORS["success"])
        self.card_collected.grid(row=0, column=2, sticky="nsew", padx=4)

        self.card_products = StatCard(kpi_row, "Total Products", "0", "0 low stock", COLORS["warning"])
        self.card_products.grid(row=0, column=3, sticky="nsew", padx=4)

        self.card_customers = StatCard(kpi_row, "Customers & Invoices", "0", "0 invoices", COLORS["info"])
        self.card_customers.grid(row=0, column=4, sticky="nsew", padx=(8, 0))

        # Row 2: Charts (Monthly sales + Best-selling products)
        charts_row = tk.Frame(self.inner, bg=COLORS["bg"])
        charts_row.pack(fill="x", pady=(0, 12))
        charts_row.grid_columnconfigure(0, weight=3)
        charts_row.grid_columnconfigure(1, weight=2)

        monthly_card = Card(charts_row, padding=12)
        monthly_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        tk.Label(
            monthly_card.body, text="Monthly Sales Trend (Last 6 Months)",
            bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"], anchor="w",
        ).pack(fill="x", pady=(0, 6))
        self.monthly_fig = Figure(figsize=(5.5, 2.7), dpi=96, facecolor="#FFFFFF")
        self.monthly_ax = self.monthly_fig.add_subplot(111)
        self.monthly_canvas = FigureCanvasTkAgg(self.monthly_fig, master=monthly_card.body)
        self.monthly_canvas.get_tk_widget().pack(fill="both", expand=True)

        best_card = Card(charts_row, padding=12)
        best_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        tk.Label(
            best_card.body, text="Best-Selling Products",
            bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"], anchor="w",
        ).pack(fill="x", pady=(0, 6))
        self.best_fig = Figure(figsize=(4.2, 2.7), dpi=96, facecolor="#FFFFFF")
        self.best_ax = self.best_fig.add_subplot(111)
        self.best_canvas = FigureCanvasTkAgg(self.best_fig, master=best_card.body)
        self.best_canvas.get_tk_widget().pack(fill="both", expand=True)

        # Row 3: Recent Invoices + Low Stock Alerts
        tables_row = tk.Frame(self.inner, bg=COLORS["bg"])
        tables_row.pack(fill="both", expand=True, pady=(0, 8))
        tables_row.grid_columnconfigure(0, weight=3)
        tables_row.grid_columnconfigure(1, weight=2)

        recent_card = Card(tables_row, padding=12)
        recent_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        hdr1 = tk.Frame(recent_card.body, bg=COLORS["surface"])
        hdr1.pack(fill="x", pady=(0, 8))
        tk.Label(hdr1, text="Recent Invoices", bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"]).pack(side="left")
        ttk.Button(hdr1, text="View All", style="Secondary.TButton", command=lambda: self.app.navigate("history")).pack(side="right")

        wrap_inv, self.recent_tree = create_treeview(
            recent_card.body,
            columns=[
                ("number", "Invoice #", 125, "w"),
                ("date", "Date", 95, "w"),
                ("customer", "Customer", 160, "w"),
                ("total", "Total", 105, "e"),
                ("status", "Payment", 100, "center"),
            ],
            height=7,
        )
        wrap_inv.pack(fill="both", expand=True)

        low_card = Card(tables_row, padding=12)
        low_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        hdr2 = tk.Frame(low_card.body, bg=COLORS["surface"])
        hdr2.pack(fill="x", pady=(0, 8))
        tk.Label(hdr2, text="Low-Stock Alerts", bg=COLORS["surface"], fg=COLORS["danger"], font=FONTS["subtitle"]).pack(side="left")
        ttk.Button(hdr2, text="Open Inventory", style="Secondary.TButton", command=lambda: self.app.navigate("inventory")).pack(side="right")

        wrap_low, self.low_tree = create_treeview(
            low_card.body,
            columns=[
                ("code", "Code", 80, "w"),
                ("name", "Product", 155, "w"),
                ("qty", "Stock", 60, "e"),
                ("min", "Min", 55, "e"),
            ],
            height=7,
        )
        wrap_low.pack(fill="both", expand=True)

        self._render_empty_charts("Connect MySQL to load live data")

    def show_disconnected(self) -> None:
        self.card_total_sales.update_metric("—", "MySQL not connected")
        self.card_today_sales.update_metric("—", "Configure database")
        self.card_collected.update_metric("—", "Pending: —")
        self.card_products.update_metric("—", "—")
        self.card_customers.update_metric("—", "—")
        for row in self.recent_tree.get_children():
            self.recent_tree.delete(row)
        for row in self.low_tree.get_children():
            self.low_tree.delete(row)
        self._render_empty_charts("Connect MySQL to load live sales charts")

    def refresh(self) -> None:
        if not self.app.db_ready:
            self.show_disconnected()
            return
        try:
            data = get_dashboard_summary()
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return
        self._populate(data)

    def _populate(self, data: Dict[str, Any]) -> None:
        self.card_total_sales.update_metric(
            format_currency(data["total_sales"]),
            f"{data['invoice_count']} active invoice(s)",
        )
        self.card_today_sales.update_metric(
            format_currency(data["today_sales"]),
            f"{data['today_invoices']} invoice(s) today",
        )
        self.card_collected.update_metric(
            format_currency(data["cash_collected"]),
            f"Outstanding: {format_currency(data['outstanding_balance'])}",
        )
        low_count = len(data["low_stock_items"])
        self.card_products.update_metric(
            str(data["total_products"]),
            f"{low_count} low-stock alert(s)" if low_count else "Stock levels healthy",
        )
        self.card_customers.update_metric(
            str(data["total_customers"]),
            f"{data['invoice_count']} total invoices",
        )

        # Recent invoices
        for row in self.recent_tree.get_children():
            self.recent_tree.delete(row)
        for idx, inv in enumerate(data["recent_invoices"]):
            if inv["status"] == "VOIDED":
                tag = "voided"
                status_text = "VOIDED"
            else:
                status_text = inv["payment_status"]
                tag = {"Paid": "paid", "Pending": "pending", "Partially Paid": "partial"}.get(
                    status_text, "odd" if idx % 2 == 0 else "even"
                )
            self.recent_tree.insert(
                "", "end",
                values=(
                    inv["invoice_number"],
                    format_date(inv["invoice_date"]),
                    inv["customer_name"],
                    format_currency(inv["grand_total"]),
                    status_text,
                ),
                tags=(tag,),
            )

        # Low-stock table
        for row in self.low_tree.get_children():
            self.low_tree.delete(row)
        for item in data["low_stock_items"]:
            tag = "out_of_stock" if int(item["quantity"]) == 0 else "low_stock"
            self.low_tree.insert(
                "", "end",
                values=(
                    item["product_code"],
                    item["product_name"],
                    item["quantity"],
                    item["min_stock_threshold"],
                ),
                tags=(tag,),
            )

        # Monthly sales chart
        self.monthly_ax.clear()
        monthly = data["monthly_sales"]
        if monthly:
            labels = [m["month"] for m in monthly]
            values = [float(m["revenue"]) for m in monthly]
            self.monthly_ax.plot(labels, values, marker="o", color=COLORS["blue"], linewidth=2.2, markersize=6)
            self.monthly_ax.fill_between(labels, values, color=COLORS["blue"], alpha=0.08)
            self.monthly_ax.set_ylabel("Revenue (Rs.)", fontsize=8, color=COLORS["text_muted"])
            self.monthly_ax.tick_params(axis="x", labelsize=8, rotation=20)
            self.monthly_ax.tick_params(axis="y", labelsize=8)
            self.monthly_ax.grid(axis="y", linestyle="--", alpha=0.35)
            self.monthly_ax.spines["top"].set_visible(False)
            self.monthly_ax.spines["right"].set_visible(False)
        else:
            self.monthly_ax.text(0.5, 0.5, "No sales recorded yet", ha="center", va="center", color=COLORS["text_muted"], fontsize=9)
            self.monthly_ax.set_xticks([])
            self.monthly_ax.set_yticks([])
        self.monthly_fig.tight_layout(pad=1.2)
        self.monthly_canvas.draw_idle()

        # Best-selling products chart
        self.best_ax.clear()
        best = data["best_sellers"]
        if best:
            names = [b["product_name"][:18] for b in reversed(best)]
            qtys = [int(b["quantity_sold"]) for b in reversed(best)]
            self.best_ax.barh(names, qtys, color=COLORS["navy"], height=0.58)
            self.best_ax.set_xlabel("Units Sold", fontsize=8, color=COLORS["text_muted"])
            self.best_ax.tick_params(axis="both", labelsize=8)
            self.best_ax.grid(axis="x", linestyle="--", alpha=0.35)
            self.best_ax.spines["top"].set_visible(False)
            self.best_ax.spines["right"].set_visible(False)
        else:
            self.best_ax.text(0.5, 0.5, "No product sales yet", ha="center", va="center", color=COLORS["text_muted"], fontsize=9)
            self.best_ax.set_xticks([])
            self.best_ax.set_yticks([])
        self.best_fig.tight_layout(pad=1.2)
        self.best_canvas.draw_idle()

    def _render_empty_charts(self, message: str) -> None:
        for ax, canvas in ((self.monthly_ax, self.monthly_canvas), (self.best_ax, self.best_canvas)):
            ax.clear()
            ax.text(0.5, 0.5, message, ha="center", va="center", color=COLORS["text_muted"], fontsize=9)
            ax.set_xticks([])
            ax.set_yticks([])
            for sp in ("top", "right", "bottom", "left"):
                ax.spines[sp].set_color(COLORS["border"])
            canvas.draw_idle()
