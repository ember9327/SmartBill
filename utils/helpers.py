"""Shared formatting, filesystem, and domain constants for SmartBill."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Union

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = PROJECT_ROOT / "assets"
EXPORTS_DIR = PROJECT_ROOT / "exports"
INVOICES_DIR = EXPORTS_DIR / "invoices"
RECEIPTS_DIR = EXPORTS_DIR / "receipts"
REPORTS_DIR = EXPORTS_DIR / "reports"

PAYMENT_METHODS = ("Cash", "UPI", "Card", "Bank Transfer")
PAYMENT_STATUSES = ("Paid", "Pending", "Partially Paid")
COMMON_GST_RATES = ("0", "5", "12", "18", "28")

INDIAN_STATES = (
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Delhi",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jammu and Kashmir",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Ladakh",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Puducherry",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
)

DEFAULT_CATEGORIES = (
    "General",
    "Stationery",
    "Electronics",
    "Grocery",
    "Clothing",
    "Hardware",
    "Home & Kitchen",
    "Personal Care",
    "Books",
    "Services",
)


def ensure_export_dirs() -> None:
    """Create export folders if they do not already exist."""
    for folder in (ASSETS_DIR, INVOICES_DIR, RECEIPTS_DIR, REPORTS_DIR):
        folder.mkdir(parents=True, exist_ok=True)


def format_currency(amount: Union[Decimal, float, int, str, None], symbol: str = "₹") -> str:
    """Format a monetary value using standard Indian comma grouping."""
    if amount is None:
        val = Decimal("0.00")
    else:
        val = Decimal(str(amount)).quantize(Decimal("0.01"))

    sign = "-" if val < 0 else ""
    abs_val = abs(val)
    int_part, frac_part = f"{abs_val:.2f}".split(".")

    if len(int_part) > 3:
        last_three = int_part[-3:]
        rest = int_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        int_formatted = ",".join(reversed(groups)) + "," + last_three
    else:
        int_formatted = int_part

    return f"{sign}{symbol}{int_formatted}.{frac_part}"


def format_currency_ascii(amount: Union[Decimal, float, int, str, None]) -> str:
    """Format money as ``Rs. 1,234.50`` for PDFs whose core font lacks the ₹ glyph."""
    return format_currency(amount, symbol="Rs. ")


def format_date(value: Union[datetime, date, str, None], fmt: str = "%d %b %Y") -> str:
    """Format a date/datetime value consistently for UI tables and PDFs."""
    if value is None:
        return "-"
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    return value.strftime(fmt)


def format_datetime(value: Union[datetime, date, str, None], fmt: str = "%d %b %Y, %I:%M %p") -> str:
    """Format a datetime value cleanly."""
    return format_date(value, fmt=fmt)


def sanitize_filename(name: str) -> str:
    """Remove characters disallowed in Windows/POSIX file names."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name.strip())
    return cleaned.strip("._ ") or "document"


def ensure_unique_path(path: Path) -> Path:
    """Never silently overwrite an existing file; append ``_copy_N`` if taken."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        return path
    counter = 2
    while True:
        candidate = path.with_name(f"{path.stem}_copy_{counter}{path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def open_file_with_default_app(file_path: Union[str, Path]) -> None:
    """Open a generated PDF or CSV file in the OS default viewer."""
    target = str(Path(file_path).resolve())
    if not os.path.exists(target):
        raise FileNotFoundError(f"File not found: {target}")
    if sys.platform.startswith("win"):
        os.startfile(target)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        try:
            subprocess.Popen(["xdg-open", target])
        except OSError:
            # No file opener installed (slim server image): the file is saved, so say where.
            from tkinter import messagebox

            messagebox.showinfo("File saved", f"Saved, but it cannot be opened here:\n{target}")


def normalize_state(state: Optional[str]) -> str:
    """Normalize state name for intra-state vs inter-state comparison."""
    return (state or "").strip().lower()
