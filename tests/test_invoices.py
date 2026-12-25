"""Tests for transactional invoice creation, rollback on stock shortage, and voiding."""

from contextlib import contextmanager
from decimal import Decimal
import pytest

from modules import invoice_service
from utils.validators import ValidationError


class FakeTxnCursor:
    def __init__(self, fetchone_seq, fetchall_seq=None):
        self.fetchone_seq = list(fetchone_seq)
        self.fetchall_seq = list(fetchall_seq or [])
        self.executed = []
        self.lastrowid = 42
        self.rowcount = 1

    def execute(self, query, params=None):
        self.executed.append((" ".join(query.split()), params))

    def executemany(self, query, params_list):
        self.executed.append((" ".join(query.split()), params_list))

    def fetchone(self):
        return self.fetchone_seq.pop(0) if self.fetchone_seq else None

    def fetchall(self):
        return self.fetchall_seq.pop(0) if self.fetchall_seq else []


def _base_settings():
    return {
        "id": 1,
        "state": "Maharashtra",
        "invoice_prefix": "SB-",
        "receipt_prefix": "RCP-",
        "next_invoice_seq": 1,
        "next_receipt_seq": 1,
        "apply_round_off": 1,
        "default_terms": "Thank you!",
    }


def _sample_product(qty=10):
    return {
        "product_id": 1,
        "product_code": "PRD-0001",
        "product_name": "Paper Ream",
        "category": "Stationery",
        "description": "A4 paper",
        "selling_price": Decimal("300.00"),
        "gst_rate": Decimal("12.00"),
        "quantity": qty,
    }


def test_create_invoice_rolls_back_on_insufficient_stock(monkeypatch):
    committed = {"ok": False}
    rolled_back = {"ok": False}
    cur = FakeTxnCursor([_base_settings(), _sample_product(qty=2)])

    @contextmanager
    def fake_tx():
        try:
            yield object(), cur
            committed["ok"] = True
        except Exception:
            rolled_back["ok"] = True
            raise

    monkeypatch.setattr(invoice_service, "db_transaction", fake_tx)
    with pytest.raises(ValidationError, match="Insufficient stock"):
        invoice_service.create_invoice(
            items=[{"product_id": 1, "quantity": 5}],
            walk_in_customer={"customer_name": "Walk-in"},
        )

    assert rolled_back["ok"] is True
    assert committed["ok"] is False
    assert not any("INSERT INTO invoices" in q for q, _ in cur.executed)


def test_create_invoice_commits_and_deducts_stock(monkeypatch):
    committed = {"ok": False}
    cur = FakeTxnCursor([
        _base_settings(),
        _sample_product(qty=10),
        None,  # invoice_number unique check
        None,  # receipt_number unique check
    ])

    @contextmanager
    def fake_tx():
        yield object(), cur
        committed["ok"] = True

    monkeypatch.setattr(invoice_service, "db_transaction", fake_tx)
    monkeypatch.setattr(
        invoice_service,
        "get_invoice_details",
        lambda inv_id: {"invoice_id": inv_id, "invoice_number": "SB-2026-0001", "items": [], "payments": []},
    )

    result = invoice_service.create_invoice(
        items=[{"product_id": 1, "quantity": 3}],
        walk_in_customer={"customer_name": "Walk-in Buyer", "state": "Maharashtra"},
        payment_method="UPI",
    )

    assert committed["ok"] is True
    assert result["invoice_number"] == "SB-2026-0001"
    assert any("UPDATE products SET quantity = quantity - %s" in q for q, _ in cur.executed)
    assert any("INSERT INTO payments" in q for q, _ in cur.executed)
    assert any("UPDATE business_settings" in q for q, _ in cur.executed)


def test_void_invoice_restores_stock(monkeypatch):
    cur = FakeTxnCursor(
        fetchone_seq=[{"invoice_id": 10, "invoice_number": "SB-2026-0010", "status": "ACTIVE"}],
        fetchall_seq=[[{"product_id": 1, "quantity": 4}, {"product_id": 2, "quantity": 2}]],
    )

    @contextmanager
    def fake_tx():
        yield object(), cur

    monkeypatch.setattr(invoice_service, "db_transaction", fake_tx)
    monkeypatch.setattr(
        invoice_service,
        "get_invoice_details",
        lambda inv_id: {"invoice_id": inv_id, "status": "VOIDED"},
    )

    res = invoice_service.void_invoice(10, "Customer returned goods")
    assert res["status"] == "VOIDED"
    stock_restores = [p for q, p in cur.executed if "UPDATE products SET quantity = quantity + %s" in q]
    assert stock_restores == [(4, 1), (2, 2)]
    assert any("UPDATE payments SET is_voided = 1" in q for q, _ in cur.executed)
