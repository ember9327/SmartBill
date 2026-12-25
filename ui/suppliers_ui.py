"""Supplier directory, purchase stock-in dialog, and history UI."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Dict, Optional

from database.db_connection import DatabaseError
from modules.inventory import list_products
from services.supplier_service import (
    add_supplier,
    get_supplier_history,
    list_suppliers,
    record_supplier_purchase,
    update_supplier,
)
from ui.theme import COLORS, FONTS, Card, add_labeled_entry, center_dialog, create_treeview
from utils.constants import INDIAN_STATES
from utils.helpers import format_datetime
from utils.validators import ValidationError


class SupplierDialog(tk.Toplevel):
    def __init__(self, parent: tk.Widget, supplier: Optional[Dict[str, Any]] = None):
        super().__init__(parent)
        self.supplier = supplier
        self.saved = False
        self.title("Edit Supplier" if supplier else "Add New Supplier")
        self.configure(bg=COLORS["surface"])
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)

        s = supplier or {}
        self.name_var = tk.StringVar(value=s.get("supplier_name", ""))
        self.contact_var = tk.StringVar(value=s.get("contact_person", "") or "")
        self.phone_var = tk.StringVar(value=s.get("phone", "") or "")
        self.email_var = tk.StringVar(value=s.get("email", "") or "")
        self.gstin_var = tk.StringVar(value=s.get("gstin", "") or "")
        self.state_var = tk.StringVar(value=s.get("state", "Maharashtra") or "Maharashtra")
        self.cat_var = tk.StringVar(value=s.get("category", "General") or "General")

        hdr = tk.Frame(self, bg=COLORS["navy"], height=48)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(hdr, text="Supplier Details", bg=COLORS["navy"], fg="#FFFFFF", font=FONTS["subtitle"]).pack(side="left", padx=16)

        body = tk.Frame(self, bg=COLORS["surface"])
        body.pack(fill="both", expand=True, padx=16, pady=10)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        add_labeled_entry(body, 0, "Supplier Name *", self.name_var, column=0, colspan=2)
        add_labeled_entry(body, 1, "Contact Person", self.contact_var, column=0)
        add_labeled_entry(body, 1, "Category", self.cat_var, column=1)
        add_labeled_entry(body, 2, "Phone", self.phone_var, column=0)
        add_labeled_entry(body, 2, "Email", self.email_var, column=1)
        add_labeled_entry(body, 3, "GSTIN (Format check only)", self.gstin_var, column=0)

        tk.Label(body, text="State", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=6, column=1, sticky="w", padx=6, pady=(6, 1))
        ttk.Combobox(body, textvariable=self.state_var, values=list(INDIAN_STATES), state="readonly").grid(row=7, column=1, sticky="ew", padx=6, pady=(0, 4))

        tk.Label(body, text="Address", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=8, column=0, columnspan=2, sticky="w", padx=6, pady=(6, 1))
        self.addr_text = tk.Text(body, height=3, font=FONTS["body"], relief="solid", bd=1)
        self.addr_text.grid(row=9, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 10))
        if s.get("address"):
            self.addr_text.insert("1.0", s["address"])

        btns = tk.Frame(body, bg=COLORS["surface"])
        btns.grid(row=10, column=0, columnspan=2, sticky="ew", padx=6)
        ttk.Button(btns, text="Cancel", style="Secondary.TButton", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Save Supplier", style="Primary.TButton", command=self._save).pack(side="right")

        center_dialog(self, parent, 480, 470)

    def _save(self) -> None:
        payload = {
            "supplier_name": self.name_var.get(),
            "contact_person": self.contact_var.get(),
            "phone": self.phone_var.get(),
            "email": self.email_var.get(),
            "gstin": self.gstin_var.get(),
            "state": self.state_var.get(),
            "category": self.cat_var.get(),
            "address": self.addr_text.get("1.0", "end").strip(),
        }
        try:
            if self.supplier:
                update_supplier(int(self.supplier["supplier_id"]), payload)
            else:
                add_supplier(payload)
            self.saved = True
            self.destroy()
        except (ValidationError, DatabaseError) as exc:
            messagebox.showerror("Error", str(exc), parent=self)


class PurchaseStockDialog(tk.Toplevel):
    """Record incoming stock purchase linked to a supplier & logged in inventory_movements."""

    def __init__(self, parent: tk.Widget, supplier: Dict[str, Any]):
        super().__init__(parent)
        self.supplier = supplier
        self.saved = False
        self.title(f"Record Stock Purchase — {supplier['supplier_name']}")
        self.configure(bg=COLORS["surface"])
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)

        self._products = list_products()
        self._pmap = {f"{p['product_code']} — {p['product_name']} (Stock: {p['quantity']})": p for p in self._products}
        self.prod_var = tk.StringVar(value=next(iter(self._pmap.keys()), ""))
        self.qty_var = tk.StringVar(value="10")
        self.cost_var = tk.StringVar(value="0.00")
        self.ref_var = tk.StringVar(value="Supplier purchase bill")

        hdr = tk.Frame(self, bg=COLORS["navy"], height=48)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(hdr, text="Record Stock Purchase (Logged in Movement Ledger)", bg=COLORS["navy"], fg="#FFFFFF", font=FONTS["subtitle"]).pack(side="left", padx=16)

        body = tk.Frame(self, bg=COLORS["surface"])
        body.pack(fill="both", expand=True, padx=16, pady=12)
        body.grid_columnconfigure(0, weight=1)

        tk.Label(body, text="Product *", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=0, column=0, sticky="w", padx=6)
        ttk.Combobox(body, textvariable=self.prod_var, values=list(self._pmap.keys()), state="readonly", width=44).grid(row=1, column=0, sticky="ew", padx=6, pady=(2, 6))
        add_labeled_entry(body, 1, "Quantity Received *", self.qty_var)
        add_labeled_entry(body, 2, "Unit Purchase Cost (₹) *", self.cost_var)
        add_labeled_entry(body, 3, "Supplier Bill Ref / Reason *", self.ref_var)

        btns = tk.Frame(body, bg=COLORS["surface"])
        btns.grid(row=8, column=0, sticky="ew", padx=6, pady=(12, 0))
        ttk.Button(btns, text="Cancel", style="Secondary.TButton", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Add Stock & Log", style="Success.TButton", command=self._save).pack(side="right")
        center_dialog(self, parent, 460, 360)

    def _save(self) -> None:
        prod = self._pmap.get(self.prod_var.get())
        if not prod:
            messagebox.showwarning("Select Product", "Please choose a product.", parent=self)
            return
        try:
            res = record_supplier_purchase(
                supplier_id=int(self.supplier["supplier_id"]),
                product_id=int(prod["product_id"]),
                quantity_added=self.qty_var.get(),
                unit_cost=self.cost_var.get(),
                reason=self.ref_var.get(),
            )
            messagebox.showinfo(
                "Purchase Recorded",
                f"Stock updated for {res['product_name']}: {res['before']} → {res['after']} (+{res['added']}).",
                parent=self,
            )
            self.saved = True
            self.destroy()
        except (ValidationError, DatabaseError) as exc:
            messagebox.showerror("Error", str(exc), parent=self)


class SuppliersFrame(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._search_var = tk.StringVar()
        self._suppliers: list[Dict[str, Any]] = []
        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="+ Add Supplier", style="Primary.TButton", command=self._add).pack(side="left", padx=4)
        ttk.Button(container, text="Refresh", style="Secondary.TButton", command=self.refresh).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        bar = Card(self, padding=10)
        bar.pack(fill="x", pady=(0, 10))
        tk.Label(bar.body, text="Search:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        se = ttk.Entry(bar.body, textvariable=self._search_var, width=28)
        se.pack(side="left", padx=(0, 8))
        se.bind("<Return>", lambda _e: self.refresh())
        ttk.Button(bar.body, text="Search", style="Navy.TButton", command=self.refresh).pack(side="left")

        ttk.Button(bar.body, text="Purchase History", style="Secondary.TButton", command=self._history).pack(side="right", padx=(6, 0))
        ttk.Button(bar.body, text="Record Stock Purchase", style="Success.TButton", command=self._purchase).pack(side="right", padx=(6, 0))
        ttk.Button(bar.body, text="Edit", style="Secondary.TButton", command=self._edit).pack(side="right")

        wrap, self.tree = create_treeview(
            self,
            columns=[
                ("code", "Code", 90, "w"),
                ("name", "Supplier Name", 200, "w"),
                ("contact", "Contact Person", 130, "w"),
                ("phone", "Phone", 115, "w"),
                ("gstin", "GSTIN", 135, "w"),
                ("state", "State", 105, "w"),
                ("cat", "Category", 105, "w"),
                ("prods", "Products", 70, "center"),
                ("purchased", "Units Purchased", 105, "e"),
            ],
            height=18,
        )
        wrap.pack(fill="both", expand=True)

    def show_disconnected(self) -> None:
        for r in self.tree.get_children():
            self.tree.delete(r)

    def refresh(self) -> None:
        if not self.app.db_ready:
            return
        try:
            self._suppliers = list_suppliers(self._search_var.get())
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return
        for r in self.tree.get_children():
            self.tree.delete(r)
        for idx, s in enumerate(self._suppliers):
            self.tree.insert(
                "", "end", iid=str(s["supplier_id"]),
                values=(
                    s["supplier_code"], s["supplier_name"], s.get("contact_person") or "-",
                    s.get("phone") or "-", s.get("gstin") or "-", s.get("state") or "-",
                    s.get("category") or "General", s["product_count"], s["total_units_purchased"],
                ),
                tags=("odd" if idx % 2 == 0 else "even",),
            )

    def _selected(self) -> Optional[Dict[str, Any]]:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select Supplier", "Select a supplier first.", parent=self)
            return None
        sid = int(sel[0])
        return next((s for s in self._suppliers if int(s["supplier_id"]) == sid), None)

    def _add(self) -> None:
        if not self.app.db_ready:
            self.app.open_db_setup_dialog()
            return
        dlg = SupplierDialog(self)
        self.wait_window(dlg)
        if dlg.saved:
            self.refresh()

    def _edit(self) -> None:
        sup = self._selected()
        if sup:
            dlg = SupplierDialog(self, sup)
            self.wait_window(dlg)
            if dlg.saved:
                self.refresh()

    def _purchase(self) -> None:
        sup = self._selected()
        if sup:
            dlg = PurchaseStockDialog(self, sup)
            self.wait_window(dlg)
            if dlg.saved:
                self.refresh()

    def _history(self) -> None:
        sup = self._selected()
        if not sup:
            return
        rows = get_supplier_history(int(sup["supplier_id"]))
        win = tk.Toplevel(self)
        win.title(f"Purchase History — {sup['supplier_name']}")
        win.configure(bg=COLORS["bg"])
        wrap, tree = create_treeview(
            win,
            columns=[
                ("date", "Date", 145, "w"),
                ("code", "SKU", 85, "w"),
                ("prod", "Product", 200, "w"),
                ("qty", "Qty +", 70, "e"),
                ("cost", "Unit Cost", 90, "e"),
                ("reason", "Reason / Bill Ref", 200, "w"),
            ],
            height=12,
        )
        wrap.pack(fill="both", expand=True, padx=14, pady=14)
        for r in rows:
            tree.insert("", "end", values=(format_datetime(r["created_at"]), r["product_code"], r["product_name"], r["quantity_change"], r.get("unit_cost") or "-", r["reason"]))
        center_dialog(win, self, 820, 420)
