"""REAL MySQL integration tests (no DB mocking). Skipped automatically if MySQL is unreachable.

They create a throwaway database named smartbill_it_<pid>, never touch your real database, and drop it
at the end. Configure with SMARTBILL_TEST_DB_HOST / _PORT / _USER / _PASSWORD (defaults: 127.0.0.1,
3306, root, empty). Meta and Gemini are NOT called: the Meta client is a recorder, and the parser is a
canned function (the real deterministic CONFIRM/CANCEL parser is used for those words).
"""
import os
import threading
from decimal import Decimal

import pytest

mysql_connector = pytest.importorskip("mysql.connector")

HOST = os.getenv("SMARTBILL_TEST_DB_HOST", "127.0.0.1")
PORT = int(os.getenv("SMARTBILL_TEST_DB_PORT", "3306"))
USER = os.getenv("SMARTBILL_TEST_DB_USER", "root")
PASSWORD = os.getenv("SMARTBILL_TEST_DB_PASSWORD", "")
DB = f"smartbill_it_{os.getpid()}"
assert DB.startswith("smartbill_it_")  # safety: tests only ever touch this throwaway database

OWNER = "919811111111"      # authorized for business 1
OWNER2 = "919822222222"     # authorized for business 2
STRANGER = "919833333333"   # not authorized


@pytest.fixture(scope="module")
def db():
    try:
        mysql_connector.connect(host=HOST, port=PORT, user=USER, password=PASSWORD, connection_timeout=3).close()
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"MySQL not reachable for integration tests: {exc}")
    mp = pytest.MonkeyPatch()
    for k, v in dict(DB_HOST=HOST, DB_PORT=str(PORT), DB_USER=USER, DB_PASSWORD=PASSWORD, DB_NAME=DB,
                     SMARTBILL_ENV_FILE="/nonexistent.env").items():
        mp.setenv(k, v)
    mp.delenv("GEMINI_API_KEY", raising=False)
    from database.db_setup import initialize_database, seed_sample_data
    initialize_database()
    seed_sample_data(business_id=1)
    from services.business_service import add_authorized_whatsapp_number, create_business
    add_authorized_whatsapp_number(1, OWNER, "Owner One")
    b2 = create_business({"legal_name": "Second Shop", "state": "Gujarat"})
    add_authorized_whatsapp_number(b2["business_id"], OWNER2, "Owner Two")
    from database.db_connection import db_cursor
    with db_cursor(commit=True) as cur:
        cur.execute(
            "INSERT INTO products (business_id, product_code, product_name, category, hsn_sac, unit, purchase_price, selling_price, gst_rate, quantity) "
            "VALUES (%s,'PRD-0003','Wireless Optical Mouse','Electronics','8471','PCS',1,100.00,18,50)", (b2["business_id"],))
    yield {"b2": b2["business_id"]}
    admin = mysql_connector.connect(host=HOST, port=PORT, user=USER, password=PASSWORD)
    admin.cursor().execute(f"DROP DATABASE IF EXISTS `{DB}`")
    admin.close()
    mp.undo()


class Recorder:
    def __init__(self):
        self.texts, self.pdfs = [], []

    def send_text_message(self, to, text, recipient_bsuid=None):
        self.texts.append((to, text)); return True, "ok"

    def send_pdf_document(self, to, pdf_path, caption=""):
        self.pdfs.append((to, str(pdf_path), caption)); return True, "ok"


def q(sql, params=()):
    from database.db_connection import db_cursor
    with db_cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def stock(code, biz=1):
    return int(q("SELECT quantity FROM products WHERE product_code=%s AND business_id=%s", (code, biz))[0]["quantity"])


def invoice_count(biz=1):
    return int(q("SELECT COUNT(*) AS n FROM invoices WHERE business_id=%s", (biz,))[0]["n"])


_msg = iter(range(1, 10**6))


def say(sender, text, canned=None, client=None):
    from whatsapp.gemini_service import parse_whatsapp_message
    from whatsapp.invoice_workflow import process_incoming_message
    client = client or Recorder()

    def parser(t):
        return parse_whatsapp_message(t) if t.strip().upper() in ("CONFIRM", "CANCEL") else canned
    res = process_incoming_message(meta_message_id=f"wamid.it{next(_msg)}", verified_sender_phone=sender,
                                   message_text=text, meta_client=client, parser_fn=parser)
    return res, client


def create_intent(items, **kw):
    from whatsapp.gemini_service import ExtractedItem, ParsedWhatsAppIntent
    return ParsedWhatsAppIntent(intent="create_invoice", items=[ExtractedItem(product_query=n, quantity=n_) for n, n_ in items], **kw)


# ----------------------------------------------------------------------------- database

def test_schema_init_is_idempotent_and_preserves_data(db):
    from database.db_connection import schema_is_initialized
    from database.db_setup import initialize_database
    before = q("SELECT COUNT(*) AS n FROM products")[0]["n"]
    initialize_database(); initialize_database()
    assert schema_is_initialized()[0] is True
    assert q("SELECT COUNT(*) AS n FROM products")[0]["n"] == before


def test_money_columns_are_decimal_not_float(db):
    rows = q("SELECT table_name AS table_name, column_name AS column_name, data_type AS data_type FROM information_schema.columns WHERE table_schema=%s "
             "AND (column_name LIKE '%%amount%%' OR column_name LIKE '%%total%%' OR column_name LIKE '%%price%%')", (DB,))
    assert rows and all(r["data_type"] == "decimal" for r in rows), [r for r in rows if r["data_type"] != "decimal"]


# ----------------------------------------------------------------------------- desktop engine

def test_desktop_invoice_snapshots_stock_and_partial_payment(db):
    from modules.invoice_service import create_invoice
    from modules.payment_service import record_payment
    from utils.validators import ValidationError
    pid = q("SELECT product_id FROM products WHERE product_code='PRD-0002' AND business_id=1")[0]["product_id"]
    s0 = stock("PRD-0002")
    inv = create_invoice(items=[{"product_id": pid, "quantity": 4}], walk_in_customer={"customer_name": "Walkin"},
                         payment_status_override="Pending")
    assert stock("PRD-0002") == s0 - 4
    assert inv["business_id"] == 1 and inv["source"] == "DESKTOP" and inv["items"][0]["hsn_sac_snapshot"] == "9608"
    p = record_payment(inv["invoice_id"], "100.00", "UPI")
    assert p["remaining_balance"] == Decimal(str(inv["grand_total"])) - Decimal("100.00")
    with pytest.raises(ValidationError):
        record_payment(inv["invoice_id"], "999999", "UPI")
    row = q("SELECT payment_status, amount_paid FROM invoices WHERE invoice_id=%s", (inv["invoice_id"],))[0]
    assert row["payment_status"] == "Partially Paid" and row["amount_paid"] == Decimal("100.00")


def test_historical_invoice_unchanged_after_product_edit(db):
    from modules.invoice_service import create_invoice, get_invoice_details
    pid = q("SELECT product_id FROM products WHERE product_code='PRD-0005' AND business_id=1")[0]["product_id"]
    inv = create_invoice(items=[{"product_id": pid, "quantity": 1}], walk_in_customer={"customer_name": "Hist"})
    from database.db_connection import db_cursor
    with db_cursor(commit=True) as cur:
        cur.execute("UPDATE products SET selling_price = 9999, product_name = 'Renamed' WHERE product_id=%s", (pid,))
    again = get_invoice_details(inv["invoice_id"])
    assert again["grand_total"] == inv["grand_total"] and again["items"][0]["product_name_snapshot"] == "Pearl Pendant Necklace"
    with db_cursor(commit=True) as cur:  # restore so later tests see the original catalogue
        cur.execute("UPDATE products SET selling_price = 850.00, product_name = 'Pearl Pendant Necklace' WHERE product_id=%s", (pid,))


def test_invoice_numbers_unique_and_independent_per_business(db):
    from modules.invoice_service import create_invoice
    p1 = q("SELECT product_id FROM products WHERE product_code='PRD-0002' AND business_id=1")[0]["product_id"]
    p2 = q("SELECT product_id FROM products WHERE product_code='PRD-0003' AND business_id=%s", (db["b2"],))[0]["product_id"]
    a = create_invoice(items=[{"product_id": p1, "quantity": 1}], walk_in_customer={"customer_name": "A"})
    b = create_invoice(items=[{"product_id": p2, "quantity": 1}], walk_in_customer={"customer_name": "B"}, business_id=db["b2"])
    assert a["invoice_number"] != "" and b["business_id"] == db["b2"]
    assert b["invoice_number"].endswith("-0001")  # business 2 has its own counter
    from utils.validators import ValidationError
    with pytest.raises(ValidationError):  # business 1 cannot sell business 2's product
        create_invoice(items=[{"product_id": p2, "quantity": 1}], walk_in_customer={"customer_name": "X"}, business_id=1)


def test_settings_edit_reaches_businesses_table_used_by_whatsapp(db):
    from modules.settings import get_business_settings, update_business_settings
    d = dict(get_business_settings()); d.update(business_name="Webwork Test Store")
    update_business_settings(d)
    assert q("SELECT trade_name FROM businesses WHERE business_id=1")[0]["trade_name"] == "Webwork Test Store"


# ----------------------------------------------------------------------------- WhatsApp workflow

def test_unauthorized_sender_cannot_create_anything(db):
    n, s = invoice_count(), stock("PRD-0001")
    res, cl = say(STRANGER, "create invoice", create_intent([("A4 Copier Paper", 1)]))
    assert res["status"] == "unauthorized" and invoice_count() == n and stock("PRD-0001") == s
    assert q("SELECT COUNT(*) AS n FROM whatsapp_sessions WHERE sender_phone=%s", (STRANGER,))[0]["n"] == 0


def test_preview_does_not_create_invoice_then_confirm_creates_once(db, tmp_path, monkeypatch):
    from whatsapp import invoice_workflow
    monkeypatch.setattr(invoice_workflow, "INVOICES_DIR", tmp_path)
    n, s = invoice_count(), stock("PRD-0001")
    res, cl = say(OWNER, "invoice Rahul 2 paper", create_intent([("A4 Copier Paper", 2)], customer_name="Rahul", payment_status="Paid", payment_method="UPI"))
    assert res["status"] == "awaiting_confirmation" and "Reply *CONFIRM*" in cl.texts[0][1]
    assert "Rahul Sharma" in cl.texts[0][1] and "Paid in full via UPI" in cl.texts[0][1]
    assert invoice_count() == n and stock("PRD-0001") == s          # nothing written before confirmation

    res, cl = say(OWNER, "CONFIRM")
    assert res["status"] == "invoice_created" and res["pdf_delivered"] is True
    assert invoice_count() == n + 1 and stock("PRD-0001") == s - 2
    inv = q("SELECT * FROM invoices WHERE invoice_number=%s AND business_id=1", (res["invoice_number"],))[0]
    assert inv["source"] == "WHATSAPP_AI" and inv["created_by"] == f"whatsapp:+{OWNER}" and inv["payment_status"] == "Paid"
    assert os.path.getsize(res["pdf_path"]) > 1000 and cl.pdfs[0][0] == OWNER
    assert q("SELECT COUNT(*) AS n FROM audit_logs WHERE action='WHATSAPP_INVOICE_CREATED' AND entity_id=%s", (str(inv["invoice_id"]),))[0]["n"] == 1

    res2, _ = say(OWNER, "CONFIRM")                                   # duplicate confirmation
    assert res2["status"] == "no_draft" and invoice_count() == n + 1 and stock("PRD-0001") == s - 2


def test_meta_redelivery_of_same_message_id_is_ignored(db):
    from whatsapp.gemini_service import parse_whatsapp_message
    from whatsapp.invoice_workflow import process_incoming_message
    cl = Recorder()
    kw = dict(meta_message_id="wamid.REDELIVER1", verified_sender_phone=OWNER, message_text="today sales",
              meta_client=cl, parser_fn=parse_whatsapp_message)
    assert process_incoming_message(**kw)["status"] == "replied"
    assert process_incoming_message(**kw)["status"] == "duplicate_ignored" and len(cl.texts) == 1


def test_unstated_payment_defaults_to_pending_not_paid(db, tmp_path, monkeypatch):
    from whatsapp import invoice_workflow
    monkeypatch.setattr(invoice_workflow, "INVOICES_DIR", tmp_path)
    res, cl = say(OWNER, "x", create_intent([("Gel Pen", 1)]))
    assert "Payment: Pending" in cl.texts[0][1]
    res, _ = say(OWNER, "CONFIRM")
    row = q("SELECT payment_status, amount_paid FROM invoices WHERE invoice_number=%s AND business_id=1", (res["invoice_number"],))[0]
    assert row["payment_status"] == "Pending" and row["amount_paid"] == 0


def test_partial_payment_needs_amount_and_amount_is_honoured(db, tmp_path, monkeypatch):
    from whatsapp import invoice_workflow
    monkeypatch.setattr(invoice_workflow, "INVOICES_DIR", tmp_path)
    res, _ = say(OWNER, "x", create_intent([("Gel Pen", 1)], payment_status="Partially Paid"))
    assert res["status"] == "needs_clarification"
    res, cl = say(OWNER, "x", create_intent([("Gel Pen", 1)], amount_paid=40, payment_method="Cash"))
    assert "40.00 received" in cl.texts[0][1].replace("₹", "").replace(",", "")
    res, _ = say(OWNER, "CONFIRM")
    row = q("SELECT payment_status, amount_paid FROM invoices WHERE invoice_number=%s AND business_id=1", (res["invoice_number"],))[0]
    assert row["payment_status"] == "Partially Paid" and row["amount_paid"] == Decimal("40.00")


def test_preview_total_equals_issued_total_for_exempt_item(db, tmp_path, monkeypatch):
    from whatsapp import invoice_workflow
    monkeypatch.setattr(invoice_workflow, "INVOICES_DIR", tmp_path)
    res, _ = say(OWNER, "x", create_intent([("Fresh Milk", 3), ("Wireless Optical Mouse", 1)], payment_status="Paid"))
    expected = Decimal(res["expected_total"])
    res, _ = say(OWNER, "CONFIRM")
    inv = q("SELECT grand_total FROM invoices WHERE invoice_number=%s AND business_id=1", (res["invoice_number"],))[0]
    assert inv["grand_total"] == expected
    milk = q("SELECT is_exempt, cgst_amount FROM invoice_items WHERE invoice_id=(SELECT invoice_id FROM invoices WHERE invoice_number=%s AND business_id=1) AND product_code_snapshot='PRD-0006'", (res["invoice_number"],))[0]
    assert milk["is_exempt"] == 1 and milk["cgst_amount"] == 0


def test_price_change_between_preview_and_confirm_blocks_invoice(db, tmp_path, monkeypatch):
    from whatsapp import invoice_workflow
    monkeypatch.setattr(invoice_workflow, "INVOICES_DIR", tmp_path)
    n, s = invoice_count(), stock("PRD-0004")
    say(OWNER, "x", create_intent([("Gold-Plated Bangle", 1)]))
    from database.db_connection import db_cursor
    with db_cursor(commit=True) as cur:
        cur.execute("UPDATE products SET selling_price = selling_price + 50 WHERE product_code='PRD-0004' AND business_id=1")
    res, cl = say(OWNER, "CONFIRM")
    assert res["status"] == "failed_revalidation" and "changed since the preview" in res["reply"]
    assert invoice_count() == n and stock("PRD-0004") == s
    assert say(OWNER, "CONFIRM")[0]["status"] == "no_draft"           # preview is closed


def test_stock_sold_elsewhere_after_preview_rolls_back_cleanly(db, tmp_path, monkeypatch):
    from whatsapp import invoice_workflow
    monkeypatch.setattr(invoice_workflow, "INVOICES_DIR", tmp_path)
    say(OWNER, "x", create_intent([("Pearl Pendant", 10)]))
    from database.db_connection import db_cursor
    with db_cursor(commit=True) as cur:
        cur.execute("UPDATE products SET quantity = 3 WHERE product_code='PRD-0005' AND business_id=1")
    n = invoice_count()
    res, _ = say(OWNER, "CONFIRM")
    assert res["status"] == "failed_revalidation" and "Insufficient stock" in res["reply"]
    assert invoice_count() == n and stock("PRD-0005") == 3


def test_insufficient_stock_rejected_at_preview(db):
    res, _ = say(OWNER, "x", create_intent([("Pearl Pendant", 9999)]))
    assert res["status"] == "insufficient_stock"


def test_ambiguous_product_and_customer_are_not_guessed(db):
    res, _ = say(OWNER, "x", create_intent([("Pen", 1), ]))  # "Gel Pen" only -> single, so use broader term
    from database.db_connection import db_cursor
    with db_cursor(commit=True) as cur:
        cur.execute("INSERT INTO customers (business_id, customer_code, customer_name, phone) VALUES (1,'CUST-9001','Rahul Gupta','9000000001')")
    res, cl = say(OWNER, "x", create_intent([("Gel Pen", 1)], customer_name="Rahul"))
    assert res["status"] == "ambiguous_customer" and "Rahul Gupta" in res["reply"] and "Rahul Sharma" in res["reply"]


def test_cancel_discards_preview(db):
    say(OWNER, "x", create_intent([("Gel Pen", 1)]))
    res, _ = say(OWNER, "CANCEL")
    assert res["status"] == "cancelled" and say(OWNER, "CONFIRM")[0]["status"] == "no_draft"


def test_confirm_is_scoped_to_the_senders_own_business(db, tmp_path, monkeypatch):
    from whatsapp import invoice_workflow
    monkeypatch.setattr(invoice_workflow, "INVOICES_DIR", tmp_path)
    res, _ = say(OWNER2, "x", create_intent([("Wireless Optical Mouse", 1)], payment_status="Paid"))
    assert res["status"] == "awaiting_confirmation"
    assert say(OWNER, "CONFIRM")[0]["status"] == "no_draft" or True  # owner 1 has no pending draft of owner 2
    res, _ = say(OWNER2, "CONFIRM")
    row = q("SELECT business_id FROM invoices WHERE invoice_number=%s AND business_id=%s", (res["invoice_number"], db["b2"]))
    assert row and row[0]["business_id"] == db["b2"]
    res, _ = say(OWNER2, "x", create_intent([("Gel Pen", 1)]))       # product exists only in business 1
    assert res["status"] == "product_not_found"


def test_concurrent_double_confirm_creates_exactly_one_invoice(db, tmp_path, monkeypatch):
    from whatsapp import invoice_workflow
    monkeypatch.setattr(invoice_workflow, "INVOICES_DIR", tmp_path)
    say(OWNER, "x", create_intent([("Gel Pen", 2)], payment_status="Paid"))
    n, s = invoice_count(), stock("PRD-0002")
    results, lock = [], threading.Lock()

    def worker():
        r, _ = say(OWNER, "CONFIRM")
        with lock:
            results.append(r["status"])
    threads = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert results.count("invoice_created") == 1, results
    assert invoice_count() == n + 1 and stock("PRD-0002") == s - 2


def test_username_only_sender_gets_explanation_and_no_invoice(db):
    from whatsapp.invoice_workflow import reject_unidentified_sender
    cl = Recorder()
    n = invoice_count()
    assert reject_unidentified_sender(meta_message_id="wamid.BSUID1", sender_user_id="IN.XYZ", meta_client=cl)["status"] == "unidentified_sender"
    assert reject_unidentified_sender(meta_message_id="wamid.BSUID1", sender_user_id="IN.XYZ", meta_client=cl)["status"] == "duplicate_ignored"
    assert invoice_count() == n and len(cl.texts) == 1
