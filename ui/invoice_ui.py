"""Intuitive invoice generator UI with live Decimal GST calculation and PDF export."""

from __future__ import annotations

import tkinter as tk
from decimal import Decimal
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Dict, List, Optional

from database.db_connection import DatabaseError
from modules.customers import list_customers
from modules.inventory import list_products
from modules.invoice_service import create_invoice, peek_next_invoice_number
from modules.settings import get_business_settings
from ui.theme import COLORS, FONTS, Card, create_treeview
from utils.calculations import InvoiceLineInput, calculate_invoice, determine_tax_type
from utils.helpers import (
    INDIAN_STATES,
    INVOICES_DIR,
    PAYMENT_METHODS,
    PAYMENT_STATUSES,
    RECEIPTS_DIR,
    format_currency,
    open_file_with_default_app,
    sanitize_filename,
)
from utils.pdf_generator import generate_invoice_pdf, generate_receipt_pdf
from utils.validators import ValidationError, parse_decimal, parse_positive_int


class InvoiceFrame(tk.Frame):
    """Invoice builder supporting walk-in/registered customers, multi-item cart, GST & PDF."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._products: List[Dict[str, Any]] = []
        self._customers: List[Dict[str, Any]] = []
        self._product_map: Dict[str, Dict[str, Any]] = {}
        self._customer_map: Dict[str, Dict[str, Any]] = {}
        self._cart: List[Dict[str, Any]] = []
        self._settings: Dict[str, Any] = {"state": "Maharashtra", "apply_round_off": 1}
        self._last_saved_invoice: Optional[Dict[str, Any]] = None

        # Vars
        self.next_inv_var = tk.StringVar(value="—")
        self.cust_mode_var = tk.StringVar(value="walk_in")
        self.cust_combo_var = tk.StringVar()
        self.wc_name_var = tk.StringVar(value="Walk-in Customer")
        self.wc_phone_var = tk.StringVar()
        self.wc_email_var = tk.StringVar()
        self.wc_state_var = tk.StringVar(value="Maharashtra")

        self.prod_search_var = tk.StringVar()
        self.prod_combo_var = tk.StringVar()
        self.prod_qty_var = tk.StringVar(value="1")

        self.disc_mode_var = tk.StringVar(value="flat")
        self.disc_val_var = tk.StringVar(value="0")
        self.round_off_var = tk.BooleanVar(value=True)
        self.pay_method_var = tk.StringVar(value="Cash")
        self.pay_status_var = tk.StringVar(value="Paid")
        self.amount_paid_var = tk.StringVar(value="0.00")

        # Summary display vars
        self.tax_type_var = tk.StringVar(value="Intra-State (CGST + SGST)")
        self.sum_subtotal_var = tk.StringVar(value="₹0.00")
        self.sum_disc_var = tk.StringVar(value="-₹0.00")
        self.sum_taxable_var = tk.StringVar(value="₹0.00")
        self.sum_cgst_var = tk.StringVar(value="₹0.00")
        self.sum_sgst_var = tk.StringVar(value="₹0.00")
        self.sum_igst_var = tk.StringVar(value="₹0.00")
        self.sum_round_var = tk.StringVar(value="₹0.00")
        self.sum_grand_var = tk.StringVar(value="₹0.00")
        self.sum_balance_var = tk.StringVar(value="₹0.00")
        self._last_grand_total = Decimal("0.00")

        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="Clear Draft", style="Secondary.TButton", command=self._clear_form).pack(side="left", padx=4)
        ttk.Button(container, text="Refresh Stock", style="Secondary.TButton", command=self.refresh).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        root_grid = tk.Frame(self, bg=COLORS["bg"])
        root_grid.pack(fill="both", expand=True)
        root_grid.grid_columnconfigure(0, weight=7)
        root_grid.grid_columnconfigure(1, weight=3)
        root_grid.grid_rowconfigure(0, weight=1)

        # ---------------- LEFT COLUMN: Customer + Product Picker + Cart ----------------
        left_col = tk.Frame(root_grid, bg=COLORS["bg"])
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        # Customer card
        cust_card = Card(left_col, padding=12)
        cust_card.pack(fill="x", pady=(0, 10))

        chdr = tk.Frame(cust_card.body, bg=COLORS["surface"])
        chdr.pack(fill="x", pady=(0, 6))
        tk.Label(chdr, text="Customer Details", bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"]).pack(side="left")
        badge = tk.Label(
            chdr, textvariable=self.next_inv_var, bg=COLORS["blue_soft"], fg=COLORS["blue"],
            font=FONTS["small_bold"], padx=10, pady=3,
        )
        badge.pack(side="right")

        mode_row = tk.Frame(cust_card.body, bg=COLORS["surface"])
        mode_row.pack(fill="x", pady=(0, 6))
        ttk.Radiobutton(
            mode_row, text="Walk-in Customer", variable=self.cust_mode_var, value="walk_in",
            style="Card.TRadiobutton", command=self._toggle_customer_mode,
        ).pack(side="left", padx=(0, 16))
        ttk.Radiobutton(
            mode_row, text="Registered Customer", variable=self.cust_mode_var, value="registered",
            style="Card.TRadiobutton", command=self._toggle_customer_mode,
        ).pack(side="left")

        # Registered picker frame
        self.reg_frame = tk.Frame(cust_card.body, bg=COLORS["surface"])
        tk.Label(self.reg_frame, text="Select Customer:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 6))
        self.cust_combo = ttk.Combobox(self.reg_frame, textvariable=self.cust_combo_var, state="readonly", width=48)
        self.cust_combo.pack(side="left", fill="x", expand=True)
        self.cust_combo.bind("<<ComboboxSelected>>", lambda _e: self._recalculate())

        # Walk-in fields frame
        self.wc_frame = tk.Frame(cust_card.body, bg=COLORS["surface"])
        for i in range(4):
            self.wc_frame.grid_columnconfigure(i, weight=1)
        tk.Label(self.wc_frame, text="Name", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=0, column=0, sticky="w", padx=3)
        tk.Label(self.wc_frame, text="Phone", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=0, column=1, sticky="w", padx=3)
        tk.Label(self.wc_frame, text="Email", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=0, column=2, sticky="w", padx=3)
        tk.Label(self.wc_frame, text="State", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=0, column=3, sticky="w", padx=3)
        ttk.Entry(self.wc_frame, textvariable=self.wc_name_var).grid(row=1, column=0, sticky="ew", padx=3, pady=2)
        ttk.Entry(self.wc_frame, textvariable=self.wc_phone_var).grid(row=1, column=1, sticky="ew", padx=3, pady=2)
        ttk.Entry(self.wc_frame, textvariable=self.wc_email_var).grid(row=1, column=2, sticky="ew", padx=3, pady=2)
        wc_state_cb = ttk.Combobox(self.wc_frame, textvariable=self.wc_state_var, values=list(INDIAN_STATES), state="readonly")
        wc_state_cb.grid(row=1, column=3, sticky="ew", padx=3, pady=2)
        wc_state_cb.bind("<<ComboboxSelected>>", lambda _e: self._recalculate())
        self.wc_frame.pack(fill="x")

        # Product picker card
        pick_card = Card(left_col, padding=12)
        pick_card.pack(fill="x", pady=(0, 10))
        tk.Label(pick_card.body, text="Add Products from Inventory", bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"], anchor="w").pack(fill="x", pady=(0, 6))

        prow = tk.Frame(pick_card.body, bg=COLORS["surface"])
        prow.pack(fill="x")
        tk.Label(prow, text="Filter:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        filter_entry = ttk.Entry(prow, textvariable=self.prod_search_var, width=16)
        filter_entry.pack(side="left", padx=(0, 8))
        filter_entry.bind("<KeyRelease>", lambda _e: self._filter_products_dropdown())

        self.prod_combo = ttk.Combobox(prow, textvariable=self.prod_combo_var, state="readonly", width=36)
        self.prod_combo.pack(side="left", fill="x", expand=True, padx=(0, 8))

        tk.Label(prow, text="Qty:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        qty_entry = ttk.Entry(prow, textvariable=self.prod_qty_var, width=6)
        qty_entry.pack(side="left", padx=(0, 8))
        qty_entry.bind("<Return>", lambda _e: self._add_to_cart())

        ttk.Button(prow, text="+ Add Item", style="Navy.TButton", command=self._add_to_cart).pack(side="left")

        # Cart table card
        cart_card = Card(left_col, padding=12)
        cart_card.pack(fill="both", expand=True)

        cart_hdr = tk.Frame(cart_card.body, bg=COLORS["surface"])
        cart_hdr.pack(fill="x", pady=(0, 6))
        tk.Label(cart_hdr, text="Invoice Line Items", bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"]).pack(side="left")
        ttk.Button(cart_hdr, text="Remove Selected", style="Danger.TButton", command=self._remove_cart_item).pack(side="right")

        wrap, self.cart_tree = create_treeview(
            cart_card.body,
            columns=[
                ("code", "Code", 78, "w"),
                ("name", "Product", 185, "w"),
                ("qty", "Qty", 50, "e"),
                ("rate", "Unit ₹", 85, "e"),
                ("taxable", "Taxable ₹", 92, "e"),
                ("gst", "GST%", 56, "e"),
                ("tax", "GST ₹", 80, "e"),
                ("total", "Line Total", 96, "e"),
            ],
            height=11,
        )
        wrap.pack(fill="both", expand=True)

        notes_row = tk.Frame(cart_card.body, bg=COLORS["surface"])
        notes_row.pack(fill="x", pady=(8, 0))
        tk.Label(notes_row, text="Invoice Notes (optional):", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(anchor="w")
        self.notes_entry = ttk.Entry(notes_row)
        self.notes_entry.pack(fill="x", pady=(2, 0))

        # ---------------- RIGHT COLUMN: Summary, Discount, Payment, Actions ----------------
        right_col = Card(root_grid, padding=14)
        right_col.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        tk.Label(right_col.body, text="Invoice Summary", bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"], anchor="w").pack(fill="x")
        tk.Label(
            right_col.body, textvariable=self.tax_type_var, bg=COLORS["info_bg"], fg=COLORS["info"],
            font=FONTS["small_bold"], padx=8, pady=4, anchor="center",
        ).pack(fill="x", pady=(6, 10))

        # Discount controls
        disc_box = tk.Frame(right_col.body, bg=COLORS["surface_alt"], highlightbackground=COLORS["border"], highlightthickness=1, padx=8, pady=7)
        disc_box.pack(fill="x", pady=(0, 8))
        tk.Label(disc_box, text="DISCOUNT", bg=COLORS["surface_alt"], fg=COLORS["text_muted"], font=FONTS["kpi_label"], anchor="w").pack(fill="x")
        drow = tk.Frame(disc_box, bg=COLORS["surface_alt"])
        drow.pack(fill="x", pady=(3, 0))
        ttk.Radiobutton(drow, text="Flat ₹", variable=self.disc_mode_var, value="flat", command=self._recalculate).pack(side="left")
        ttk.Radiobutton(drow, text="Percent %", variable=self.disc_mode_var, value="percent", command=self._recalculate).pack(side="left", padx=(6, 8))
        disc_entry = ttk.Entry(drow, textvariable=self.disc_val_var, width=9)
        disc_entry.pack(side="right")
        disc_entry.bind("<KeyRelease>", lambda _e: self._recalculate())

        ttk.Checkbutton(
            right_col.body, text="Round off to nearest ₹1", variable=self.round_off_var,
            style="Card.TCheckbutton", command=self._recalculate,
        ).pack(anchor="w", pady=(0, 6))

        # Exact monetary breakdown
        totals = tk.Frame(right_col.body, bg=COLORS["surface"])
        totals.pack(fill="x", pady=(0, 8))
        totals.grid_columnconfigure(1, weight=1)

        def add_sum_row(r: int, label: str, var: tk.StringVar, bold: bool = False, color: str = COLORS["text"]):
            f = FONTS["body_bold"] if bold else FONTS["body"]
            tk.Label(totals, text=label, bg=COLORS["surface"], fg=COLORS["text_muted"] if not bold else color, font=f, anchor="w").grid(row=r, column=0, sticky="w", pady=2)
            tk.Label(totals, textvariable=var, bg=COLORS["surface"], fg=color, font=f, anchor="e").grid(row=r, column=1, sticky="e", pady=2)

        add_sum_row(0, "Subtotal", self.sum_subtotal_var)
        add_sum_row(1, "Discount", self.sum_disc_var)
        add_sum_row(2, "Taxable Value", self.sum_taxable_var)
        add_sum_row(3, "CGST", self.sum_cgst_var)
        add_sum_row(4, "SGST", self.sum_sgst_var)
        add_sum_row(5, "IGST", self.sum_igst_var)
        add_sum_row(6, "Round Off", self.sum_round_var)

        grand_bar = tk.Frame(right_col.body, bg=COLORS["navy"], padx=10, pady=8)
        grand_bar.pack(fill="x", pady=(4, 10))
        tk.Label(grand_bar, text="GRAND TOTAL", bg=COLORS["navy"], fg="#CBD5E1", font=FONTS["small_bold"]).pack(side="left")
        tk.Label(grand_bar, textvariable=self.sum_grand_var, bg=COLORS["navy"], fg="#FFFFFF", font=FONTS["subtitle"]).pack(side="right")

        # Payment controls
        pgrid = tk.Frame(right_col.body, bg=COLORS["surface"])
        pgrid.pack(fill="x", pady=(0, 6))
        pgrid.grid_columnconfigure(0, weight=1)
        pgrid.grid_columnconfigure(1, weight=1)

        tk.Label(pgrid, text="Payment Method", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=0, column=0, sticky="w", padx=2)
        tk.Label(pgrid, text="Payment Status", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=0, column=1, sticky="w", padx=2)
        ttk.Combobox(pgrid, textvariable=self.pay_method_var, values=list(PAYMENT_METHODS), state="readonly").grid(row=1, column=0, sticky="ew", padx=2, pady=(1, 6))
        st_cb = ttk.Combobox(pgrid, textvariable=self.pay_status_var, values=list(PAYMENT_STATUSES), state="readonly")
        st_cb.grid(row=1, column=1, sticky="ew", padx=2, pady=(1, 6))
        st_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_payment_status_change())

        tk.Label(pgrid, text="Amount Paid (₹)", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=2, column=0, sticky="w", padx=2)
        tk.Label(pgrid, text="Balance Due", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=2, column=1, sticky="e", padx=2)
        self.paid_entry = ttk.Entry(pgrid, textvariable=self.amount_paid_var)
        self.paid_entry.grid(row=3, column=0, sticky="ew", padx=2, pady=(1, 4))
        self.paid_entry.bind("<KeyRelease>", lambda _e: self._update_balance_only())
        tk.Label(pgrid, textvariable=self.sum_balance_var, bg=COLORS["surface"], fg=COLORS["danger"], font=FONTS["body_bold"], anchor="e").grid(row=3, column=1, sticky="e", padx=2)

        # Action buttons
        ttk.Button(right_col.body, text="Save Invoice & Generate PDF", style="Primary.TButton", command=lambda: self._submit(save_pdf=True)).pack(fill="x", pady=(10, 5))
        ttk.Button(right_col.body, text="Save Invoice Only", style="Success.TButton", command=lambda: self._submit(save_pdf=False)).pack(fill="x", pady=(0, 8))

        tk.Label(
            right_col.body,
            text="Inventory is deducted inside a MySQL transaction only after invoice save succeeds.",
            bg=COLORS["surface"], fg=COLORS["text_muted"], font=FONTS["small"], wraplength=260, justify="center",
        ).pack(fill="x", pady=(2, 0))

    def _toggle_customer_mode(self) -> None:
        if self.cust_mode_var.get() == "registered":
            self.wc_frame.pack_forget()
            self.reg_frame.pack(fill="x")
        else:
            self.reg_frame.pack_forget()
            self.wc_frame.pack(fill="x")
        self._recalculate()

    def show_disconnected(self) -> None:
        self.next_inv_var.set("MySQL Disconnected")
        self._products = []
        self._customers = []
        self.prod_combo.configure(values=[])
        self.cust_combo.configure(values=[])

    def refresh(self) -> None:
        if not self.app.db_ready:
            self.show_disconnected()
            return
        try:
            self._settings = get_business_settings()
            self._products = list_products(sort_by="product_name")
            self._customers = list_customers()
            next_no = peek_next_invoice_number()
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return

        self.next_inv_var.set(f"Next: {next_no}")
        self.round_off_var.set(bool(self._settings.get("apply_round_off", 1)))
        if not self.wc_state_var.get():
            self.wc_state_var.set(self._settings.get("state") or "Maharashtra")

        self._customer_map = {}
        cust_labels = []
        for c in self._customers:
            lbl = f"{c['customer_code']} — {c['customer_name']}" + (f" ({c['phone']})" if c.get("phone") else "")
            self._customer_map[lbl] = c
            cust_labels.append(lbl)
        self.cust_combo.configure(values=cust_labels)

        self._filter_products_dropdown()
        self._recalculate()

    def _filter_products_dropdown(self) -> None:
        query = self.prod_search_var.get().strip().lower()
        self._product_map = {}
        labels = []
        for p in self._products:
            if query and query not in p["product_name"].lower() and query not in p["product_code"].lower():
                continue
            lbl = f"{p['product_code']} | {p['product_name']} | ₹{p['selling_price']} | GST {p['gst_rate']}% | Stock: {p['quantity']}"
            self._product_map[lbl] = p
            labels.append(lbl)
        self.prod_combo.configure(values=labels)
        if labels and self.prod_combo_var.get() not in labels:
            self.prod_combo_var.set(labels[0])

    def _get_customer_state(self) -> str:
        if self.cust_mode_var.get() == "registered":
            cust = self._customer_map.get(self.cust_combo_var.get())
            if cust and cust.get("state"):
                return cust["state"]
            return self._settings.get("state") or "Maharashtra"
        return self.wc_state_var.get() or self._settings.get("state") or "Maharashtra"

    def _add_to_cart(self) -> None:
        if not self.app.db_ready:
            self.app.open_db_setup_dialog()
            return
        prod = self._product_map.get(self.prod_combo_var.get())
        if prod is None:
            messagebox.showinfo("Select Product", "Please pick a product from the dropdown.", parent=self)
            return
        try:
            qty = parse_positive_int(self.prod_qty_var.get(), "Quantity", min_value=1)
        except ValidationError as exc:
            messagebox.showwarning("Invalid Quantity", str(exc), parent=self)
            return

        available = int(prod["quantity"])
        existing = next((c for c in self._cart if c["product_id"] == prod["product_id"]), None)
        new_qty = (existing["quantity"] + qty) if existing else qty
        if new_qty > available:
            messagebox.showwarning(
                "Insufficient Stock",
                f"Cannot add {qty} more unit(s) of '{prod['product_name']}'.\n"
                f"Available stock: {available}, already in cart: {existing['quantity'] if existing else 0}.",
                parent=self,
            )
            return

        if existing:
            existing["quantity"] = new_qty
        else:
            self._cart.append({
                "product_id": int(prod["product_id"]),
                "product_code": prod["product_code"],
                "product_name": prod["product_name"],
                "category": prod["category"],
                "description": prod.get("description") or "",
                "quantity": qty,
                "unit_price": Decimal(str(prod["selling_price"])),
                "gst_rate": Decimal(str(prod["gst_rate"])),
                "available_stock": available,
            })

        self.prod_qty_var.set("1")
        self._recalculate()

    def _remove_cart_item(self) -> None:
        sel = self.cart_tree.selection()
        if not sel:
            return
        pid = int(sel[0])
        self._cart = [item for item in self._cart if item["product_id"] != pid]
        self._recalculate()

    def _on_payment_status_change(self) -> None:
        status = self.pay_status_var.get()
        if status == "Paid":
            self.amount_paid_var.set(f"{self._last_grand_total:.2f}")
        elif status == "Pending":
            self.amount_paid_var.set("0.00")
        self._update_balance_only()

    def _update_balance_only(self) -> None:
        try:
            paid = parse_decimal(self.amount_paid_var.get() or "0", "Amount paid", min_value=Decimal("0"))
        except ValidationError:
            self.sum_balance_var.set("Invalid")
            return
        bal = max(Decimal("0.00"), self._last_grand_total - paid)
        self.sum_balance_var.set(format_currency(bal))

    def _recalculate(self) -> None:
        for row in self.cart_tree.get_children():
            self.cart_tree.delete(row)

        biz_state = self._settings.get("state") or "Maharashtra"
        cust_state = self._get_customer_state()
        tax_type = determine_tax_type(biz_state, cust_state)
        self.tax_type_var.set(
            "Intra-State Supply (CGST + SGST)" if tax_type == "INTRA_STATE" else "Inter-State Supply (IGST)"
        )

        if not self._cart:
            for var in (
                self.sum_subtotal_var, self.sum_taxable_var, self.sum_cgst_var,
                self.sum_sgst_var, self.sum_igst_var, self.sum_round_var,
                self.sum_grand_var, self.sum_balance_var,
            ):
                var.set("₹0.00")
            self.sum_disc_var.set("-₹0.00")
            self._last_grand_total = Decimal("0.00")
            if self.pay_status_var.get() in ("Paid", "Pending"):
                self.amount_paid_var.set("0.00")
            return

        disc_raw = (self.disc_val_var.get() or "0").strip()
        try:
            disc_val = Decimal(disc_raw) if disc_raw else Decimal("0")
        except Exception:
            disc_val = Decimal("0")

        disc_flat = disc_val if self.disc_mode_var.get() == "flat" else Decimal("0")
        disc_pct = disc_val if self.disc_mode_var.get() == "percent" else Decimal("0")

        lines = [
            InvoiceLineInput(
                product_id=c["product_id"],
                product_code=c["product_code"],
                product_name=c["product_name"],
                category=c["category"],
                description=c["description"],
                quantity=c["quantity"],
                unit_price=c["unit_price"],
                gst_rate=c["gst_rate"],
            )
            for c in self._cart
        ]

        try:
            calc = calculate_invoice(
                lines=lines,
                business_state=biz_state,
                customer_state=cust_state,
                discount_amount=disc_flat,
                discount_percent=disc_pct,
                apply_round_off=self.round_off_var.get(),
                amount_paid=Decimal("0"),
            )
        except ValidationError:
            return

        for idx, ln in enumerate(calc.items):
            tag = "odd" if idx % 2 == 0 else "even"
            self.cart_tree.insert(
                "", "end",
                iid=str(ln.product_id),
                values=(
                    ln.product_code,
                    ln.product_name,
                    ln.quantity,
                    format_currency(ln.unit_price),
                    format_currency(ln.taxable_value),
                    f"{ln.gst_rate:.1f}%",
                    format_currency(ln.line_tax_total),
                    format_currency(ln.line_total),
                ),
                tags=(tag,),
            )

        self.sum_subtotal_var.set(format_currency(calc.subtotal))
        self.sum_disc_var.set(f"-{format_currency(calc.discount_amount)}")
        self.sum_taxable_var.set(format_currency(calc.taxable_amount))
        self.sum_cgst_var.set(format_currency(calc.cgst_total))
        self.sum_sgst_var.set(format_currency(calc.sgst_total))
        self.sum_igst_var.set(format_currency(calc.igst_total))
        self.sum_round_var.set(format_currency(calc.round_off))
        self.sum_grand_var.set(format_currency(calc.grand_total))
        self._last_grand_total = calc.grand_total

        if self.pay_status_var.get() == "Paid":
            self.amount_paid_var.set(f"{calc.grand_total:.2f}")
        elif self.pay_status_var.get() == "Pending":
            self.amount_paid_var.set("0.00")
        self._update_balance_only()

    def _submit(self, save_pdf: bool = True) -> None:
        if not self.app.db_ready:
            self.app.open_db_setup_dialog()
            return
        if not self._cart:
            messagebox.showwarning("Empty Invoice", "Add at least one product before saving the invoice.", parent=self)
            return

        customer_id: Optional[int] = None
        walk_in: Optional[Dict[str, str]] = None
        if self.cust_mode_var.get() == "registered":
            cust = self._customer_map.get(self.cust_combo_var.get())
            if cust is None:
                messagebox.showwarning("Select Customer", "Please choose a registered customer or switch to Walk-in.", parent=self)
                return
            customer_id = int(cust["customer_id"])
        else:
            walk_in = {
                "customer_name": self.wc_name_var.get(),
                "phone": self.wc_phone_var.get(),
                "email": self.wc_email_var.get(),
                "state": self.wc_state_var.get(),
            }

        try:
            disc_val = parse_decimal(self.disc_val_var.get() or "0", "Discount", min_value=Decimal("0"))
            paid_val = parse_decimal(self.amount_paid_var.get() or "0", "Amount paid", min_value=Decimal("0"))
            disc_flat = disc_val if self.disc_mode_var.get() == "flat" else Decimal("0")
            disc_pct = disc_val if self.disc_mode_var.get() == "percent" else Decimal("0")

            saved = create_invoice(
                items=[{"product_id": c["product_id"], "quantity": c["quantity"]} for c in self._cart],
                customer_id=customer_id,
                walk_in_customer=walk_in,
                discount_amount=disc_flat,
                discount_percent=disc_pct,
                payment_method=self.pay_method_var.get(),
                amount_paid=paid_val,
                payment_status_override=self.pay_status_var.get(),
                notes=self.notes_entry.get(),
                apply_round_off=self.round_off_var.get(),
            )
        except ValidationError as exc:
            messagebox.showwarning("Validation Error", str(exc), parent=self)
            return
        except DatabaseError as exc:
            self.app.handle_db_error(exc, title="Invoice Save Failed (Rolled Back)")
            return

        self._last_saved_invoice = saved
        summary_msg = (
            f"Invoice {saved['invoice_number']} created successfully!\n\n"
            f"Grand Total: {format_currency(saved['grand_total'])}\n"
            f"Amount Paid: {format_currency(saved['amount_paid'])}\n"
            f"Balance Due: {format_currency(saved['balance_due'])}\n"
            f"Status: {saved['payment_status']}"
        )

        if save_pdf:
            self._offer_save_pdfs(saved)
        else:
            messagebox.showinfo("Invoice Created", summary_msg, parent=self)

        self._clear_form()
        self.refresh()

    def _offer_save_pdfs(self, invoice: Dict[str, Any]) -> None:
        try:
            INVOICES_DIR.mkdir(parents=True, exist_ok=True)
            chosen_folder = filedialog.askdirectory(
                title="Choose folder to save Invoice PDF (Cancel for default exports/invoices)",
                initialdir=str(INVOICES_DIR),
                parent=self,
            )
            inv_dir = Path(chosen_folder) if chosen_folder else INVOICES_DIR
            inv_path = generate_invoice_pdf(
                invoice, self._settings,
                output_path=inv_dir / f"Invoice_{sanitize_filename(invoice['invoice_number'])}.pdf",
            )

            receipt_path: Optional[Path] = None
            init_pay = invoice.get("initial_payment")
            if init_pay and messagebox.askyesno(
                "Generate Payment Receipt?",
                f"Invoice {invoice['invoice_number']} saved.\n\n"
                f"A payment of {format_currency(init_pay['amount_received'])} was recorded "
                f"(Receipt {init_pay['receipt_number']}). Generate PDF receipt too?",
                parent=self,
            ):
                rcp_dir = Path(chosen_folder) if chosen_folder else RECEIPTS_DIR
                rcp_dir.mkdir(parents=True, exist_ok=True)
                receipt_path = generate_receipt_pdf(
                    init_pay, invoice, self._settings,
                    output_path=rcp_dir / f"Receipt_{sanitize_filename(init_pay['receipt_number'])}.pdf",
                )

            msg = f"Invoice PDF saved to:\n{inv_path}"
            if receipt_path:
                msg += f"\n\nReceipt PDF saved to:\n{receipt_path}"
            if messagebox.askyesno("PDF Ready", msg + "\n\nOpen generated PDF now?", parent=self):
                open_file_with_default_app(inv_path)
                if receipt_path:
                    open_file_with_default_app(receipt_path)
        except Exception as exc:
            messagebox.showerror(
                "PDF Generation Error",
                f"Invoice {invoice['invoice_number']} was saved safely in MySQL, "
                f"but PDF generation failed:\n{exc}",
                parent=self,
            )

    def _clear_form(self) -> None:
        self._cart.clear()
        self.disc_val_var.set("0")
        self.wc_name_var.set("Walk-in Customer")
        self.wc_phone_var.set("")
        self.wc_email_var.set("")
        self.notes_entry.delete(0, "end")
        self.pay_status_var.set("Paid")
        self.amount_paid_var.set("0.00")
        self._recalculate()
