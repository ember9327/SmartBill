"""Main Tkinter application shell for SmartBill."""

from __future__ import annotations

import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk
from typing import Dict, Optional

from database.db_connection import (
    DBConfig,
    DatabaseError,
    get_db_config,
    save_env_config,
    schema_is_initialized,
    test_connection,
)
from database.db_setup import initialize_database, seed_sample_data
from modules.settings import get_business_settings
from ui.backup_ui import BackupRestoreFrame
from ui.customers_ui import CustomersFrame
from ui.dashboard_ui import DashboardFrame
from ui.gst_reports_ui import GSTReportsFrame
from ui.history_ui import HistoryFrame
from ui.inventory_reports_ui import InventoryReportsFrame
from ui.inventory_ui import InventoryFrame
from ui.invoice_ui import InvoiceFrame
from ui.payments_ui import PaymentsFrame
from ui.reports_ui import ReportsFrame
from ui.settings_ui import SettingsFrame
from ui.sidebar import Sidebar
from ui.suppliers_ui import SuppliersFrame
from ui.theme import COLORS, FONTS, add_labeled_entry, apply_theme, center_dialog
from ui.whatsapp_ui import WhatsAppAIFrame

PAGE_TITLES: Dict[str, str] = {
    "dashboard": "Dashboard",
    "invoice": "Billing / Create Invoice",
    "history": "Invoice History & Audit Trail",
    "inventory": "Inventory Management",
    "customers": "Customer Management",
    "suppliers": "Supplier Management",
    "payments": "Payments & Receivables",
    "reports": "Sales Reports & Analytics",
    "inv_reports": "Inventory Reports & Stock Movements",
    "gst_reports": "GST Summary Reports",
    "whatsapp": "WhatsApp AI Automation",
    "settings": "Business Settings",
    "backup": "Backup & Restore",
}


class DatabaseConfigDialog(tk.Toplevel):
    """Friendly modal dialog to configure .env MySQL credentials and initialize schema."""

    def __init__(self, parent: tk.Widget, initial_message: str = ""):
        super().__init__(parent)
        self.title("SmartBill — MySQL Database Setup")
        self.configure(bg=COLORS["surface"])
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)
        self.result_connected = False

        cfg = get_db_config()
        self.host_var = tk.StringVar(value=cfg.host)
        self.port_var = tk.StringVar(value=str(cfg.port))
        self.user_var = tk.StringVar(value=cfg.user)
        self.password_var = tk.StringVar(value=cfg.password)
        self.db_var = tk.StringVar(value=cfg.database)
        self.seed_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value=initial_message or "Configure your local MySQL server credentials.")

        header = tk.Frame(self, bg=COLORS["navy"], height=56)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header,
            text="MySQL Database Configuration",
            bg=COLORS["navy"],
            fg="#FFFFFF",
            font=FONTS["subtitle"],
        ).pack(side="left", padx=18)

        body = tk.Frame(self, bg=COLORS["surface"])
        body.pack(fill="both", expand=True, padx=18, pady=12)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        add_labeled_entry(body, 0, "Host", self.host_var, column=0, width=22)
        add_labeled_entry(body, 0, "Port", self.port_var, column=1, width=12)
        add_labeled_entry(body, 1, "MySQL Username", self.user_var, column=0, width=22)
        add_labeled_entry(body, 1, "MySQL Password", self.password_var, column=1, width=22, show="*")
        add_labeled_entry(body, 2, "Database Name", self.db_var, column=0, colspan=2, width=40)

        ttk.Checkbutton(
            body,
            text="Insert optional sample products & customers (for demo/testing only)",
            variable=self.seed_var,
            style="Card.TCheckbutton",
        ).grid(row=6, column=0, columnspan=2, sticky="w", padx=6, pady=(6, 4))

        self.status_lbl = tk.Label(
            body,
            textvariable=self.status_var,
            bg=COLORS["surface_alt"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            wraplength=420,
            justify="left",
            anchor="w",
            padx=10,
            pady=8,
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        self.status_lbl.grid(row=7, column=0, columnspan=2, sticky="ew", padx=6, pady=(6, 10))

        btn_row = tk.Frame(body, bg=COLORS["surface"])
        btn_row.grid(row=8, column=0, columnspan=2, sticky="ew", padx=6, pady=(2, 6))

        ttk.Button(btn_row, text="Test Connection", style="Secondary.TButton", command=self._test_conn).pack(side="left")
        ttk.Button(btn_row, text="Save & Initialize DB", style="Primary.TButton", command=self._save_and_init).pack(side="right", padx=(6, 0))
        ttk.Button(btn_row, text="Close", style="Secondary.TButton", command=self.destroy).pack(side="right")

        center_dialog(self, parent, 480, 410)

    def _build_config(self) -> Optional[DBConfig]:
        try:
            port = int(self.port_var.get().strip() or "3306")
        except ValueError:
            self._set_status("Port must be a valid integer (usually 3306).", is_error=True)
            return None
        return DBConfig(
            host=self.host_var.get().strip() or "localhost",
            port=port,
            user=self.user_var.get().strip() or "root",
            password=self.password_var.get(),
            database=self.db_var.get().strip() or "smartbill_db",
        )

    def _set_status(self, message: str, is_error: bool = False, is_ok: bool = False) -> None:
        self.status_var.set(message)
        if is_error:
            self.status_lbl.configure(fg=COLORS["danger"], bg=COLORS["danger_bg"])
        elif is_ok:
            self.status_lbl.configure(fg=COLORS["success"], bg=COLORS["success_bg"])
        else:
            self.status_lbl.configure(fg=COLORS["text_muted"], bg=COLORS["surface_alt"])

    def _test_conn(self) -> None:
        cfg = self._build_config()
        if cfg is None:
            return
        ok, msg = test_connection(cfg, include_database=False)
        self._set_status(msg, is_error=not ok, is_ok=ok)

    def _save_and_init(self) -> None:
        cfg = self._build_config()
        if cfg is None:
            return
        ok, msg = test_connection(cfg, include_database=False)
        if not ok:
            self._set_status(msg, is_error=True)
            return
        try:
            save_env_config(cfg)
            init_msg = initialize_database(cfg)
            if self.seed_var.get():
                seed_msg = seed_sample_data(cfg)
                init_msg = f"{init_msg}\n{seed_msg}"
            self.result_connected = True
            self._set_status(init_msg, is_ok=True)
            messagebox.showinfo("SmartBill Setup Complete", init_msg, parent=self)
            self.destroy()
        except DatabaseError as exc:
            self._set_status(str(exc), is_error=True)


class SmartBillApp:
    """Top-level desktop window controller coordinating navigation and pages."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("SmartBill — Business Invoice & Inventory Management")
        self.root.minsize(1160, 700)
        apply_theme(self.root)

        # Open maximized where supported
        try:
            self.root.state("zoomed")
        except tk.TclError:
            self.root.geometry("1280x780")

        self.db_ready = False
        self.business_name_var = tk.StringVar(value="SmartBill Retail Store")
        self.page_title_var = tk.StringVar(value="Dashboard")
        self.date_var = tk.StringVar(value=datetime.now().strftime("%A, %d %b %Y"))

        self._build_shell()
        self._check_database_on_startup()
        self.navigate("dashboard")

    def _build_shell(self) -> None:
        # Left sidebar
        self.sidebar = Sidebar(self.root, on_navigate=self.navigate)
        self.sidebar.pack(side="left", fill="y")

        # Right area: Top bar + Content container
        right_shell = tk.Frame(self.root, bg=COLORS["bg"])
        right_shell.pack(side="right", fill="both", expand=True)

        self.topbar = tk.Frame(
            right_shell,
            bg=COLORS["surface"],
            height=62,
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        self.topbar.pack(side="top", fill="x")
        self.topbar.pack_propagate(False)

        left_tb = tk.Frame(self.topbar, bg=COLORS["surface"])
        left_tb.pack(side="left", padx=20, pady=8)
        tk.Label(
            left_tb,
            textvariable=self.page_title_var,
            bg=COLORS["surface"],
            fg=COLORS["navy"],
            font=FONTS["title"],
            anchor="w",
        ).pack(anchor="w")

        right_tb = tk.Frame(self.topbar, bg=COLORS["surface"])
        right_tb.pack(side="right", padx=20, pady=8)

        self.actions_frame = tk.Frame(right_tb, bg=COLORS["surface"])
        self.actions_frame.pack(side="left", padx=(0, 14))

        meta = tk.Frame(right_tb, bg=COLORS["surface"])
        meta.pack(side="left")
        tk.Label(
            meta,
            textvariable=self.business_name_var,
            bg=COLORS["surface"],
            fg=COLORS["navy"],
            font=FONTS["body_bold"],
            anchor="e",
        ).pack(anchor="e")
        tk.Label(
            meta,
            textvariable=self.date_var,
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="e",
        ).pack(anchor="e")

        # Warning banner shown only when MySQL is unreachable
        self.db_banner = tk.Frame(right_shell, bg=COLORS["warning_bg"], height=40)
        self.db_banner_var = tk.StringVar(value="")
        tk.Label(
            self.db_banner,
            textvariable=self.db_banner_var,
            bg=COLORS["warning_bg"],
            fg=COLORS["warning"],
            font=FONTS["small_bold"],
        ).pack(side="left", padx=18, pady=8)
        ttk.Button(
            self.db_banner,
            text="Configure MySQL",
            style="Primary.TButton",
            command=self.open_db_setup_dialog,
        ).pack(side="right", padx=14, pady=4)

        # Page content host
        self.content = tk.Frame(right_shell, bg=COLORS["bg"])
        self.content.pack(side="top", fill="both", expand=True)

        # Instantiate all 13 SmartBill AI sections
        self.pages: Dict[str, tk.Frame] = {
            "dashboard": DashboardFrame(self.content, self),
            "invoice": InvoiceFrame(self.content, self),
            "history": HistoryFrame(self.content, self),
            "inventory": InventoryFrame(self.content, self),
            "customers": CustomersFrame(self.content, self),
            "suppliers": SuppliersFrame(self.content, self),
            "payments": PaymentsFrame(self.content, self),
            "reports": ReportsFrame(self.content, self),
            "inv_reports": InventoryReportsFrame(self.content, self),
            "gst_reports": GSTReportsFrame(self.content, self),
            "whatsapp": WhatsAppAIFrame(self.content, self),
            "settings": SettingsFrame(self.content, self),
            "backup": BackupRestoreFrame(self.content, self),
        }
        self._current_key = ""

    def _check_database_on_startup(self) -> None:
        ok, msg = test_connection(include_database=True)
        if ok:
            ready, schema_msg = schema_is_initialized()
            if ready:
                self.db_ready = True
                self.sidebar.set_db_status(True, "MySQL: Connected")
                self.db_banner.pack_forget()
                self.refresh_business_header()
                return
            self.db_ready = False
            self.sidebar.set_db_status(False, "MySQL: Needs Setup")
            self.db_banner_var.set(f"Database connected, but schema is incomplete ({schema_msg}).")
            self.db_banner.pack(side="top", fill="x", before=self.content)
        else:
            self.db_ready = False
            self.sidebar.set_db_status(False, "MySQL: Disconnected")
            self.db_banner_var.set(f"Database not connected: {msg}")
            self.db_banner.pack(side="top", fill="x", before=self.content)

    def refresh_business_header(self) -> None:
        """Reload business name in the top bar from MySQL settings."""
        if not self.db_ready:
            return
        try:
            settings = get_business_settings()
            self.business_name_var.set(settings.get("business_name") or "SmartBill Retail Store")
        except DatabaseError:
            pass

    def open_db_setup_dialog(self) -> None:
        """Launch the MySQL credentials & schema initialization dialog."""
        dialog = DatabaseConfigDialog(self.root)
        self.root.wait_window(dialog)
        self._check_database_on_startup()
        if self.db_ready and self._current_key:
            self.navigate(self._current_key)

    def clear_top_actions(self) -> None:
        for child in self.actions_frame.winfo_children():
            child.destroy()

    def navigate(self, page_key: str) -> None:
        if page_key not in self.pages:
            return
        if self._current_key and self._current_key in self.pages:
            self.pages[self._current_key].pack_forget()

        self._current_key = page_key
        self.sidebar.set_active(page_key)
        self.page_title_var.set(PAGE_TITLES.get(page_key, "SmartBill"))
        self.clear_top_actions()

        frame = self.pages[page_key]
        if hasattr(frame, "populate_top_actions"):
            frame.populate_top_actions(self.actions_frame)
        frame.pack(fill="both", expand=True, padx=18, pady=14)

        if self.db_ready and hasattr(frame, "refresh"):
            frame.refresh()
        elif not self.db_ready and hasattr(frame, "show_disconnected"):
            frame.show_disconnected()

    def handle_db_error(self, exc: Exception, title: str = "Database Error") -> None:
        messagebox.showerror(title, str(exc), parent=self.root)
        self._check_database_on_startup()
