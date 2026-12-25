"""Tests for inventory service validation and safe delete/archive behavior."""

from contextlib import contextmanager
from decimal import Decimal
import pytest

from modules import inventory
from utils.validators import ValidationError


def test_validate_product_payload_valid():
    cleaned = inventory.validate_product_payload({
        "product_name": "Notebook",
        "category": "Stationery",
        "purchase_price": "45.5",
        "selling_price": "80",
        "gst_rate": "12",
        "quantity": "20",
        "min_stock_threshold": "5",
    })
    assert cleaned["purchase_price"] == Decimal("45.50")
    assert cleaned["selling_price"] == Decimal("80.00")
    assert cleaned["gst_rate"] == Decimal("12.00")
    assert cleaned["quantity"] == 20


def test_validate_product_payload_rejects_negative_qty():
    with pytest.raises(ValidationError):
        inventory.validate_product_payload({
            "product_name": "Pen",
            "purchase_price": "5",
            "selling_price": "10",
            "gst_rate": "12",
            "quantity": "-3",
        })


class FakeCursor:
    def __init__(self, responses):
        self.responses = list(responses)
        self.executed = []
        self.lastrowid = 1

    def execute(self, query, params=None):
        self.executed.append((query, params))

    def fetchone(self):
        return self.responses.pop(0) if self.responses else None


def test_delete_product_archives_when_in_invoice_history(monkeypatch):
    cur = FakeCursor([
        {"product_name": "USB Mouse"},
        {"cnt": 3},
    ])

    @contextmanager
    def fake_tx():
        yield object(), cur

    monkeypatch.setattr(inventory, "db_transaction", fake_tx)
    msg = inventory.delete_product(7)
    assert "archived" in msg.lower()
    assert any("UPDATE products SET is_active = 0" in q for q, _ in cur.executed)


def test_delete_product_removes_permanently_when_unreferenced(monkeypatch):
    cur = FakeCursor([
        {"product_name": "Temp Item"},
        {"cnt": 0},
    ])

    @contextmanager
    def fake_tx():
        yield object(), cur

    monkeypatch.setattr(inventory, "db_transaction", fake_tx)
    msg = inventory.delete_product(9)
    assert "permanently deleted" in msg.lower()
    assert any("DELETE FROM products" in q for q, _ in cur.executed)
