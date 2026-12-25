"""GST Summary Reports for accountant review (NOT auto-filed GST returns)."""

from __future__ import annotations

import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Dict, Optional

from database.db_connection import DatabaseError
from services.export_service import export_excel_workbook
from services.gst_report_service import generate_gst_summary_report
from ui.theme import COLORS, FONTS, Card, StatCard, create_treeview
from utils.helpers import REPORTS_DIR, format_currency, open_file_with_default_app
from utils.validators import ValidationError, parse_date_string


class GSTReportsFrame(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._report: Optional[Dict[str, Any]] = None
        self._start_var = tk.StringVar(value=date.today().replace(day=1).isoformat())
        self._end_var = tk.StringVar(value=date.today().isoformat())
        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="Export Excel (.xlsx)", style="Primary.TButton", command=self._export_xlsx).pack(side="left", padx=4)
        ttk.Button(container, text="Refresh", style="Secondary.TButton", command=self.refresh).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        banner = Card(self, padding=9, bg=COLORS["info_bg"])
        banner.pack(fill="x", pady=(0, 8))
        tk.Label(
            banner.body,
            text="Accountant Review Summary — These figures summarize your issued SmartBill documents. They are NOT automatically filed GST returns.",
            bg=COLORS["info_bg"], fg=COLORS["info"], font=FONTS["small_bold"], anchor="w",
        ).pack(fill="x")

        bar = Card(self, padding=9)
        bar.pack(fill="x", pady=(0, 10))
        tk.Label(bar.body, text="From (YYYY-MM-DD):", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        ttk.Entry(bar.body, textvariable=self._start_var, width=13).pack(side="left", padx=(0, 10))
        tk.Label(bar.body, text="To (YYYY-MM-DD):", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        ttk.Entry(bar.body, textvariable=self._end_var, width=13).pack(side="left", padx=(0, 10))
        ttk.Button(bar.body, text="Generate GST Summary", style="Navy.TButton", command=self.refresh).pack(side="left")

        kpis = tk.Frame(self, bg=COLORS["bg"])
        kpis.pack(fill="x", pady=(0, 10))
        for i in range(5):
            kpis.grid_columnconfigure(i, weight=1, uniform="gk")
        self.c_taxable = StatCard(kpis, "Taxable Sales", "₹0.00", "Exempt: ₹0.00", COLORS["navy"])
        self.c_taxable.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        self.c_cgst = StatCard(kpis, "CGST Collected", "₹0.00", "Intra-state half", COLORS["blue"])
        self.c_cgst.grid(row=0, column=1, sticky="nsew", padx=3)
        self.c_sgst = StatCard(kpis, "SGST Collected", "₹0.00", "Intra-state half", COLORS["blue"])
        self.c_sgst.grid(row=0, column=2, sticky="nsew", padx=3)
        self.c_igst = StatCard(kpis, "IGST Collected", "₹0.00", "Inter-state supply", COLORS["info"])
        self.c_igst.grid(row=0, column=3, sticky="nsew", padx=3)
        self.c_notes = StatCard(kpis, "B2B / B2C Invoices", "0 / 0", "CN/DN tracked", COLORS["warning"])
        self.c_notes.grid(row=0, column=4, sticky="nsew", padx=(5, 0))

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True)

        t1 = tk.Frame(nb, bg=COLORS["bg"])
        nb.add(t1, text="Sales by GST Rate")
        w1, self.rate_tree = create_treeview(
            t1,
            columns=[("rate", "GST %", 85, "e"), ("exempt", "Exempt", 75, "center"), ("taxable", "Taxable Value", 130, "e"), ("cgst", "CGST", 110, "e"), ("sgst", "SGST", 110, "e"), ("igst", "IGST", 110, "e"), ("cess", "Cess", 90, "e"), ("total", "Total Value", 130, "e")],
            height=13,
        )
        w1.pack(fill="both", expand=True, padx=6, pady=6)

        t2 = tk.Frame(nb, bg=COLORS["bg"])
        nb.add(t2, text="HSN/SAC Summary")
        w2, self.hsn_tree = create_treeview(
            t2,
            columns=[("hsn", "HSN/SAC", 120, "w"), ("taxable", "Taxable Value", 130, "e"), ("cgst", "CGST", 110, "e"), ("sgst", "SGST", 110, "e"), ("igst", "IGST", 110, "e"), ("cess", "Cess", 90, "e"), ("total", "Total Value", 130, "e")],
            height=13,
        )
        w2.pack(fill="both", expand=True, padx=6, pady=6)

        t3 = tk.Frame(nb, bg=COLORS["bg"])
        nb.add(t3, text="All GST Documents")
        w3, self.inv_tree = create_treeview(
            t3,
            columns=[("num", "Doc #", 125, "w"), ("type", "Type", 115, "center"), ("cust", "Customer", 160, "w"), ("gstin", "GSTIN", 130, "w"), ("pos", "Place of Supply", 115, "w"), ("taxable", "Taxable", 100, "e"), ("tax", "Total Tax", 95, "e"), ("grand", "Grand Total", 105, "e")],
            height=13,
        )
        w3.pack(fill="both", expand=True, padx=6, pady=6)

    def show_disconnected(self) -> None:
        self.c_taxable.update_metric("—", "MySQL disconnected")

    def refresh(self) -> None:
        if not self.app.db_ready:
            return
        try:
            s = parse_date_string(self._start_var.get(), "Start date")
            e = parse_date_string(self._end_var.get(), "End date")
            rep = generate_gst_summary_report(s, e)
        except ValidationError as exc:
            messagebox.showwarning("Invalid Date", str(exc), parent=self)
            return
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return

        self._report = rep
        m = rep["metrics"]
        self.c_taxable.update_metric(format_currency(m["taxable_sales"]), f"Exempt: {format_currency(m['exempt_sales'])}")
        self.c_cgst.update_metric(format_currency(m["cgst_collected"]), "Intra-state CGST")
        self.c_sgst.update_metric(format_currency(m["sgst_collected"]), "Intra-state SGST")
        self.c_igst.update_metric(format_currency(m["igst_collected"]), f"Cess: {format_currency(m['cess_collected'])}")
        self.c_notes.update_metric(f"{m['b2b_count']} / {m['b2c_count']}", f"CN: {format_currency(m['credit_notes_total'])}")

        for tr in (self.rate_tree, self.hsn_tree, self.inv_tree):
            for r in tr.get_children():
                tr.delete(r)

        for idx, row in rep["rate_summary_df"].iterrows():
            self.rate_tree.insert("", "end", values=(f"{row['gst_rate']:.2f}%", "Yes" if row["is_exempt"] else "No", format_currency(row["taxable_value"]), format_currency(row["cgst"]), format_currency(row["sgst"]), format_currency(row["igst"]), format_currency(row["cess"]), format_currency(row["total_value"])), tags=("odd" if idx % 2 == 0 else "even",))
        for idx, row in rep["hsn_summary_df"].iterrows():
            self.hsn_tree.insert("", "end", values=(row["hsn_sac"], format_currency(row["taxable_value"]), format_currency(row["cgst"]), format_currency(row["sgst"]), format_currency(row["igst"]), format_currency(row["cess"]), format_currency(row["total_value"])), tags=("odd" if idx % 2 == 0 else "even",))
        for idx, row in rep["invoices_df"].iterrows():
            self.inv_tree.insert("", "end", values=(row["invoice_number"], row["document_type"], row["customer_name"], row["customer_gstin"] or "-", row["place_of_supply"] or "-", format_currency(row["taxable_amount"]), format_currency(row["tax_total"]), format_currency(row["grand_total"])), tags=("odd" if idx % 2 == 0 else "even",))

    def _export_xlsx(self) -> None:
        if not self._report:
            messagebox.showinfo("No Report", "Generate a GST summary first.", parent=self)
            return
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(
            title="Export GST Summary (.xlsx)",
            initialdir=str(REPORTS_DIR),
            initialfile=f"GST_Summary_{self._start_var.get()}_to_{self._end_var.get()}.xlsx",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
            parent=self,
        )
        if not path:
            return
        saved = export_excel_workbook(
            {
                "By GST Rate": self._report["rate_summary_df"],
                "HSN Summary": self._report["hsn_summary_df"],
                "Documents": self._report["invoices_df"],
                "Credit Notes": self._report["credit_notes_df"],
                "Debit Notes": self._report["debit_notes_df"],
            },
            "gst_summary",
            target_path=Path(path),
        )
        if messagebox.askyesno("Exported", f"GST workbook saved to:\n{saved}\n\nOpen now?", parent=self):
            open_file_with_default_app(saved)
