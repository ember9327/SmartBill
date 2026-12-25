"""Design system, ttk theme styling, and reusable widgets for SmartBill."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Iterable, Optional, Sequence, Tuple

# Palette: Navy primary, Blue accent, White/Off-white surfaces, Light grey borders
COLORS = {
    "navy": "#0F2942",
    "navy_dark": "#0A1C2E",
    "navy_hover": "#1A3B5C",
    "blue": "#2563EB",
    "blue_hover": "#1D4ED8",
    "blue_soft": "#EFF6FF",
    "bg": "#F4F6FA",
    "surface": "#FFFFFF",
    "surface_alt": "#F8FAFC",
    "border": "#E2E8F0",
    "border_dark": "#CBD5E1",
    "text": "#1E293B",
    "text_muted": "#64748B",
    "text_light": "#94A3B8",
    "success": "#15803D",
    "success_bg": "#DCFCE7",
    "warning": "#B45309",
    "warning_bg": "#FEF3C7",
    "danger": "#B91C1C",
    "danger_bg": "#FEE2E2",
    "info": "#0369A1",
    "info_bg": "#E0F2FE",
}

FONT_FAMILY = "Segoe UI"
FONTS = {
    "title": (FONT_FAMILY, 16, "bold"),
    "subtitle": (FONT_FAMILY, 11, "bold"),
    "section": (FONT_FAMILY, 10, "bold"),
    "body": (FONT_FAMILY, 9),
    "body_bold": (FONT_FAMILY, 9, "bold"),
    "small": (FONT_FAMILY, 8),
    "small_bold": (FONT_FAMILY, 8, "bold"),
    "kpi": (FONT_FAMILY, 17, "bold"),
    "kpi_label": (FONT_FAMILY, 8, "bold"),
    "nav": (FONT_FAMILY, 10),
    "nav_bold": (FONT_FAMILY, 10, "bold"),
    "brand": (FONT_FAMILY, 14, "bold"),
}


def apply_theme(root: tk.Tk) -> ttk.Style:
    """Configure clean modern ttk styles across all SmartBill views."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    root.configure(bg=COLORS["bg"])

    # Base frames & labels
    style.configure("TFrame", background=COLORS["bg"])
    style.configure("Card.TFrame", background=COLORS["surface"])
    style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"], font=FONTS["body"])
    style.configure("Card.TLabel", background=COLORS["surface"], foreground=COLORS["text"], font=FONTS["body"])
    style.configure("Muted.TLabel", background=COLORS["surface"], foreground=COLORS["text_muted"], font=FONTS["small"])
    style.configure("BgMuted.TLabel", background=COLORS["bg"], foreground=COLORS["text_muted"], font=FONTS["small"])

    # Primary & secondary buttons
    style.configure(
        "Primary.TButton",
        background=COLORS["blue"],
        foreground="#FFFFFF",
        font=FONTS["body_bold"],
        borderwidth=0,
        padding=(14, 7),
        focusthickness=0,
    )
    style.map(
        "Primary.TButton",
        background=[("active", COLORS["blue_hover"]), ("disabled", COLORS["border_dark"])],
        foreground=[("disabled", "#FFFFFF")],
    )

    style.configure(
        "Navy.TButton",
        background=COLORS["navy"],
        foreground="#FFFFFF",
        font=FONTS["body_bold"],
        borderwidth=0,
        padding=(14, 7),
    )
    style.map("Navy.TButton", background=[("active", COLORS["navy_hover"])])

    style.configure(
        "Secondary.TButton",
        background=COLORS["surface"],
        foreground=COLORS["text"],
        font=FONTS["body_bold"],
        borderwidth=1,
        bordercolor=COLORS["border_dark"],
        padding=(12, 6),
    )
    style.map(
        "Secondary.TButton",
        background=[("active", COLORS["surface_alt"])],
    )

    style.configure(
        "Danger.TButton",
        background=COLORS["danger"],
        foreground="#FFFFFF",
        font=FONTS["body_bold"],
        borderwidth=0,
        padding=(12, 6),
    )
    style.map("Danger.TButton", background=[("active", "#991B1B")])

    style.configure(
        "Success.TButton",
        background=COLORS["success"],
        foreground="#FFFFFF",
        font=FONTS["body_bold"],
        borderwidth=0,
        padding=(14, 7),
    )
    style.map("Success.TButton", background=[("active", "#166534")])

    # Inputs
    style.configure(
        "TEntry",
        fieldbackground=COLORS["surface"],
        foreground=COLORS["text"],
        bordercolor=COLORS["border_dark"],
        lightcolor=COLORS["border_dark"],
        darkcolor=COLORS["border_dark"],
        padding=5,
        font=FONTS["body"],
    )
    style.configure(
        "TCombobox",
        fieldbackground=COLORS["surface"],
        background=COLORS["surface"],
        foreground=COLORS["text"],
        bordercolor=COLORS["border_dark"],
        padding=4,
        font=FONTS["body"],
    )

    # Treeview tables
    style.configure(
        "Smart.Treeview",
        background=COLORS["surface"],
        fieldbackground=COLORS["surface"],
        foreground=COLORS["text"],
        borderwidth=0,
        rowheight=29,
        font=FONTS["body"],
    )
    style.configure(
        "Smart.Treeview.Heading",
        background=COLORS["navy"],
        foreground="#FFFFFF",
        font=FONTS["small_bold"],
        borderwidth=0,
        padding=(8, 7),
    )
    style.map(
        "Smart.Treeview.Heading",
        background=[("active", COLORS["navy_hover"])],
    )
    style.map(
        "Smart.Treeview",
        background=[("selected", COLORS["blue_soft"])],
        foreground=[("selected", COLORS["navy"])],
    )

    # Notebook tabs
    style.configure("TNotebook", background=COLORS["bg"], borderwidth=0)
    style.configure(
        "TNotebook.Tab",
        background=COLORS["surface_alt"],
        foreground=COLORS["text_muted"],
        font=FONTS["body_bold"],
        padding=(14, 7),
        borderwidth=1,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", COLORS["surface"])],
        foreground=[("selected", COLORS["navy"])],
    )

    # Checkbutton & Radiobutton
    style.configure("Card.TCheckbutton", background=COLORS["surface"], foreground=COLORS["text"], font=FONTS["body"])
    style.configure("Card.TRadiobutton", background=COLORS["surface"], foreground=COLORS["text"], font=FONTS["body"])

    return style


class Card(tk.Frame):
    """Clean white bordered card surface with consistent padding."""

    def __init__(self, parent, padding: int = 14, bg: str = COLORS["surface"], **kwargs):
        super().__init__(
            parent,
            bg=bg,
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            bd=0,
            **kwargs,
        )
        self.body = tk.Frame(self, bg=bg)
        self.body.pack(fill="both", expand=True, padx=padding, pady=padding)


class StatCard(tk.Frame):
    """Reusable KPI metric card with colored top accent strip."""

    def __init__(
        self,
        parent,
        title: str,
        value: str = "0",
        subtitle: str = "",
        accent: str = COLORS["blue"],
        **kwargs,
    ):
        super().__init__(
            parent,
            bg=COLORS["surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            bd=0,
            **kwargs,
        )
        tk.Frame(self, bg=accent, height=3).pack(fill="x", side="top")
        inner = tk.Frame(self, bg=COLORS["surface"])
        inner.pack(fill="both", expand=True, padx=14, pady=12)

        tk.Label(
            inner,
            text=title.upper(),
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=FONTS["kpi_label"],
            anchor="w",
        ).pack(fill="x")

        self.value_var = tk.StringVar(value=value)
        self.value_label = tk.Label(
            inner,
            textvariable=self.value_var,
            bg=COLORS["surface"],
            fg=COLORS["navy"],
            font=FONTS["kpi"],
            anchor="w",
        )
        self.value_label.pack(fill="x", pady=(4, 2))

        self.sub_var = tk.StringVar(value=subtitle)
        self.sub_label = tk.Label(
            inner,
            textvariable=self.sub_var,
            bg=COLORS["surface"],
            fg=COLORS["text_light"],
            font=FONTS["small"],
            anchor="w",
        )
        self.sub_label.pack(fill="x")

    def update_metric(self, value: str, subtitle: Optional[str] = None) -> None:
        self.value_var.set(value)
        if subtitle is not None:
            self.sub_var.set(subtitle)


def create_treeview(
    parent,
    columns: Sequence[Tuple[str, str, int, str]],
    height: int = 12,
    selectmode: str = "browse",
    on_heading_click=None,
) -> Tuple[tk.Frame, ttk.Treeview]:
    """Build a bordered Treeview with vertical/horizontal scrollbars.

    ``columns`` is a sequence of ``(col_id, heading_text, width, anchor)``.
    """
    wrapper = tk.Frame(
        parent,
        bg=COLORS["surface"],
        highlightbackground=COLORS["border"],
        highlightthickness=1,
    )
    wrapper.grid_rowconfigure(0, weight=1)
    wrapper.grid_columnconfigure(0, weight=1)

    col_ids = [c[0] for c in columns]
    tree = ttk.Treeview(
        wrapper,
        columns=col_ids,
        show="headings",
        style="Smart.Treeview",
        height=height,
        selectmode=selectmode,
    )

    for col_id, heading, width, anchor in columns:
        cmd = (lambda cid=col_id: on_heading_click(cid)) if on_heading_click else None
        tree.heading(col_id, text=heading, anchor=anchor, command=cmd if cmd else "")
        tree.column(col_id, width=width, minwidth=min(width, 55), anchor=anchor, stretch=True)

    vsb = ttk.Scrollbar(wrapper, orient="vertical", command=tree.yview)
    hsb = ttk.Scrollbar(wrapper, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

    tree.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns")
    hsb.grid(row=1, column=0, sticky="ew")

    # Standard row tags for business clarity
    tree.tag_configure("odd", background="#FFFFFF")
    tree.tag_configure("even", background="#F8FAFC")
    tree.tag_configure("low_stock", background="#FEF3C7", foreground="#92400E")
    tree.tag_configure("out_of_stock", background="#FEE2E2", foreground="#991B1B")
    tree.tag_configure("voided", background="#F1F5F9", foreground="#64748B")
    tree.tag_configure("paid", background="#FFFFFF", foreground="#15803D")
    tree.tag_configure("pending", background="#FEF2F2", foreground="#B91C1C")
    tree.tag_configure("partial", background="#FFFBEB", foreground="#B45309")

    return wrapper, tree


def center_dialog(dialog: tk.Toplevel, parent: tk.Widget, width: int, height: int) -> None:
    """Center a modal Toplevel dialog over its parent window."""
    dialog.update_idletasks()
    px = parent.winfo_rootx()
    py = parent.winfo_rooty()
    pw = parent.winfo_width()
    ph = parent.winfo_height()
    x = max(0, px + (pw - width) // 2)
    y = max(0, py + (ph - height) // 2)
    dialog.geometry(f"{width}x{height}+{x}+{y}")


def add_labeled_entry(
    parent: tk.Widget,
    row: int,
    label_text: str,
    var: tk.StringVar,
    column: int = 0,
    width: int = 28,
    show: str = "",
    colspan: int = 1,
) -> ttk.Entry:
    """Place a label above a styled ttk.Entry in a grid layout."""
    tk.Label(
        parent,
        text=label_text,
        bg=COLORS["surface"],
        fg=COLORS["text"],
        font=FONTS["small_bold"],
        anchor="w",
    ).grid(row=row * 2, column=column, columnspan=colspan, sticky="w", padx=6, pady=(6, 1))
    entry = ttk.Entry(parent, textvariable=var, width=width, show=show)
    entry.grid(row=row * 2 + 1, column=column, columnspan=colspan, sticky="ew", padx=6, pady=(0, 4))
    return entry
