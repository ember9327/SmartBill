"""Inventory valuation, low-stock, and stock-movement ledger reports."""

from __future__ import annotations

import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import pandas as pd

from database.db_connection import DatabaseError
from modules.inventory import list_products
from services.export_service import export_excel_workbook
from services.stock_service import get_inventory_valuation, list_stock_movements
from ui.theme import COLORS, StatCard, create_treeview
from utils.helpers import REPORTS_DIR, format_currency, format_datetime, open_file_with_default_app


class InventoryReportsFrame(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._products_df = pd.DataFrame()
        self._movements_df = pd.DataFrame()
        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="Export Excel (.xlsx)", style="Primary.TButton", command=self._export_xlsx).pack(side="left", padx=4)
        ttk.Button(container, text="Refresh", style="Secondary.TButton", command=self.refresh).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        kpis = tk.Frame(self, bg=COLORS["bg"])
        kpis.pack(fill="x", pady=(0, 10))
        for i in range(4):
            kpis.grid_columnconfigure(i, weight=1, uniform="ik")
        self.c_cost = StatCard(kpis, "Inventory Cost Value", "₹0.00", "Purchase price basis", COLORS["navy"])
        self.c_cost.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.c_retail = StatCard(kpis, "Potential Retail Value", "₹0.00", "Selling price basis", COLORS["blue"])
        self.c_retail.grid(row=0, column=1, sticky="nsew", padx=3)
        self.c_units = StatCard(kpis, "Total Units in Stock", "0", "0 SKUs", COLORS["success"])
        self.c_units.grid(row=0, column=2, sticky="nsew", padx=3)
        self.c_alerts = StatCard(kpis, "Low / Out of Stock", "0", "Needs restock", COLORS["danger"])
        self.c_alerts.grid(row=0, column=3, sticky="nsew", padx=(6, 0))

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True)

        t1 = tk.Frame(nb, bg=COLORS["bg"])
        nb.add(t1, text="Inventory Valuation")
        w1, self.val_tree = create_treeview(
            t1,
            columns=[
                ("code", "SKU", 90, "w"),
                ("name", "Product", 220, "w"),
                ("cat", "Category", 115, "w"),
                ("qty", "Qty", 65, "e"),
                ("cost", "Cost ₹", 95, "e"),
                ("sell", "Sell ₹", 95, "e"),
                ("cval", "Cost Value", 110, "e"),
                ("rval", "Retail Value", 110, "e"),
            ],
            height=14,
        )
        w1.pack(fill="both", expand=True, padx=6, pady=6)

        t2 = tk.Frame(nb, bg=COLORS["bg"])
        nb.add(t2, text="Stock Movement History")
        w2, self.mov_tree = create_treeview(
            t2,
            columns=[
                ("date", "Date", 140, "w"),
                ("sku", "SKU", 85, "w"),
                ("prod", "Product", 180, "w"),
                ("type", "Type", 120, "center"),
                ("chg", "Change", 70, "e"),
                ("before", "Before", 65, "e"),
                ("after", "After", 65, "e"),
                ("reason", "Reason", 210, "w"),
            ],
            height=14,
        )
        w2.pack(fill="both", expand=True, padx=6, pady=6)

    def show_disconnected(self) -> None:
        self.c_cost.update_metric("—", "MySQL disconnected")

    def refresh(self) -> None:
        if not self.app.db_ready:
            return
        try:
            val = get_inventory_valuation()
            products = list_products()
            movements = list_stock_movements()
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return

        self.c_cost.update_metric(format_currency(val["cost_value"]), "At purchase price")
        self.c_retail.update_metric(format_currency(val["retail_value"]), "At selling price")
        self.c_units.update_metric(str(val["total_units"]), f"{val['total_skus']} active SKUs")
        self.c_alerts.update_metric(f"{val['low_stock_count']} / {val['out_of_stock_count']}", "Low / Out of stock")

        for r in self.val_tree.get_children():
            self.val_tree.delete(r)
        p_rows = []
        for idx, p in enumerate(products):
            qty = int(p["quantity"])
            cval = float(p["purchase_price"]) * qty
            rval = float(p["selling_price"]) * qty
            tag = "out_of_stock" if qty == 0 else ("low_stock" if qty <= int(p["min_stock_threshold"]) else ("odd" if idx % 2 == 0 else "even"))
            self.val_tree.insert(
                "", "end",
                values=(p["product_code"], p["product_name"], p["category"], qty, format_currency(p["purchase_price"]), format_currency(p["selling_price"]), format_currency(cval), format_currency(rval)),
                tags=(tag,),
            )
            p_rows.append({"SKU": p["product_code"], "Product": p["product_name"], "Category": p["category"], "Qty": qty, "Cost Price": float(p["purchase_price"]), "Selling Price": float(p["selling_price"]), "Cost Value": cval, "Retail Value": rval})
        self._products_df = pd.DataFrame(p_rows)

        for r in self.mov_tree.get_children():
            self.mov_tree.delete(r)
        m_rows = []
        for idx, m in enumerate(movements):
            chg = int(m["quantity_change"])
            chg_txt = f"+{chg}" if chg > 0 else str(chg)
            self.mov_tree.insert(
                "", "end",
                values=(format_datetime(m["created_at"]), m["product_code"], m["product_name"], m["movement_type"], chg_txt, m["quantity_before"], m["quantity_after"], m["reason"]),
                tags=("odd" if idx % 2 == 0 else "even",),
            )
            m_rows.append({"Date": str(m["created_at"]), "SKU": m["product_code"], "Product": m["product_name"], "Type": m["movement_type"], "Change": chg, "Before": m["quantity_before"], "After": m["quantity_after"], "Reason": m["reason"]})
        self._movements_df = pd.DataFrame(m_rows)

    def _export_xlsx(self) -> None:
        if self._products_df.empty:
            messagebox.showinfo("No Data", "No inventory data to export.", parent=self)
            return
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(
            title="Export Inventory Report (.xlsx)",
            initialdir=str(REPORTS_DIR),
            initialfile=f"Inventory_Report_{date.today().isoformat()}.xlsx",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
            parent=self,
        )
        if not path:
            return
        saved = export_excel_workbook(
            {"Valuation": self._products_df, "Stock Movements": self._movements_df},
            "inventory_report",
            target_path=Path(path),
        )
        if messagebox.askyesno("Exported", f"Saved to:\n{saved}\n\nOpen now?", parent=self):
            open_file_with_default_app(saved)
