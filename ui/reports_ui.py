"""Sales reports & Matplotlib analytics UI powered by Pandas DataFrames."""

from __future__ import annotations

import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Dict, Optional

import pandas as pd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from database.db_connection import DatabaseError
from modules.reports import export_dataframe_to_csv, generate_sales_report, get_period_dates
from ui.theme import COLORS, FONTS, Card, StatCard, create_treeview
from utils.helpers import REPORTS_DIR, format_currency, open_file_with_default_app
from utils.validators import ValidationError, parse_date_string


class ReportsFrame(tk.Frame):
    """Analytics screen with Pandas tables, Matplotlib charts, and CSV export."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._report: Optional[Dict[str, Any]] = None
        self._period_var = tk.StringVar(value="Monthly")
        self._start_var = tk.StringVar(value=date.today().replace(day=1).isoformat())
        self._end_var = tk.StringVar(value=date.today().isoformat())
        self._range_lbl_var = tk.StringVar(value="")
        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="Export CSV", style="Primary.TButton", command=self._export_csv).pack(side="left", padx=4)
        ttk.Button(container, text="Refresh", style="Secondary.TButton", command=self.refresh).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        # Filter bar
        bar = Card(self, padding=10)
        bar.pack(fill="x", pady=(0, 10))
        tk.Label(bar.body, text="Period:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        pcb = ttk.Combobox(bar.body, textvariable=self._period_var, values=["Daily", "Weekly", "Monthly", "All Time", "Custom"], state="readonly", width=13)
        pcb.pack(side="left", padx=(0, 10))
        pcb.bind("<<ComboboxSelected>>", lambda _e: self._on_period_change())

        tk.Label(bar.body, text="Start:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 3))
        self.start_entry = ttk.Entry(bar.body, textvariable=self._start_var, width=12)
        self.start_entry.pack(side="left", padx=(0, 8))
        tk.Label(bar.body, text="End:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 3))
        self.end_entry = ttk.Entry(bar.body, textvariable=self._end_var, width=12)
        self.end_entry.pack(side="left", padx=(0, 10))
        ttk.Button(bar.body, text="Generate Report", style="Navy.TButton", command=self.refresh).pack(side="left")

        tk.Label(bar.body, textvariable=self._range_lbl_var, bg=COLORS["surface"], fg=COLORS["text_muted"], font=FONTS["small"]).pack(side="right")

        # KPI Cards row (separating Revenue, Cash Collected, Outstanding Balance)
        kpi_row = tk.Frame(self, bg=COLORS["bg"])
        kpi_row.pack(fill="x", pady=(0, 10))
        for i in range(6):
            kpi_row.grid_columnconfigure(i, weight=1, uniform="rkpi")

        self.c_rev = StatCard(kpi_row, "Total Revenue", "₹0.00", "Billed active sales", COLORS["navy"])
        self.c_rev.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        self.c_cash = StatCard(kpi_row, "Cash Collected", "₹0.00", "Actual receipts only", COLORS["success"])
        self.c_cash.grid(row=0, column=1, sticky="nsew", padx=3)
        self.c_out = StatCard(kpi_row, "Outstanding", "₹0.00", "Unpaid invoice dues", COLORS["danger"])
        self.c_out.grid(row=0, column=2, sticky="nsew", padx=3)
        self.c_tx = StatCard(kpi_row, "Transactions", "0", "Active invoices", COLORS["blue"])
        self.c_tx.grid(row=0, column=3, sticky="nsew", padx=3)
        self.c_avg = StatCard(kpi_row, "Avg Invoice", "₹0.00", "Revenue / tx", COLORS["info"])
        self.c_avg.grid(row=0, column=4, sticky="nsew", padx=3)
        self.c_tax = StatCard(kpi_row, "Total GST", "₹0.00", "Discounts: ₹0.00", COLORS["warning"])
        self.c_tax.grid(row=0, column=5, sticky="nsew", padx=(5, 0))

        # Main tabbed notebook (Charts + Data Tables)
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True)

        # Tab 1: Charts grid (4 Matplotlib charts embedded via FigureCanvasTkAgg)
        charts_tab = tk.Frame(self.nb, bg=COLORS["surface"])
        self.nb.add(charts_tab, text="Visual Charts")
        self.charts_fig = Figure(figsize=(10.5, 5.4), dpi=92, facecolor="#FFFFFF")
        self.ax_monthly = self.charts_fig.add_subplot(221)
        self.ax_best = self.charts_fig.add_subplot(222)
        self.ax_cat = self.charts_fig.add_subplot(223)
        self.ax_pay = self.charts_fig.add_subplot(224)
        self.charts_canvas = FigureCanvasTkAgg(self.charts_fig, master=charts_tab)
        self.charts_canvas.get_tk_widget().pack(fill="both", expand=True, padx=6, pady=6)

        # Tab 2: Product-wise Sales
        t_prod = tk.Frame(self.nb, bg=COLORS["bg"])
        self.nb.add(t_prod, text="Product-wise Sales")
        w_p, self.prod_tree = create_treeview(
            t_prod,
            columns=[
                ("code", "Product Code", 105, "w"),
                ("name", "Product Name", 230, "w"),
                ("cat", "Category", 125, "w"),
                ("qty", "Units Sold", 85, "e"),
                ("taxable", "Taxable Sales", 115, "e"),
                ("tax", "GST", 95, "e"),
                ("total", "Total Sales", 120, "e"),
            ],
            height=14,
        )
        w_p.pack(fill="both", expand=True, padx=6, pady=6)

        # Tab 3: Category-wise Sales
        t_cat = tk.Frame(self.nb, bg=COLORS["bg"])
        self.nb.add(t_cat, text="Category Sales")
        w_c, self.cat_tree = create_treeview(
            t_cat,
            columns=[
                ("cat", "Category", 220, "w"),
                ("qty", "Units Sold", 120, "e"),
                ("total", "Total Sales", 150, "e"),
            ],
            height=14,
        )
        w_c.pack(fill="both", expand=True, padx=6, pady=6)

        # Tab 4: Low-Stock Report
        t_low = tk.Frame(self.nb, bg=COLORS["bg"])
        self.nb.add(t_low, text="Low-Stock Report")
        w_l, self.low_tree = create_treeview(
            t_low,
            columns=[
                ("code", "Code", 105, "w"),
                ("name", "Product", 240, "w"),
                ("cat", "Category", 130, "w"),
                ("qty", "Available", 85, "e"),
                ("min", "Min Threshold", 100, "e"),
                ("price", "Selling Price", 110, "e"),
            ],
            height=14,
        )
        w_l.pack(fill="both", expand=True, padx=6, pady=6)

        # Tab 5: Collected Payments Ledger
        t_pay = tk.Frame(self.nb, bg=COLORS["bg"])
        self.nb.add(t_pay, text="Payments Collected")
        w_py, self.pay_tree = create_treeview(
            t_pay,
            columns=[
                ("rcp", "Receipt #", 130, "w"),
                ("inv", "Invoice #", 130, "w"),
                ("cust", "Customer", 180, "w"),
                ("date", "Payment Date", 140, "w"),
                ("method", "Method", 110, "center"),
                ("amt", "Amount Received", 125, "e"),
            ],
            height=14,
        )
        w_py.pack(fill="both", expand=True, padx=6, pady=6)

    def _on_period_change(self) -> None:
        period = self._period_var.get()
        if period != "Custom":
            s, e = get_period_dates(period)
            self._start_var.set(s.isoformat())
            self._end_var.set(e.isoformat())
            self.refresh()

    def show_disconnected(self) -> None:
        self._report = None
        self._range_lbl_var.set("MySQL not connected")
        self._draw_empty_charts("Connect MySQL to generate sales analytics")

    def refresh(self) -> None:
        if not self.app.db_ready:
            self.show_disconnected()
            return
        try:
            period = self._period_var.get()
            if period == "Custom":
                s_date = parse_date_string(self._start_var.get(), "Start date")
                e_date = parse_date_string(self._end_var.get(), "End date")
                s_date, e_date = get_period_dates("custom", s_date, e_date)
            else:
                s_date, e_date = get_period_dates(period)
                self._start_var.set(s_date.isoformat())
                self._end_var.set(e_date.isoformat())
            report = generate_sales_report(s_date, e_date)
        except ValidationError as exc:
            messagebox.showwarning("Invalid Date Range", str(exc), parent=self)
            return
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return

        self._report = report
        self._range_lbl_var.set(f"{s_date.isoformat()} to {e_date.isoformat()}")
        self._populate_metrics(report["metrics"])
        self._populate_tables(report)
        self._draw_charts(report)

    def _populate_metrics(self, m: Dict[str, Any]) -> None:
        self.c_rev.update_metric(format_currency(m["total_revenue"]), "Active billed invoices")
        self.c_cash.update_metric(format_currency(m["cash_collected"]), "Collected receipts only")
        self.c_out.update_metric(format_currency(m["outstanding_balance"]), "Unpaid balance due")
        self.c_tx.update_metric(str(m["transaction_count"]), "Active transactions")
        self.c_avg.update_metric(format_currency(m["average_invoice_value"]), "Average invoice value")
        self.c_tax.update_metric(format_currency(m["total_tax"]), f"Discounts: {format_currency(m['total_discount'])}")

    def _populate_tables(self, report: Dict[str, Any]) -> None:
        # Products
        for r in self.prod_tree.get_children():
            self.prod_tree.delete(r)
        for idx, row in report["product_sales_df"].iterrows():
            self.prod_tree.insert(
                "", "end",
                values=(
                    row["product_code"], row["product_name"], row["category"],
                    int(row["quantity_sold"]),
                    format_currency(row["taxable_sales"]),
                    format_currency(row["tax_collected"]),
                    format_currency(row["total_sales"]),
                ),
                tags=("odd" if idx % 2 == 0 else "even",),
            )

        # Categories
        for r in self.cat_tree.get_children():
            self.cat_tree.delete(r)
        for idx, row in report["category_sales_df"].iterrows():
            self.cat_tree.insert(
                "", "end",
                values=(row["category"], int(row["quantity_sold"]), format_currency(row["total_sales"])),
                tags=("odd" if idx % 2 == 0 else "even",),
            )

        # Low stock
        for r in self.low_tree.get_children():
            self.low_tree.delete(r)
        for idx, row in report["low_stock_df"].iterrows():
            tag = "out_of_stock" if int(row["quantity"]) == 0 else "low_stock"
            self.low_tree.insert(
                "", "end",
                values=(
                    row["product_code"], row["product_name"], row["category"],
                    int(row["quantity"]), int(row["min_stock_threshold"]),
                    format_currency(row["selling_price"]),
                ),
                tags=(tag,),
            )

        # Payments ledger
        for r in self.pay_tree.get_children():
            self.pay_tree.delete(r)
        for idx, row in report["payments_df"].iterrows():
            self.pay_tree.insert(
                "", "end",
                values=(
                    row["receipt_number"], row["invoice_number"], row["customer_name"],
                    str(row["payment_date"])[:19], row["payment_method"],
                    format_currency(row["amount_received"]),
                ),
                tags=("odd" if idx % 2 == 0 else "even",),
            )

    def _draw_charts(self, report: Dict[str, Any]) -> None:
        # 1. Monthly revenue line chart
        self.ax_monthly.clear()
        mdf = report["monthly_sales_df"]
        if not mdf.empty:
            self.ax_monthly.plot(mdf["month"], mdf["revenue"], marker="o", color=COLORS["blue"], linewidth=2.2)
            self.ax_monthly.fill_between(mdf["month"], mdf["revenue"], color=COLORS["blue"], alpha=0.09)
            self.ax_monthly.tick_params(axis="x", labelsize=8, rotation=20)
            self.ax_monthly.grid(axis="y", linestyle="--", alpha=0.35)
        else:
            self.ax_monthly.text(0.5, 0.5, "No revenue data", ha="center", va="center", color=COLORS["text_muted"])
        self.ax_monthly.set_title("Monthly Revenue (Rs.)", fontsize=9.5, fontweight="bold", color=COLORS["navy"])

        # 2. Best-selling products bar chart
        self.ax_best.clear()
        bdf = report["best_sellers_df"].head(6)
        if not bdf.empty:
            names = [n[:16] for n in bdf["product_name"]][::-1]
            qtys = list(bdf["quantity_sold"])[::-1]
            self.ax_best.barh(names, qtys, color=COLORS["navy"], height=0.6)
            self.ax_best.grid(axis="x", linestyle="--", alpha=0.35)
        else:
            self.ax_best.text(0.5, 0.5, "No product sales", ha="center", va="center", color=COLORS["text_muted"])
        self.ax_best.set_title("Best-Selling Products (Units)", fontsize=9.5, fontweight="bold", color=COLORS["navy"])

        # 3. Category-wise sales bar chart
        self.ax_cat.clear()
        cdf = report["category_sales_df"]
        if not cdf.empty:
            self.ax_cat.bar(cdf["category"], cdf["total_sales"], color="#0284C7", width=0.58)
            self.ax_cat.tick_params(axis="x", labelsize=8, rotation=20)
            self.ax_cat.grid(axis="y", linestyle="--", alpha=0.35)
        else:
            self.ax_cat.text(0.5, 0.5, "No category data", ha="center", va="center", color=COLORS["text_muted"])
        self.ax_cat.set_title("Category-wise Sales (Rs.)", fontsize=9.5, fontweight="bold", color=COLORS["navy"])

        # 4. Payment-method pie chart (actual collected cash!)
        self.ax_pay.clear()
        pdf = report["payment_method_df"]
        if not pdf.empty and pdf["amount_collected"].sum() > 0:
            palette = [COLORS["navy"], COLORS["blue"], "#0EA5E9", "#15803D"]
            self.ax_pay.pie(
                pdf["amount_collected"],
                labels=pdf["payment_method"],
                autopct="%1.1f%%",
                startangle=140,
                colors=palette[: len(pdf)],
                textprops={"fontsize": 8},
            )
        else:
            self.ax_pay.text(0.5, 0.5, "No collected payments", ha="center", va="center", color=COLORS["text_muted"])
        self.ax_pay.set_title("Payment Methods (Collected Cash)", fontsize=9.5, fontweight="bold", color=COLORS["navy"])

        for ax in (self.ax_monthly, self.ax_best, self.ax_cat):
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.tick_params(labelsize=8)

        self.charts_fig.tight_layout(pad=1.8)
        self.charts_canvas.draw_idle()

    def _draw_empty_charts(self, message: str) -> None:
        for ax in (self.ax_monthly, self.ax_best, self.ax_cat, self.ax_pay):
            ax.clear()
            ax.text(0.5, 0.5, message, ha="center", va="center", color=COLORS["text_muted"], fontsize=8.5)
            ax.set_xticks([])
            ax.set_yticks([])
        self.charts_canvas.draw_idle()

    def _export_csv(self) -> None:
        if not self._report:
            messagebox.showinfo("No Report", "Generate a report first before exporting.", parent=self)
            return
        tab_idx = self.nb.index(self.nb.select())
        mapping = {
            0: ("invoices_df", f"sales_invoices_{self._start_var.get()}_to_{self._end_var.get()}"),
            1: ("product_sales_df", f"product_sales_{self._start_var.get()}_to_{self._end_var.get()}"),
            2: ("category_sales_df", f"category_sales_{self._start_var.get()}_to_{self._end_var.get()}"),
            3: ("low_stock_df", f"low_stock_report_{date.today().isoformat()}"),
            4: ("payments_df", f"payments_collected_{self._start_var.get()}_to_{self._end_var.get()}"),
        }
        key, suggested = mapping.get(tab_idx, ("invoices_df", "smartbill_report"))
        df: pd.DataFrame = self._report[key]
        if df.empty:
            messagebox.showinfo("Empty Table", "There are no rows to export for the selected period/tab.", parent=self)
            return

        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        chosen = filedialog.asksaveasfilename(
            title="Export Report to CSV",
            initialdir=str(REPORTS_DIR),
            initialfile=f"{suggested}.csv",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            parent=self,
        )
        if not chosen:
            return
        try:
            saved_path = export_dataframe_to_csv(df, suggested, target_path=Path(chosen))
            if messagebox.askyesno("CSV Exported", f"Report exported to:\n{saved_path}\n\nOpen file now?", parent=self):
                open_file_with_default_app(saved_path)
        except Exception as exc:
            messagebox.showerror("Export Error", f"Failed to export CSV:\n{exc}", parent=self)
