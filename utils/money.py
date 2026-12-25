"""Exact Decimal money arithmetic and Indian Rupees amount-in-words helper."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Union

TWO_PLACES = Decimal("0.01")
ONE_RUPEE = Decimal("1")
ZERO = Decimal("0.00")
HUNDRED = Decimal("100")

_ONES = (
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
)
_TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")


def to_decimal(value: object) -> Decimal:
    """Convert any numeric representation safely to Decimal."""
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def money(value: object) -> Decimal:
    """Round a monetary amount to 2 decimal places using ROUND_HALF_UP."""
    return to_decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def round_to_rupee(value: object) -> tuple[Decimal, Decimal]:
    """Return ``(rounded_amount, round_off_adjustment)`` to nearest ₹1."""
    exact = money(value)
    rounded = exact.quantize(ONE_RUPEE, rounding=ROUND_HALF_UP).quantize(TWO_PLACES)
    return rounded, money(rounded - exact)


def _two_digit_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    return f"{_TENS[tens]} {_ONES[ones]}".strip()


def _indian_int_to_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts: list[str] = []
    crore, n = divmod(n, 10_000_000)
    if crore:
        parts.append(f"{_indian_int_to_words(crore)} Crore")
    lakh, n = divmod(n, 100_000)
    if lakh:
        parts.append(f"{_two_digit_words(lakh)} Lakh")
    thousand, n = divmod(n, 1_000)
    if thousand:
        parts.append(f"{_two_digit_words(thousand)} Thousand")
    hundred, n = divmod(n, 100)
    if hundred:
        parts.append(f"{_ONES[hundred]} Hundred")
    if n:
        parts.append(_two_digit_words(n))
    return " ".join(parts)


def amount_in_words_inr(amount: Union[Decimal, int, float, str]) -> str:
    """Convert a monetary amount to Indian Rupees words (e.g. 'Rupees One Thousand Two Hundred Only')."""
    val = abs(money(amount))
    rupees = int(val)
    paise = int(((val - Decimal(rupees)) * HUNDRED).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    prefix = "Minus " if money(amount) < ZERO else ""
    words = f"{prefix}Rupees {_indian_int_to_words(rupees)}"
    if paise > 0:
        words += f" and {_two_digit_words(paise)} Paise"
    return f"{words} Only"
