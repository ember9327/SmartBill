"""Domain constants for SmartBill AI (Indian GST codes, document types, UOMs)."""

from __future__ import annotations

from datetime import date
from typing import Dict, Tuple

# Official Indian GST State / UT names mapped to 2-digit state codes
GST_STATE_CODES: Dict[str, str] = {
    "Jammu and Kashmir": "01",
    "Himachal Pradesh": "02",
    "Punjab": "03",
    "Chandigarh": "04",
    "Uttarakhand": "05",
    "Haryana": "06",
    "Delhi": "07",
    "Rajasthan": "08",
    "Uttar Pradesh": "09",
    "Bihar": "10",
    "Sikkim": "11",
    "Arunachal Pradesh": "12",
    "Nagaland": "13",
    "Manipur": "14",
    "Mizoram": "15",
    "Tripura": "16",
    "Meghalaya": "17",
    "Assam": "18",
    "West Bengal": "19",
    "Jharkhand": "20",
    "Odisha": "21",
    "Chhattisgarh": "22",
    "Madhya Pradesh": "23",
    "Gujarat": "24",
    "Dadra and Nagar Haveli and Daman and Diu": "26",
    "Maharashtra": "27",
    "Andhra Pradesh": "37",
    "Karnataka": "29",
    "Goa": "30",
    "Lakshadweep": "31",
    "Kerala": "32",
    "Tamil Nadu": "33",
    "Puducherry": "34",
    "Andaman and Nicobar Islands": "35",
    "Telangana": "36",
    "Ladakh": "38",
}

INDIAN_STATES: Tuple[str, ...] = tuple(sorted(GST_STATE_CODES.keys()))

GST_REGISTRATION_TYPES: Tuple[str, ...] = ("REGULAR", "COMPOSITION", "UNREGISTERED")

DOCUMENT_TYPES: Dict[str, str] = {
    "TAX_INVOICE": "Tax Invoice",
    "BILL_OF_SUPPLY": "Bill of Supply",
    "PAYMENT_RECEIPT": "Payment Receipt",
    "CREDIT_NOTE": "Credit Note",
    "DEBIT_NOTE": "Debit Note",
    "PROFORMA_INVOICE": "Proforma Invoice",
}

CUSTOMER_TYPES: Tuple[str, ...] = ("B2C", "B2B", "Walk-in", "Wholesale")

UNITS_OF_MEASUREMENT: Tuple[str, ...] = (
    "PCS", "NOS", "BOX", "KG", "G", "L", "ML", "M", "CM", "PKT", "SET", "PAIR", "DOZ", "HR", "SRV",
)

COMMON_GST_RATES: Tuple[str, ...] = ("0", "0.25", "3", "5", "12", "18", "28")

PAYMENT_METHODS: Tuple[str, ...] = ("Cash", "UPI", "Card", "Bank Transfer", "Cheque", "Other")
PAYMENT_STATUSES: Tuple[str, ...] = ("Paid", "Pending", "Partially Paid")

DEFAULT_CATEGORIES: Tuple[str, ...] = (
    "General",
    "Stationery",
    "Electronics",
    "Grocery",
    "Jewellery",
    "Clothing",
    "Hardware",
    "Home & Kitchen",
    "Personal Care",
    "Books",
    "Services",
)

DEFAULT_COPY_LABELS: Tuple[str, ...] = (
    "ORIGINAL FOR RECIPIENT",
    "DUPLICATE FOR TRANSPORTER",
    "TRIPLICATE FOR SUPPLIER",
)


def get_state_code(state_name: str | None) -> str:
    """Return official 2-digit GST state code for a state name, or empty string."""
    cleaned = (state_name or "").strip().lower()
    for name, code in GST_STATE_CODES.items():
        if name.lower() == cleaned:
            return code
    return ""


def get_financial_year(dt: date | None = None) -> str:
    """Return Indian Financial Year string (April–March), e.g. ``2026-27``."""
    d = dt or date.today()
    start_year = d.year if d.month >= 4 else d.year - 1
    end_short = str(start_year + 1)[-2:]
    return f"{start_year}-{end_short}"
