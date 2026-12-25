"""Inventory management CRUD UI for SmartBill."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Dict, List, Optional

from database.db_connection import DatabaseError
from modules.inventory import (
    add_product,
    delete_product,
    get_product_by_id,
    list_categories,
    list_products,
    update_product,
)
from ui.theme import COLORS, FONTS, Card, add_labeled_entry, center_dialog, create_treeview
from utils.helpers import COMMON_GST_RATES, DEFAULT_CATEGORIES, format_currency, format_date
from utils.validators import ValidationError


class ProductDialog(tk.Toplevel):
    """Modal dialog for adding or editing a product."""

    def __init__(self, parent: tk.Widget, categories: List[str], product: Optional[Dict[str, Any]] = None):
        super().__init__(parent)
        self.product = product
        self.saved = False
        is_edit = product is not None
        self.title("Edit Product" if is_edit else "Add New Product")
        self.configure(bg=COLORS["surface"])
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)

        p = product or {}
        self.name_var = tk.StringVar(value=p.get("product_name", ""))
        self.cat_var = tk.StringVar(value=p.get("category", "General"))
        self.purchase_var = tk.StringVar(value=str(p.get("purchase_price", "0.00")))
        self.selling_var = tk.StringVar(value=str(p.get("selling_price", "0.00")))
        self.gst_var = tk.StringVar(value=str(p.get("gst_rate", "18")))
        self.qty_var = tk.StringVar(value=str(p.get("quantity", "0")))
        self.min_stock_var = tk.StringVar(value=str(p.get("min_stock_threshold", "10")))

        header = tk.Frame(self, bg=COLORS["navy"], height=50)
        header.pack(fill="x")
        header.pack_propagate(False)
        title_txt = f"Edit Product — {p.get('product_code', '')}" if is_edit else "Add New Product (ID Auto-Generated)"
        tk.Label(header, text=title_txt, bg=COLORS["navy"], fg="#FFFFFF", font=FONTS["subtitle"]).pack(side="left", padx=16)

        body = tk.Frame(self, bg=COLORS["surface"])
        body.pack(fill="both", expand=True, padx=16, pady=12)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        add_labeled_entry(body, 0, "Product Name *", self.name_var, column=0, colspan=2, width=42)

        tk.Label(body, text="Category *", bg=COLORS["surface"], fg=COLORS["text"], font=FONTS["small_bold"]).grid(row=2, column=0, sticky="w", padx=6, pady=(6, 1))
        cat_choices = sorted(set(DEFAULT_CATEGORIES) | set(categories))
        cat_box = ttk.Combobox(body, textvariable=self.cat_var, values=cat_choices, width=22)
        cat_box.grid(row=3, column=0, sticky="ew", padx=6, pady=(0, 4))

        tk.Label(body, text="GST Rate (%) *", bg=COLORS["surface"], fg=COLORS["text"], font=FONTS["small_bold"]).grid(row=2, column=1, sticky="w", padx=6, pady=(6, 1))
        gst_box = ttk.Combobox(body, textvariable=self.gst_var, values=COMMON_GST_RATES, width=18)
        gst_box.grid(row=3, column=1, sticky="ew", padx=6, pady=(0, 4))

        add_labeled_entry(body, 2, "Purchase Price (₹) *", self.purchase_var, column=0)
        add_labeled_entry(body, 2, "Selling Price (₹) *", self.selling_var, column=1)
        add_labeled_entry(body, 3, "Available Quantity *", self.qty_var, column=0)
        add_labeled_entry(body, 3, "Minimum Stock Threshold *", self.min_stock_var, column=1)

        tk.Label(body, text="Description", bg=COLORS["surface"], fg=COLORS["text"], font=FONTS["small_bold"]).grid(row=8, column=0, columnspan=2, sticky="w", padx=6, pady=(6, 1))
        self.desc_text = tk.Text(body, height=3, width=44, font=FONTS["body"], relief="solid", bd=1, highlightbackground=COLORS["border_dark"])
        self.desc_text.grid(row=9, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 10))
        if p.get("description"):
            self.desc_text.insert("1.0", p["description"])

        btn_row = tk.Frame(body, bg=COLORS["surface"])
        btn_row.grid(row=10, column=0, columnspan=2, sticky="ew", padx=6, pady=(4, 4))
        ttk.Button(btn_row, text="Cancel", style="Secondary.TButton", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btn_row, text="Save Product", style="Primary.TButton", command=self._save).pack(side="right")

        center_dialog(self, parent, 490, 470)

    def _save(self) -> None:
        payload = {
            "product_name": self.name_var.get(),
            "category": self.cat_var.get(),
            "description": self.desc_text.get("1.0", "end").strip(),
            "purchase_price": self.purchase_var.get(),
            "selling_price": self.selling_var.get(),
            "gst_rate": self.gst_var.get(),
            "quantity": self.qty_var.get(),
            "min_stock_threshold": self.min_stock_var.get(),
        }
        try:
            if self.product is not None:
                update_product(int(self.product["product_id"]), payload)
            else:
                add_product(payload)
            self.saved = True
            self.destroy()
        except ValidationError as exc:
            messagebox.showwarning("Validation Error", str(exc), parent=self)
        except DatabaseError as exc:
            messagebox.showerror("Database Error", str(exc), parent=self)


class InventoryFrame(tk.Frame):
    """Inventory listing, search, category filter, sorting, and CRUD actions."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._sort_col = "product_name"
        self._sort_desc = False
        self._search_var = tk.StringVar()
        self._category_var = tk.StringVar(value="All")
        self._low_stock_var = tk.BooleanVar(value=False)
        self._status_var = tk.StringVar(value="")
        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="+ Add Product", style="Primary.TButton", command=self._open_add).pack(side="left", padx=4)
        ttk.Button(container, text="Refresh", style="Secondary.TButton", command=self.refresh).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        # Filter bar
        bar = Card(self, padding=10)
        bar.pack(fill="x", pady=(0, 10))

        tk.Label(bar.body, text="Search:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        search_entry = ttk.Entry(bar.body, textvariable=self._search_var, width=28)
        search_entry.pack(side="left", padx=(0, 10))
        search_entry.bind("<Return>", lambda _e: self._load_table())

        tk.Label(bar.body, text="Category:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        self.cat_combo = ttk.Combobox(bar.body, textvariable=self._category_var, values=["All"], state="readonly", width=18)
        self.cat_combo.pack(side="left", padx=(0, 12))
        self.cat_combo.bind("<<ComboboxSelected>>", lambda _e: self._load_table())

        ttk.Checkbutton(
            bar.body, text="Low Stock Only", variable=self._low_stock_var,
            style="Card.TCheckbutton", command=self._load_table,
        ).pack(side="left", padx=(0, 12))

        ttk.Button(bar.body, text="Search", style="Navy.TButton", command=self._load_table).pack(side="left", padx=(0, 6))
        ttk.Button(bar.body, text="Reset", style="Secondary.TButton", command=self._reset_filters).pack(side="left")

        # Action toolbar right
        ttk.Button(bar.body, text="Delete", style="Danger.TButton", command=self._delete_selected).pack(side="right", padx=(6, 0))
        ttk.Button(bar.body, text="Edit Selected", style="Secondary.TButton", command=self._edit_selected).pack(side="right")

        # Main products table
        cols = [
            ("product_code", "Product ID", 95, "w"),
            ("product_name", "Product Name", 230, "w"),
            ("category", "Category", 120, "w"),
            ("purchase_price", "Purchase ₹", 100, "e"),
            ("selling_price", "Selling ₹", 100, "e"),
            ("gst_rate", "GST %", 70, "e"),
            ("quantity", "Stock", 70, "e"),
            ("min_stock_threshold", "Min Stock", 80, "e"),
            ("date_added", "Added", 100, "center"),
        ]
        wrap, self.tree = create_treeview(self, columns=cols, height=18, on_heading_click=self._on_sort)
        wrap.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _e: self._edit_selected())

        footer = tk.Frame(self, bg=COLORS["bg"])
        footer.pack(fill="x", pady=(6, 0))
        tk.Label(footer, textvariable=self._status_var, bg=COLORS["bg"], fg=COLORS["text_muted"], font=FONTS["small"]).pack(side="left")
        tk.Label(
            footer,
            text="Highlight Legend:  Yellow = Low Stock  |  Red = Out of Stock",
            bg=COLORS["bg"], fg=COLORS["text_muted"], font=FONTS["small"],
        ).pack(side="right")

    def show_disconnected(self) -> None:
        for row in self.tree.get_children():
            self.tree.delete(row)
        self._status_var.set("Connect MySQL to view and manage inventory.")

    def refresh(self) -> None:
        if not self.app.db_ready:
            self.show_disconnected()
            return
        try:
            cats = list_categories()
            self.cat_combo.configure(values=["All"] + cats)
            if self._category_var.get() not in ["All"] + cats:
                self._category_var.set("All")
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return
        self._load_table()

    def _load_table(self) -> None:
        if not self.app.db_ready:
            return
        try:
            products = list_products(
                search=self._search_var.get(),
                category=self._category_var.get(),
                sort_by=self._sort_col,
                descending=self._sort_desc,
                low_stock_only=self._low_stock_var.get(),
            )
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return

        for row in self.tree.get_children():
            self.tree.delete(row)

        low_cnt = 0
        for idx, p in enumerate(products):
            qty = int(p["quantity"])
            min_s = int(p["min_stock_threshold"])
            if qty == 0:
                tag = "out_of_stock"
                low_cnt += 1
            elif qty <= min_s:
                tag = "low_stock"
                low_cnt += 1
            else:
                tag = "odd" if idx % 2 == 0 else "even"

            self.tree.insert(
                "", "end",
                iid=str(p["product_id"]),
                values=(
                    p["product_code"],
                    p["product_name"],
                    p["category"],
                    format_currency(p["purchase_price"]),
                    format_currency(p["selling_price"]),
                    f"{p['gst_rate']}%",
                    qty,
                    min_s,
                    format_date(p["date_added"]),
                ),
                tags=(tag,),
            )

        self._status_var.set(f"Showing {len(products)} product(s) • {low_cnt} low/out-of-stock warning(s)")

    def _on_sort(self, col_id: str) -> None:
        if self._sort_col == col_id:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col_id
            self._sort_desc = False
        self._load_table()

    def _reset_filters(self) -> None:
        self._search_var.set("")
        self._category_var.set("All")
        self._low_stock_var.set(False)
        self._load_table()

    def _selected_id(self) -> Optional[int]:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select Product", "Please select a product from the table first.", parent=self)
            return None
        return int(sel[0])

    def _open_add(self) -> None:
        if not self.app.db_ready:
            self.app.open_db_setup_dialog()
            return
        cats = list_categories()
        dlg = ProductDialog(self, cats)
        self.wait_window(dlg)
        if dlg.saved:
            self.refresh()

    def _edit_selected(self) -> None:
        pid = self._selected_id()
        if pid is None:
            return
        try:
            product = get_product_by_id(pid)
            if product is None:
                messagebox.showwarning("Not Found", "Selected product no longer exists.", parent=self)
                return
            dlg = ProductDialog(self, list_categories(), product=product)
            self.wait_window(dlg)
            if dlg.saved:
                self.refresh()
        except DatabaseError as exc:
            self.app.handle_db_error(exc)

    def _delete_selected(self) -> None:
        pid = self._selected_id()
        if pid is None:
            return
        item = self.tree.item(str(pid), "values")
        name = item[1] if item else "this product"
        if not messagebox.askyesno(
            "Confirm Delete",
            f"Are you sure you want to delete '{name}'?\n\n"
            "If this product appears in historical invoices, it will be safely archived instead.",
            parent=self,
        ):
            return
        try:
            msg = delete_product(pid)
            messagebox.showinfo("Product Removed", msg, parent=self)
            self.refresh()
        except (ValidationError, DatabaseError) as exc:
            messagebox.showerror("Error", str(exc), parent=self)
