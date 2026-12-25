"""WhatsApp AI integration dashboard & authorized phone number management UI."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from database.db_connection import DatabaseError
from services.business_service import (
    add_authorized_whatsapp_number,
    list_authorized_whatsapp_numbers,
    remove_authorized_whatsapp_number,
)
from services.einvoice_service import is_irp_configured
from ui.theme import COLORS, FONTS, Card, StatCard, add_labeled_entry, create_treeview
from utils.helpers import format_datetime
from utils.validators import ValidationError
from whatsapp.gemini_service import is_gemini_configured
from whatsapp.meta_client import get_meta_config, is_meta_configured


class WhatsAppAIFrame(tk.Frame):
    """Shows real integration readiness (never fake!) and manages authorized WhatsApp numbers."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self.phone_var = tk.StringVar()
        self.label_var = tk.StringVar()
        self.role_var = tk.StringVar(value="OWNER")
        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="Refresh Status", style="Secondary.TButton", command=self.refresh).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        status_row = tk.Frame(self, bg=COLORS["bg"])
        status_row.pack(fill="x", pady=(0, 10))
        for i in range(4):
            status_row.grid_columnconfigure(i, weight=1, uniform="ws")

        self.c_meta = StatCard(status_row, "Meta Cloud API", "Checking...", "WHATSAPP_ACCESS_TOKEN", COLORS["navy"])
        self.c_meta.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        self.c_webhook = StatCard(status_row, "Webhook Security", "Checking...", "META_APP_SECRET", COLORS["blue"])
        self.c_webhook.grid(row=0, column=1, sticky="nsew", padx=3)
        self.c_gemini = StatCard(status_row, "Gemini AI API", "Checking...", "GEMINI_API_KEY", COLORS["info"])
        self.c_gemini.grid(row=0, column=2, sticky="nsew", padx=3)
        self.c_irp = StatCard(status_row, "e-Invoice IRP", "Checking...", "Rule 48(4) optional", COLORS["warning"])
        self.c_irp.grid(row=0, column=3, sticky="nsew", padx=(5, 0))

        split = tk.Frame(self, bg=COLORS["bg"])
        split.pack(fill="both", expand=True)
        split.grid_columnconfigure(0, weight=3)
        split.grid_columnconfigure(1, weight=2)
        split.grid_rowconfigure(0, weight=1)

        # Authorized numbers list
        left = Card(split, padding=14)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        hdr = tk.Frame(left.body, bg=COLORS["surface"])
        hdr.pack(fill="x", pady=(0, 8))
        tk.Label(hdr, text="Authorized WhatsApp Numbers (Multi-Business Mapped)", bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"]).pack(side="left")
        ttk.Button(hdr, text="Revoke Selected", style="Danger.TButton", command=self._revoke).pack(side="right")

        wrap, self.tree = create_treeview(
            left.body,
            columns=[
                ("phone", "Verified E.164 Phone", 145, "w"),
                ("label", "Owner / Staff", 140, "w"),
                ("role", "Role", 85, "center"),
                ("status", "Status", 80, "center"),
                ("added", "Authorized On", 130, "w"),
            ],
            height=10,
        )
        wrap.pack(fill="both", expand=True, pady=(0, 10))

        add_box = tk.Frame(left.body, bg=COLORS["surface_alt"], highlightbackground=COLORS["border"], highlightthickness=1, padx=8, pady=8)
        add_box.pack(fill="x")
        add_box.grid_columnconfigure(0, weight=1)
        add_box.grid_columnconfigure(1, weight=1)
        add_box.grid_columnconfigure(2, weight=1)
        add_labeled_entry(add_box, 0, "Phone (+91...)", self.phone_var, column=0, width=18)
        add_labeled_entry(add_box, 0, "Name / Label", self.label_var, column=1, width=18)
        tk.Label(add_box, text="Role", bg=COLORS["surface_alt"], font=FONTS["small_bold"]).grid(row=0, column=2, sticky="w", padx=6, pady=(6, 1))
        ttk.Combobox(add_box, textvariable=self.role_var, values=["OWNER", "MANAGER", "BILLER"], state="readonly", width=12).grid(row=1, column=2, sticky="ew", padx=6, pady=(0, 4))
        ttk.Button(add_box, text="+ Authorize Number", style="Primary.TButton", command=self._add_number).grid(row=2, column=0, columnspan=3, sticky="e", padx=6, pady=(4, 0))

        # Setup guide card
        right = Card(split, padding=14)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        tk.Label(right.body, text="Cloud Backend Setup Guide", bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"], anchor="w").pack(fill="x", pady=(0, 6))
        guide = (
            "1. Meta WhatsApp Cloud API:\n"
            "   Create a Meta Developer App, attach a WhatsApp Business Account, and add "
            "WHATSAPP_ACCESS_TOKEN, WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_VERIFY_TOKEN, "
            "and META_APP_SECRET to backend .env.\n\n"
            "2. Google Gemini API:\n"
            "   Add GEMINI_API_KEY to backend .env (NEVER hardcode or expose in client code).\n"
            "   Gemini only extracts intents/entities — MySQL & SmartBill billing engine "
            "always calculate prices, stock, and GST.\n\n"
            "3. Two-Step Confirmation:\n"
            "   Invoices require explicit 'CONFIRM' reply before saving to MySQL or deducting stock.\n\n"
            "4. Run Always-On FastAPI Server:\n"
            "   uvicorn whatsapp.app:app --host 0.0.0.0 --port 8000\n"
            "   Deploy over HTTPS (note: free sleeping tiers are NOT always-on!).\n\n"
            "5. Same Database:\n"
            "   Point the cloud server to a secure hosted MySQL database shared with this desktop app."
        )
        tk.Label(
            right.body, text=guide, bg=COLORS["surface"], fg=COLORS["text"],
            font=FONTS["small"], justify="left", anchor="nw", wraplength=340,
        ).pack(fill="both", expand=True)

    def show_disconnected(self) -> None:
        self._refresh_env_cards()
        for r in self.tree.get_children():
            self.tree.delete(r)

    def _refresh_env_cards(self) -> None:
        meta_ok = is_meta_configured()
        cfg = get_meta_config()
        wh_ok = bool(cfg["verify_token"] and cfg["app_secret"])
        gem_ok = is_gemini_configured()
        irp_ok = is_irp_configured()

        self.c_meta.update_metric("Configured" if meta_ok else "Awaiting Creds", "Official Graph API" if meta_ok else "Set in .env")
        self.c_webhook.update_metric("Verified" if wh_ok else "Awaiting Secret", "HMAC-SHA256 ready" if wh_ok else "Set META_APP_SECRET")
        self.c_gemini.update_metric("Configured" if gem_ok else "Awaiting Key", "Structured extraction" if gem_ok else "Set GEMINI_API_KEY")
        self.c_irp.update_metric("Configured" if irp_ok else "Not Configured", "Real IRP active" if irp_ok else "Never fabricates IRNs")

    def refresh(self) -> None:
        self._refresh_env_cards()
        if not self.app.db_ready:
            return
        try:
            rows = list_authorized_whatsapp_numbers()
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return
        for r in self.tree.get_children():
            self.tree.delete(r)
        for idx, row in enumerate(rows):
            tag = "odd" if (row["is_active"] and idx % 2 == 0) else ("even" if row["is_active"] else "voided")
            self.tree.insert(
                "", "end", iid=str(row["auth_id"]),
                values=(f"+{row['phone_e164']}", row["label"], row["role"], "Active" if row["is_active"] else "Revoked", format_datetime(row["created_at"])),
                tags=(tag,),
            )

    def _add_number(self) -> None:
        if not self.app.db_ready:
            self.app.open_db_setup_dialog()
            return
        try:
            add_authorized_whatsapp_number(1, self.phone_var.get(), self.label_var.get(), self.role_var.get())
            self.phone_var.set("")
            self.label_var.set("")
            self.refresh()
            messagebox.showinfo("Authorized", "WhatsApp number authorized for this business.", parent=self)
        except (ValidationError, DatabaseError) as exc:
            messagebox.showerror("Error", str(exc), parent=self)

    def _revoke(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        if not messagebox.askyesno("Revoke Access", "Revoke WhatsApp AI billing access for this number?", parent=self):
            return
        try:
            remove_authorized_whatsapp_number(int(sel[0]), 1)
            self.refresh()
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
