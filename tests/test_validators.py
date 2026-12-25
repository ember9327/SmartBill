"""Unit tests for form and business-rule validators."""

from datetime import date
from decimal import Decimal
import pytest

from utils.validators import (
    ValidationError,
    parse_date_string,
    parse_decimal,
    parse_positive_int,
    require_non_empty,
    validate_optional_email,
    validate_optional_gstin,
    validate_optional_phone,
    validate_prefix,
)


def test_require_non_empty():
    assert require_non_empty("  SmartBill  ", "Name") == "SmartBill"
    with pytest.raises(ValidationError):
        require_non_empty("   ", "Name")


def test_email_validation():
    assert validate_optional_email("") == ""
    assert validate_optional_email("user@example.com") == "user@example.com"
    with pytest.raises(ValidationError):
        validate_optional_email("invalid-email")


def test_phone_validation():
    assert validate_optional_phone("") == ""
    assert validate_optional_phone("+91 98765 43210") == "+91 98765 43210"
    with pytest.raises(ValidationError):
        validate_optional_phone("123")


def test_gstin_format_validation():
    assert validate_optional_gstin("") == ""
    assert validate_optional_gstin("27abcde1234f1z5") == "27ABCDE1234F1Z5"
    with pytest.raises(ValidationError):
        validate_optional_gstin("INVALID123")


def test_decimal_and_int_parsing():
    assert parse_decimal("1,250.50", "Price") == Decimal("1250.50")
    with pytest.raises(ValidationError):
        parse_decimal("-5", "Price")
    assert parse_positive_int("12", "Qty") == 12
    with pytest.raises(ValidationError):
        parse_positive_int("0", "Qty", min_value=1)
    with pytest.raises(ValidationError):
        parse_positive_int("3.5", "Qty")


def test_date_and_prefix():
    assert parse_date_string("2026-12-20") == date(2026, 12, 20)
    assert parse_date_string("20-12-2026") == date(2026, 12, 20)
    with pytest.raises(ValidationError):
        parse_date_string("not-a-date")
    assert validate_prefix("sb-") == "SB-"
    with pytest.raises(ValidationError):
        validate_prefix("SB @#")
