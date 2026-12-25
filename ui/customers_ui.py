"""Customer management CRUD and purchase history UI for SmartBill."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Dict, Optional

from database.db_connection import DatabaseError
from modules.customers import (
    add_customer,
    delete_customer,
    get_customer_by_id,
    get_customer_purchase_history,
    list_customers,
    update_customer,
)
from ui.theme import COLORS, FONTS, Card, StatCard, add_labeled_entry, center_dialog, create_treeview
from utils.helpers import INDIAN_STATES, format_currency, format_date
from utils.validators import ValidationError


class CustomerDialog(tk.Toplevel):
    """Modal dialog for adding or editing a customer profile."""

    def __init__(self, parent: tk.Widget, customer: Optional[Dict[str, Any]] = None):
        super().__init__(parent)
        self.customer = customer
        self.saved = False
        is_edit = customer is not None
        self.title("Edit Customer" if is_edit else "Add New Customer")
        self.configure(bg=COLORS["surface"])
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)

        c = customer or {}
        self.name_var = tk.StringVar(value=c.get("customer_name", ""))
        self.phone_var = tk.StringVar(value=c.get("phone", "") or "")
        self.email_var = tk.StringVar(value=c.get("email", "") or "")
        self.state_var = tk.StringVar(value=c.get("state", "") or "")

        header = tk.Frame(self, bg=COLORS["navy"], height=50)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header,
            text=f"Edit Customer — {c.get('customer_code', '')}" if is_edit else "Add New Customer",
            bg=COLORS["navy"], fg="#FFFFFF", font=FONTS["subtitle"],
        ).pack(side="left", padx=16)

        body = tk.Frame(self, bg=COLORS["surface"])
        body.pack(fill="both", expand=True, padx=16, pady=12)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        add_labeled_entry(body, 0, "Customer Name *", self.name_var, column=0, colspan=2)
        add_labeled_entry(body, 1, "Phone Number", self.phone_var, column=0)
        add_labeled_entry(body, 1, "Email Address", self.email_var, column=1)

        tk.Label(body, text="State (for GST intra/inter-state)", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=4, column=0, columnspan=2, sticky="w", padx=6, pady=(6, 1))
        ttk.Combobox(body, textvariable=self.state_var, values=[""] + list(INDIAN_STATES), width=36).grid(row=5, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 4))

        tk.Label(body, text="Address", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=6, column=0, columnspan=2, sticky="w", padx=6, pady=(6, 1))
        self.addr_text = tk.Text(body, height=3, width=42, font=FONTS["body"], relief="solid", bd=1)
        self.addr_text.grid(row=7, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 10))
        if c.get("address"):
            self.addr_text.insert("1.0", c["address"])

        btn_row = tk.Frame(body, bg=COLORS["surface"])
        btn_row.grid(row=8, column=0, columnspan=2, sticky="ew", padx=6)
        ttk.Button(btn_row, text="Cancel", style="Secondary.TButton", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btn_row, text="Save Customer", style="Primary.TButton", command=self._save).pack(side="right")

        center_dialog(self, parent, 460, 400)

    def _save(self) -> None:
        payload = {
            "customer_name": self.name_var.get(),
            "phone": self.phone_var.get(),
            "email": self.email_var.get(),
            "state": self.state_var.get(),
            "address": self.addr_text.get("1.0", "end").strip(),
        }
        try:
            if self.customer is not None:
                update_customer(int(self.customer["customer_id"]), payload)
            else:
                add_customer(payload)
            self.saved = True
            self.destroy()
        except ValidationError as exc:
            messagebox.showwarning("Validation Error", str(exc), parent=self)
        except DatabaseError as exc:
            messagebox.showerror("Database Error", str(exc), parent=self)


class CustomerHistoryDialog(tk.Toplevel):
    """Modal view showing a customer's total purchases and invoice list."""

    def __init__(self, parent: tk.Widget, history: Dict[str, Any]):
        super().__init__(parent)
        cust = history["customer"]
        summary = history["summary"]
        self.title(f"Purchase History — {cust['customer_name']}")
        self.configure(bg=COLORS["bg"])
        self.transient(parent)
        self.grab_set()

        header = tk.Frame(self, bg=COLORS["navy"], height=56)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header,
            text=f"{cust['customer_name']} ({cust['customer_code']})",
            bg=COLORS["navy"], fg="#FFFFFF", font=FONTS["subtitle"],
        ).pack(side="left", padx=18)

        body = tk.Frame(self, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=16, pady=12)

        kpis = tk.Frame(body, bg=COLORS["bg"])
        kpis.pack(fill="x", pady=(0, 10))
        for i in range(4):
            kpis.grid_columnconfigure(i, weight=1, uniform="ch")

        StatCard(kpis, "Active Invoices", str(summary["invoice_count"]), "", COLORS["navy"]).grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        StatCard(kpis, "Total Billed", format_currency(summary["total_billed"]), "", COLORS["blue"]).grid(row=0, column=1, sticky="nsew", padx=3)
        StatCard(kpis, "Total Paid", format_currency(summary["total_paid"]), "", COLORS["success"]).grid(row=0, column=2, sticky="nsew", padx=3)
        StatCard(kpis, "Balance Due", format_currency(summary["total_due"]), "", COLORS["danger"]).grid(row=0, column=3, sticky="nsew", padx=(6, 0))

        wrap, tree = create_treeview(
            body,
            columns=[
                ("num", "Invoice #", 130, "w"),
                ("date", "Date", 100, "w"),
                ("total", "Grand Total", 110, "e"),
                ("paid", "Paid", 105, "e"),
                ("due", "Balance", 105, "e"),
                ("method", "Method", 95, "center"),
                ("status", "Status", 105, "center"),
            ],
            height=12,
        )
        wrap.pack(fill="both", expand=True)

        for idx, inv in enumerate(history["invoices"]):
            tag = "voided" if inv["status"] == "VOIDED" else ("odd" if idx % 2 == 0 else "even")
            st_lbl = "VOIDED" if inv["status"] == "VOIDED" else inv["payment_status"]
            tree.insert(
                "", "end",
                values=(
                    inv["invoice_number"],
                    format_date(inv["invoice_date"]),
                    format_currency(inv["grand_total"]),
                    format_currency(inv["amount_paid"]),
                    format_currency(inv["balance_due"]),
                    inv["payment_method"],
                    st_lbl,
                ),
                tags=(tag,),
            )

        ttk.Button(body, text="Close", style="Secondary.TButton", command=self.destroy).pack(anchor="e", pady=(10, 0))
        center_dialog(self, parent, 780, 480)


class CustomersFrame(tk.Frame):
    """Customer directory with CRUD and purchase history viewing."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._search_var = tk.StringVar()
        self._status_var = tk.StringVar(value="")
        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="+ Add Customer", style="Primary.TButton", command=self._open_add).pack(side="left", padx=4)
        ttk.Button(container, text="Refresh", style="Secondary.TButton", command=self.refresh).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        bar = Card(self, padding=10)
        bar.pack(fill="x", pady=(0, 10))

        tk.Label(bar.body, text="Search:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        entry = ttk.Entry(bar.body, textvariable=self._search_var, width=30)
        entry.pack(side="left", padx=(0, 8))
        entry.bind("<Return>", lambda _e: self._load_table())
        ttk.Button(bar.body, text="Search", style="Navy.TButton", command=self._load_table).pack(side="left", padx=(0, 6))
        ttk.Button(bar.body, text="Clear", style="Secondary.TButton", command=self._reset).pack(side="left")

        ttk.Button(bar.body, text="Delete", style="Danger.TButton", command=self._delete_selected).pack(side="right", padx=(6, 0))
        ttk.Button(bar.body, text="Edit", style="Secondary.TButton", command=self._edit_selected).pack(side="right", padx=(6, 0))
        ttk.Button(bar.body, text="Purchase History", style="Primary.TButton", command=self._view_history).pack(side="right")

        wrap, self.tree = create_treeview(
            self,
            columns=[
                ("code", "Customer ID", 100, "w"),
                ("name", "Name", 190, "w"),
                ("phone", "Phone", 120, "w"),
                ("email", "Email", 175, "w"),
                ("state", "State", 110, "w"),
                ("invoices", "Invoices", 70, "center"),
                ("total", "Total Purchases", 115, "e"),
                ("due", "Balance Due", 105, "e"),
                ("reg", "Registered", 95, "center"),
            ],
            height=18,
        )
        wrap.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _e: self._view_history())

        footer = tk.Frame(self, bg=COLORS["bg"])
        footer.pack(fill="x", pady=(6, 0))
        tk.Label(footer, textvariable=self._status_var, bg=COLORS["bg"], fg=COLORS["text_muted"], font=FONTS["small"]).pack(side="left")
        tk.Label(
            footer, text="Tip: Walk-in customers can be billed directly from Create Invoice without saving a profile.",
            bg=COLORS["bg"], fg=COLORS["text_muted"], font=FONTS["small"],
        ).pack(side="right")

    def show_disconnected(self) -> None:
        for row in self.tree.get_children():
            self.tree.delete(row)
        self._status_var.set("Connect MySQL to view and manage customers.")

    def refresh(self) -> None:
        if not self.app.db_ready:
            self.show_disconnected()
            return
        self._load_table()

    def _load_table(self) -> None:
        if not self.app.db_ready:
            return
        try:
            rows = list_customers(self._search_var.get())
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return

        for row in self.tree.get_children():
            self.tree.delete(row)

        for idx, c in enumerate(rows):
            tag = "odd" if idx % 2 == 0 else "even"
            self.tree.insert(
                "", "end",
                iid=str(c["customer_id"]),
                values=(
                    c["customer_code"],
                    c["customer_name"],
                    c.get("phone") or "-",
                    c.get("email") or "-",
                    c.get("state") or "-",
                    c["invoice_count"],
                    format_currency(c["total_purchases"]),
                    format_currency(c["total_due"]),
                    format_date(c["registration_date"]),
                ),
                tags=(tag,),
            )
        self._status_var.set(f"Showing {len(rows)} registered customer(s)")

    def _reset(self) -> None:
        self._search_var.set("")
        self._load_table()

    def _selected_id(self) -> Optional[int]:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select Customer", "Please select a customer first.", parent=self)
            return None
        return int(sel[0])

    def _open_add(self) -> None:
        if not self.app.db_ready:
            self.app.open_db_setup_dialog()
            return
        dlg = CustomerDialog(self)
        self.wait_window(dlg)
        if dlg.saved:
            self.refresh()

    def _edit_selected(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        try:
            customer = get_customer_by_id(cid)
            if customer is None:
                return
            dlg = CustomerDialog(self, customer=customer)
            self.wait_window(dlg)
            if dlg.saved:
                self.refresh()
        except DatabaseError as exc:
            self.app.handle_db_error(exc)

    def _delete_selected(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        item = self.tree.item(str(cid), "values")
        name = item[1] if item else "this customer"
        if not messagebox.askyesno(
            "Confirm Delete",
            f"Are you sure you want to delete '{name}'?\n\n"
            "If this customer has existing invoices, they will be safely archived instead.",
            parent=self,
        ):
            return
        try:
            msg = delete_customer(cid)
            messagebox.showinfo("Customer Removed", msg, parent=self)
            self.refresh()
        except (ValidationError, DatabaseError) as exc:
            messagebox.showerror("Error", str(exc), parent=self)

    def _view_history(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        try:
            history = get_customer_purchase_history(cid)
            CustomerHistoryDialog(self, history)
        except (ValidationError, DatabaseError) as exc:
            messagebox.showerror("Error", str(exc), parent=self)
