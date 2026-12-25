"""Input validation helpers for SmartBill forms and business services."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_PHONE_DIGITS_RE = re.compile(r"^\+?[\d\s\-()]{7,20}$")
_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")


class ValidationError(ValueError):
    """Raised when user-supplied input fails domain validation."""


def require_non_empty(value: Optional[str], field_name: str, max_length: int = 200) -> str:
    """Ensure a required text field is non-blank and within length bounds."""
    cleaned = (value or "").strip()
    if not cleaned:
        raise ValidationError(f"{field_name} is required.")
    if len(cleaned) > max_length:
        raise ValidationError(f"{field_name} must be {max_length} characters or fewer.")
    return cleaned


def validate_optional_email(email: Optional[str]) -> str:
    """Validate an optional email address."""
    cleaned = (email or "").strip()
    if not cleaned:
        return ""
    if not _EMAIL_RE.match(cleaned):
        raise ValidationError("Please enter a valid email address (e.g., name@example.com).")
    return cleaned


def validate_optional_phone(phone: Optional[str]) -> str:
    """Validate an optional phone number (allows +, spaces, dashes, 7-15 digits)."""
    cleaned = (phone or "").strip()
    if not cleaned:
        return ""
    if not _PHONE_DIGITS_RE.match(cleaned):
        raise ValidationError("Please enter a valid phone number.")
    digits = re.sub(r"\D", "", cleaned)
    if not (7 <= len(digits) <= 15):
        raise ValidationError("Phone number must contain between 7 and 15 digits.")
    return cleaned


def validate_optional_gstin(gstin: Optional[str]) -> str:
    """Check optional Indian GSTIN format (structure only; does not verify registration)."""
    cleaned = (gstin or "").strip().upper()
    if not cleaned:
        return ""
    if not _GSTIN_RE.match(cleaned):
        raise ValidationError(
            "GSTIN format appears invalid (expected 15 characters, e.g., 27ABCDE1234F1Z5). "
            "Note: SmartBill checks format only and does not verify GST registration."
        )
    return cleaned


def parse_decimal(
    value: object,
    field_name: str,
    min_value: Optional[Decimal] = Decimal("0"),
    max_value: Optional[Decimal] = None,
) -> Decimal:
    """Parse a Decimal strictly and enforce optional bounds."""
    if value is None or str(value).strip() == "":
        raise ValidationError(f"{field_name} is required.")
    raw = str(value).strip().replace(",", "")
    try:
        dec = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(f"{field_name} must be a valid number.") from exc
    if not dec.is_finite():
        raise ValidationError(f"{field_name} must be a finite number.")
    if min_value is not None and dec < min_value:
        raise ValidationError(f"{field_name} cannot be less than {min_value}.")
    if max_value is not None and dec > max_value:
        raise ValidationError(f"{field_name} cannot exceed {max_value}.")
    return dec


def parse_positive_int(
    value: object,
    field_name: str,
    min_value: int = 1,
    max_value: Optional[int] = None,
) -> int:
    """Parse an integer strictly and enforce minimum/maximum bounds."""
    if value is None or str(value).strip() == "":
        raise ValidationError(f"{field_name} is required.")
    raw = str(value).strip()
    if not re.match(r"^-?\d+$", raw):
        raise ValidationError(f"{field_name} must be a whole number.")
    num = int(raw)
    if num < min_value:
        raise ValidationError(f"{field_name} must be at least {min_value}.")
    if max_value is not None and num > max_value:
        raise ValidationError(f"{field_name} cannot exceed {max_value}.")
    return num


def parse_date_string(value: str, field_name: str = "Date") -> date:
    """Parse ``YYYY-MM-DD`` or ``DD-MM-YYYY`` dates entered in filter fields."""
    cleaned = (value or "").strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    raise ValidationError(f"{field_name} must be in YYYY-MM-DD format.")


def validate_prefix(prefix: Optional[str], field_name: str = "Prefix") -> str:
    """Validate an invoice or receipt numbering prefix."""
    cleaned = require_non_empty(prefix, field_name, max_length=20)
    if not re.match(r"^[A-Za-z0-9\-_/]+$", cleaned):
        raise ValidationError(f"{field_name} may only contain letters, numbers, '-', '_', or '/'.")
    return cleaned.upper()
