"""Business & database settings page for SmartBill."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from database.db_connection import DatabaseError, get_db_config
from modules.settings import get_business_settings, update_business_settings
from ui.theme import COLORS, FONTS, Card, add_labeled_entry
from utils.helpers import INDIAN_STATES
from utils.validators import ValidationError


class SettingsFrame(tk.Frame):
    """Configuration page for business details, GST settings, and invoice defaults."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app

        self.business_name_var = tk.StringVar()
        self.phone_var = tk.StringVar()
        self.email_var = tk.StringVar()
        self.gstin_var = tk.StringVar()
        self.state_var = tk.StringVar(value="Maharashtra")
        self.inv_prefix_var = tk.StringVar(value="SB-")
        self.rcp_prefix_var = tk.StringVar(value="RCP-")
        self.low_stock_var = tk.StringVar(value="10")
        self.round_off_var = tk.BooleanVar(value=True)
        self.db_info_var = tk.StringVar(value="")

        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="Save Settings", style="Primary.TButton", command=self._save).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        grid = tk.Frame(self, bg=COLORS["bg"])
        grid.pack(fill="both", expand=True)
        grid.grid_columnconfigure(0, weight=3)
        grid.grid_columnconfigure(1, weight=2)

        # Left Card: Business profile
        biz_card = Card(grid, padding=16)
        biz_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        tk.Label(biz_card.body, text="Business Profile & Invoice Identity", bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"], anchor="w").pack(fill="x", pady=(0, 8))

        form = tk.Frame(biz_card.body, bg=COLORS["surface"])
        form.pack(fill="both", expand=True)
        form.grid_columnconfigure(0, weight=1)
        form.grid_columnconfigure(1, weight=1)

        add_labeled_entry(form, 0, "Business Name *", self.business_name_var, column=0, colspan=2)
        add_labeled_entry(form, 1, "Phone Number", self.phone_var, column=0)
        add_labeled_entry(form, 1, "Email Address", self.email_var, column=1)
        add_labeled_entry(form, 2, "GSTIN (Optional — Format Check Only)", self.gstin_var, column=0)

        tk.Label(form, text="Business State * (Determines CGST+SGST vs IGST)", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=4, column=1, sticky="w", padx=6, pady=(6, 1))
        ttk.Combobox(form, textvariable=self.state_var, values=list(INDIAN_STATES), state="readonly").grid(row=5, column=1, sticky="ew", padx=6, pady=(0, 4))

        tk.Label(form, text="Business Address", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=6, column=0, columnspan=2, sticky="w", padx=6, pady=(6, 1))
        self.addr_text = tk.Text(form, height=3, font=FONTS["body"], relief="solid", bd=1)
        self.addr_text.grid(row=7, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 6))

        tk.Label(form, text="Default Invoice Terms & Conditions", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=8, column=0, columnspan=2, sticky="w", padx=6, pady=(6, 1))
        self.terms_text = tk.Text(form, height=4, font=FONTS["body"], relief="solid", bd=1)
        self.terms_text.grid(row=9, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 6))

        # Right column: Numbering + Database
        right_col = tk.Frame(grid, bg=COLORS["bg"])
        right_col.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        inv_card = Card(right_col, padding=16)
        inv_card.pack(fill="x", pady=(0, 12))
        tk.Label(inv_card.body, text="Invoice & Inventory Defaults", bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"], anchor="w").pack(fill="x", pady=(0, 8))

        inv_form = tk.Frame(inv_card.body, bg=COLORS["surface"])
        inv_form.pack(fill="x")
        inv_form.grid_columnconfigure(0, weight=1)
        inv_form.grid_columnconfigure(1, weight=1)

        add_labeled_entry(inv_form, 0, "Invoice Prefix *", self.inv_prefix_var, column=0)
        add_labeled_entry(inv_form, 0, "Receipt Prefix *", self.rcp_prefix_var, column=1)
        add_labeled_entry(inv_form, 1, "Default Low-Stock Threshold", self.low_stock_var, column=0, colspan=2)

        ttk.Checkbutton(
            inv_form,
            text="Round invoice grand total to nearest ₹1 (with explicit Round Off line)",
            variable=self.round_off_var,
            style="Card.TCheckbutton",
        ).grid(row=4, column=0, columnspan=2, sticky="w", padx=6, pady=(8, 6))

        ttk.Button(inv_card.body, text="Save All Settings", style="Primary.TButton", command=self._save).pack(anchor="e", pady=(8, 0))

        # Disclaimer card
        disc_card = Card(right_col, padding=14, bg=COLORS["info_bg"])
        disc_card.pack(fill="x", pady=(0, 12))
        tk.Label(
            disc_card.body,
            text="GST Calculation Notice",
            bg=COLORS["info_bg"], fg=COLORS["info"], font=FONTS["small_bold"], anchor="w",
        ).pack(fill="x")
        tk.Label(
            disc_card.body,
            text=(
                "SmartBill uses your configured state and item GST rates to split CGST+SGST "
                "(intra-state) or IGST (inter-state). It does not automatically verify GSTIN "
                "registration or statutory tax compliance."
            ),
            bg=COLORS["info_bg"], fg=COLORS["text"], font=FONTS["small"],
            wraplength=330, justify="left", anchor="w",
        ).pack(fill="x", pady=(4, 0))

        # Database card
        db_card = Card(right_col, padding=16)
        db_card.pack(fill="x")
        tk.Label(db_card.body, text="MySQL Database Connection", bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"], anchor="w").pack(fill="x", pady=(0, 6))
        tk.Label(
            db_card.body, textvariable=self.db_info_var, bg=COLORS["surface"], fg=COLORS["text_muted"],
            font=FONTS["small"], justify="left", anchor="w",
        ).pack(fill="x", pady=(0, 10))
        ttk.Button(
            db_card.body, text="Configure / Initialize MySQL",
            style="Navy.TButton", command=self.app.open_db_setup_dialog,
        ).pack(anchor="w")

    def show_disconnected(self) -> None:
        cfg = get_db_config()
        self.db_info_var.set(f"Disconnected\nTarget: {cfg.user}@{cfg.host}:{cfg.port}/{cfg.database}\n(Credentials stored in local .env file)")

    def refresh(self) -> None:
        cfg = get_db_config()
        self.db_info_var.set(
            f"Connected: {'Yes' if self.app.db_ready else 'No'}\n"
            f"Server: {cfg.host}:{cfg.port}\n"
            f"Database: {cfg.database}\n"
            f"User: {cfg.user}\n"
            "(Passwords are never hardcoded; stored in .env)"
        )
        if not self.app.db_ready:
            return
        try:
            s = get_business_settings()
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return

        self.business_name_var.set(s.get("business_name") or "")
        self.phone_var.set(s.get("phone") or "")
        self.email_var.set(s.get("email") or "")
        self.gstin_var.set(s.get("gstin") or "")
        self.state_var.set(s.get("state") or "Maharashtra")
        self.inv_prefix_var.set(s.get("invoice_prefix") or "SB-")
        self.rcp_prefix_var.set(s.get("receipt_prefix") or "RCP-")
        self.low_stock_var.set(str(s.get("default_low_stock_threshold", 10)))
        self.round_off_var.set(bool(s.get("apply_round_off", 1)))

        self.addr_text.delete("1.0", "end")
        self.addr_text.insert("1.0", s.get("address") or "")
        self.terms_text.delete("1.0", "end")
        self.terms_text.insert("1.0", s.get("default_terms") or "")

    def _save(self) -> None:
        if not self.app.db_ready:
            self.app.open_db_setup_dialog()
            return
        payload = {
            "business_name": self.business_name_var.get(),
            "phone": self.phone_var.get(),
            "email": self.email_var.get(),
            "gstin": self.gstin_var.get(),
            "state": self.state_var.get(),
            "address": self.addr_text.get("1.0", "end").strip(),
            "default_terms": self.terms_text.get("1.0", "end").strip(),
            "invoice_prefix": self.inv_prefix_var.get(),
            "receipt_prefix": self.rcp_prefix_var.get(),
            "default_low_stock_threshold": self.low_stock_var.get(),
            "apply_round_off": self.round_off_var.get(),
        }
        try:
            update_business_settings(payload)
            self.app.refresh_business_header()
            messagebox.showinfo("Settings Saved", "Business settings updated successfully.", parent=self)
        except ValidationError as exc:
            messagebox.showwarning("Validation Error", str(exc), parent=self)
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
