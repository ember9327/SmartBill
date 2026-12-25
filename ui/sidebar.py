"""Left sidebar navigation component for SmartBill AI (all 13 sections)."""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Dict, List, Tuple

from ui.theme import COLORS, FONTS

NAV_ITEMS: List[Tuple[str, str, str]] = [
    ("dashboard", "▦", "Dashboard"),
    ("invoice", "＋", "Billing / Invoice"),
    ("history", "▤", "Invoice History"),
    ("inventory", "◫", "Inventory"),
    ("customers", "☺", "Customers"),
    ("suppliers", "⛟", "Suppliers"),
    ("payments", "₹", "Payments"),
    ("reports", "▥", "Sales Reports"),
    ("inv_reports", "◧", "Inventory Reports"),
    ("gst_reports", "§", "GST Reports"),
    ("whatsapp", "◉", "WhatsApp AI"),
    ("settings", "⚙", "Business Settings"),
    ("backup", "⛁", "Backup & Restore"),
]


class Sidebar(tk.Frame):
    """Fixed navy left sidebar with SmartBill AI brand badge and 13 nav sections."""

    def __init__(self, parent, on_navigate: Callable[[str], None], width: int = 228):
        super().__init__(parent, bg=COLORS["navy"], width=width)
        self.pack_propagate(False)
        self._on_navigate = on_navigate
        self._buttons: Dict[str, Tuple[tk.Frame, tk.Frame, tk.Label, tk.Label]] = {}
        self._active_key = ""

        # Brand header
        brand_frame = tk.Frame(self, bg=COLORS["navy_dark"], height=66)
        brand_frame.pack(fill="x", side="top")
        brand_frame.pack_propagate(False)

        brand_inner = tk.Frame(brand_frame, bg=COLORS["navy_dark"])
        brand_inner.pack(fill="both", expand=True, padx=14, pady=12)

        logo_canvas = tk.Canvas(
            brand_inner, width=36, height=36, bg=COLORS["navy_dark"], highlightthickness=0
        )
        logo_canvas.pack(side="left")
        logo_canvas.create_oval(2, 2, 34, 34, fill=COLORS["blue"], outline="")
        logo_canvas.create_text(18, 18, text="SB", fill="#FFFFFF", font=(FONTS["brand"][0], 11, "bold"))

        text_box = tk.Frame(brand_inner, bg=COLORS["navy_dark"])
        text_box.pack(side="left", padx=(10, 0), fill="y")
        tk.Label(
            text_box, text="SmartBill AI",
            bg=COLORS["navy_dark"], fg="#FFFFFF", font=FONTS["brand"], anchor="w",
        ).pack(anchor="w")
        tk.Label(
            text="GST • Inventory • AI",
            bg=COLORS["navy_dark"], fg="#94A3B8", font=FONTS["small"], anchor="w",
        ).pack(anchor="w")

        # Navigation links (compact spacing so all 13 sections fit neatly at 700px+ height)
        nav_container = tk.Frame(self, bg=COLORS["navy"])
        nav_container.pack(fill="both", expand=True, pady=(8, 4))

        for key, icon, label in NAV_ITEMS:
            row = tk.Frame(nav_container, bg=COLORS["navy"], cursor="hand2")
            row.pack(fill="x", pady=0)

            accent = tk.Frame(row, bg=COLORS["navy"], width=4)
            accent.pack(side="left", fill="y")

            icon_lbl = tk.Label(
                row, text=icon, bg=COLORS["navy"], fg="#CBD5E1",
                font=(FONTS["nav"][0], 10), width=3, anchor="center", cursor="hand2",
            )
            icon_lbl.pack(side="left", pady=6, padx=(6, 1))

            text_lbl = tk.Label(
                row, text=label, bg=COLORS["navy"], fg="#E2E8F0",
                font=(FONTS["nav"][0], 9), anchor="w", cursor="hand2",
            )
            text_lbl.pack(side="left", fill="x", expand=True, pady=6)

            for widget in (row, icon_lbl, text_lbl):
                widget.bind("<Button-1>", lambda _e, k=key: self._on_navigate(k))
                widget.bind("<Enter>", lambda _e, k=key: self._on_hover(k, True))
                widget.bind("<Leave>", lambda _e, k=key: self._on_hover(k, False))

            self._buttons[key] = (row, accent, icon_lbl, text_lbl)

        # Bottom DB status strip
        footer = tk.Frame(self, bg=COLORS["navy_dark"], height=46)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        self._db_dot = tk.Canvas(footer, width=10, height=10, bg=COLORS["navy_dark"], highlightthickness=0)
        self._db_dot.pack(side="left", padx=(16, 6), pady=16)
        self._dot_id = self._db_dot.create_oval(1, 1, 9, 9, fill="#94A3B8", outline="")

        self._db_status_var = tk.StringVar(value="MySQL: Checking...")
        tk.Label(
            footer, textvariable=self._db_status_var,
            bg=COLORS["navy_dark"], fg="#CBD5E1", font=FONTS["small"], anchor="w",
        ).pack(side="left", fill="x", expand=True)

    def _on_hover(self, key: str, entering: bool) -> None:
        if key == self._active_key:
            return
        row, accent, icon_lbl, text_lbl = self._buttons[key]
        bg = COLORS["navy_hover"] if entering else COLORS["navy"]
        row.configure(bg=bg)
        accent.configure(bg=bg)
        icon_lbl.configure(bg=bg)
        text_lbl.configure(bg=bg)

    def set_active(self, key: str) -> None:
        self._active_key = key
        for btn_key, (row, accent, icon_lbl, text_lbl) in self._buttons.items():
            if btn_key == key:
                row.configure(bg=COLORS["navy_hover"])
                accent.configure(bg=COLORS["blue"])
                icon_lbl.configure(bg=COLORS["navy_hover"], fg="#FFFFFF")
                text_lbl.configure(bg=COLORS["navy_hover"], fg="#FFFFFF", font=(FONTS["nav_bold"][0], 9, "bold"))
            else:
                row.configure(bg=COLORS["navy"])
                accent.configure(bg=COLORS["navy"])
                icon_lbl.configure(bg=COLORS["navy"], fg="#CBD5E1")
                text_lbl.configure(bg=COLORS["navy"], fg="#E2E8F0", font=(FONTS["nav"][0], 9))

    def set_db_status(self, connected: bool, label: str = "") -> None:
        color = "#22C55E" if connected else "#EF4444"
        self._db_dot.itemconfigure(self._dot_id, fill=color)
        self._db_status_var.set(label or ("MySQL: Connected" if connected else "MySQL: Disconnected"))
