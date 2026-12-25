"""Entry point for SmartBill — Business Invoice & Inventory Management System."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

from ui.main_window import SmartBillApp
from utils.helpers import ensure_export_dirs


def main() -> None:
    """Launch the SmartBill desktop GUI."""
    ensure_export_dirs()
    root = tk.Tk()
    try:
        SmartBillApp(root)
        root.mainloop()
    except Exception as exc:
        messagebox.showerror("SmartBill Fatal Error", f"An unexpected error occurred:\n{exc}")
        raise


if __name__ == "__main__":
    main()
