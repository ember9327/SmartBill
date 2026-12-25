"""Database schema initializer, safe v1->AI migration runner, and optional seeder.

Run directly:
    python -m database.db_setup
With optional demo data (for testing only):
    python -m database.db_setup --seed
"""

from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path
from typing import List, Optional

from database.db_connection import (
    DBConfig,
    DatabaseError,
    db_transaction,
    format_mysql_error,
    get_connection,
    get_db_config,
)

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def _split_sql_statements(sql_text: str) -> List[str]:
    """Split a SQL script into individual executable statements safely."""
    statements: List[str] = []
    current: List[str] = []
    in_single = False
    in_double = False

    for line in sql_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("--") or not stripped:
            continue
        for ch in line:
            if ch == "'" and not in_double:
                in_single = not in_single
            elif ch == '"' and not in_single:
                in_double = not in_double
            if ch == ";" and not in_single and not in_double:
                stmt = "".join(current).strip()
                if stmt:
                    statements.append(stmt)
                current = []
            else:
                current.append(ch)
        current.append("\n")

    trailing = "".join(current).strip()
    if trailing:
        statements.append(trailing)
    return statements


def _existing_columns(cursor, table_name: str) -> set[str]:
    cursor.execute(f"SHOW COLUMNS FROM `{table_name}`")
    return {row[0].lower() for row in cursor.fetchall()}


def _table_exists(cursor, table_name: str) -> bool:
    cursor.execute("SHOW TABLES LIKE %s", (table_name,))
    return cursor.fetchone() is not None


def _ensure_column(cursor, table: str, column: str, definition: str) -> bool:
    """Safely add a column only if missing (idempotent migration)."""
    if not _table_exists(cursor, table):
        return False
    if column.lower() in _existing_columns(cursor, table):
        return False
    cursor.execute(f"ALTER TABLE `{table}` ADD COLUMN `{column}` {definition}")
    return True


def run_safe_migrations(config: Optional[DBConfig] = None) -> List[str]:
    """Upgrade any existing SmartBill v1 tables additively without losing records."""
    cfg = config or get_db_config()
    applied: List[str] = []
    conn = get_connection(config=cfg, include_database=True)
    cur = conn.cursor()
    try:
        # Ensure businesses table has default row 1
        if _table_exists(cur, "businesses"):
            cur.execute("SELECT COUNT(*) FROM businesses WHERE business_id = 1")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "INSERT INTO businesses (business_id, legal_name, trade_name, state, state_code) "
                    "VALUES (1, 'SmartBill Retail Store', 'SmartBill Retail Store', 'Maharashtra', '27')"
                )

        # Additive column upgrades for v1 tables
        upgrades = [
            ("business_settings", "business_id", "INT NOT NULL DEFAULT 1 FIRST"),
            ("business_settings", "state_code", "VARCHAR(4) NOT NULL DEFAULT '27'"),
            ("business_settings", "financial_year", "VARCHAR(12) NOT NULL DEFAULT '2026-27'"),
            ("business_settings", "bill_of_supply_prefix", "VARCHAR(20) NOT NULL DEFAULT 'BOS-'"),
            ("business_settings", "credit_note_prefix", "VARCHAR(20) NOT NULL DEFAULT 'CN-'"),
            ("business_settings", "debit_note_prefix", "VARCHAR(20) NOT NULL DEFAULT 'DN-'"),
            ("business_settings", "proforma_prefix", "VARCHAR(20) NOT NULL DEFAULT 'PI-'"),
            ("business_settings", "next_bos_seq", "INT NOT NULL DEFAULT 1"),
            ("business_settings", "next_cn_seq", "INT NOT NULL DEFAULT 1"),
            ("business_settings", "next_dn_seq", "INT NOT NULL DEFAULT 1"),
            ("business_settings", "next_pi_seq", "INT NOT NULL DEFAULT 1"),
            ("business_settings", "allow_negative_stock", "TINYINT(1) NOT NULL DEFAULT 0"),
            ("products", "business_id", "INT NOT NULL DEFAULT 1 AFTER product_id"),
            ("products", "supplier_id", "INT NULL AFTER business_id"),
            ("products", "hsn_sac", "VARCHAR(20)"),
            ("products", "barcode", "VARCHAR(64)"),
            ("products", "unit", "VARCHAR(20) NOT NULL DEFAULT 'PCS'"),
            ("products", "cess_rate", "DECIMAL(5,2) NOT NULL DEFAULT 0.00"),
            ("products", "is_exempt", "TINYINT(1) NOT NULL DEFAULT 0"),
            ("customers", "business_id", "INT NOT NULL DEFAULT 1 AFTER customer_id"),
            ("customers", "customer_type", "ENUM('B2C','B2B','Walk-in','Wholesale') NOT NULL DEFAULT 'B2C'"),
            ("customers", "shipping_address", "TEXT"),
            ("customers", "state_code", "VARCHAR(4)"),
            ("customers", "gstin", "VARCHAR(20)"),
            ("customers", "opening_balance", "DECIMAL(14,2) NOT NULL DEFAULT 0.00"),
            ("invoices", "business_id", "INT NOT NULL DEFAULT 1 AFTER invoice_id"),
            ("invoices", "document_type", "ENUM('TAX_INVOICE','BILL_OF_SUPPLY','CREDIT_NOTE','DEBIT_NOTE','PROFORMA_INVOICE') NOT NULL DEFAULT 'TAX_INVOICE'"),
            ("invoices", "financial_year", "VARCHAR(12) NOT NULL DEFAULT '2026-27'"),
            ("invoices", "related_invoice_id", "INT NULL"),
            ("invoices", "shipping_address", "TEXT"),
            ("invoices", "customer_state_code", "VARCHAR(4)"),
            ("invoices", "customer_gstin", "VARCHAR(20)"),
            ("invoices", "business_state_code", "VARCHAR(4) NOT NULL DEFAULT '27'"),
            ("invoices", "business_gstin", "VARCHAR(20)"),
            ("invoices", "place_of_supply", "VARCHAR(60)"),
            ("invoices", "place_of_supply_code", "VARCHAR(4)"),
            ("invoices", "reverse_charge", "TINYINT(1) NOT NULL DEFAULT 0"),
            ("invoices", "cess_total", "DECIMAL(14,2) NOT NULL DEFAULT 0.00"),
            ("invoices", "source", "ENUM('DESKTOP','WHATSAPP_AI') NOT NULL DEFAULT 'DESKTOP'"),
            ("invoices", "pdf_path", "VARCHAR(255)"),
            ("invoices", "created_by", "VARCHAR(100) DEFAULT 'desktop'"),
            ("invoice_items", "hsn_sac_snapshot", "VARCHAR(20)"),
            ("invoice_items", "unit_snapshot", "VARCHAR(20) DEFAULT 'PCS'"),
            ("invoice_items", "is_exempt", "TINYINT(1) NOT NULL DEFAULT 0"),
            ("invoice_items", "cess_rate", "DECIMAL(5,2) NOT NULL DEFAULT 0.00"),
            ("invoice_items", "cess_amount", "DECIMAL(14,2) NOT NULL DEFAULT 0.00"),
            ("payments", "business_id", "INT NOT NULL DEFAULT 1 AFTER payment_id"),
            ("payments", "entry_type", "ENUM('PAYMENT','REFUND') NOT NULL DEFAULT 'PAYMENT'"),
            ("payments", "created_by", "VARCHAR(100) DEFAULT 'desktop'"),
        ]
        for table, col, definition in upgrades:
            if _ensure_column(cur, table, col, definition):
                applied.append(f"Added {table}.{col}")

        conn.commit()
        return applied
    except Exception as exc:
        conn.rollback()
        raise DatabaseError(format_mysql_error(exc, cfg)) from exc
    finally:
        cur.close()
        if conn.is_connected():
            conn.close()


def initialize_database(
    config: Optional[DBConfig] = None,
    schema_path: Path = SCHEMA_PATH,
) -> str:
    """Create the database, execute ``schema.sql``, and run additive migrations."""
    cfg = config or get_db_config()
    if not schema_path.exists():
        raise DatabaseError(f"Schema file not found: {schema_path}")

    raw_sql = schema_path.read_text(encoding="utf-8")
    if cfg.database != "smartbill_db":
        safe_db = cfg.database.replace("`", "")
        raw_sql = raw_sql.replace("smartbill_db", safe_db)

    statements = _split_sql_statements(raw_sql)
    conn = get_connection(config=cfg, include_database=False)
    cursor = conn.cursor()
    try:
        for stmt in statements:
            cursor.execute(stmt)
        conn.commit()
    except Exception as exc:
        conn.rollback()
        raise DatabaseError(format_mysql_error(exc, cfg)) from exc
    finally:
        cursor.close()
        if conn.is_connected():
            conn.close()

    migrated = run_safe_migrations(cfg)
    extra = f" ({len(migrated)} additive column upgrades applied)" if migrated else ""
    return f"Database '{cfg.database}' initialized with {len(statements)} SQL statements{extra}."


def seed_sample_data(config: Optional[DBConfig] = None, business_id: int = 1) -> str:
    """Insert optional sample suppliers, products & customers for testing/demo only."""
    with db_transaction(config=config) as (_conn, cur):
        cur.execute("SELECT COUNT(*) AS cnt FROM products WHERE business_id = %s", (business_id,))
        if cur.fetchone()["cnt"] > 0:
            return "Skipped seeding: products already exist for this business."

        cur.execute(
            """
            INSERT INTO suppliers (business_id, supplier_code, supplier_name, contact_person, phone, email, gstin, state, state_code, category)
            VALUES (%s, 'SUP-0001', 'National Traders Pvt Ltd', 'Suresh Mehta', '9820011223', 'orders@nationaltraders.example', '27AABCN1234F1Z5', 'Maharashtra', '27', 'Stationery')
            """,
            (business_id,),
        )
        sup_id = cur.lastrowid

        sample_products = [
            (business_id, sup_id, "PRD-0001", "A4 Copier Paper (500 Sheets)", "Stationery", "75 GSM office paper", "4802", "PKT", Decimal("240.00"), Decimal("310.00"), Decimal("12.00"), Decimal("0.00"), 0, 45, 10),
            (business_id, sup_id, "PRD-0002", "Gel Pen Blue (Pack of 10)", "Stationery", "0.5mm smooth ink", "9608", "PKT", Decimal("65.00"), Decimal("100.00"), Decimal("12.00"), Decimal("0.00"), 0, 80, 15),
            (business_id, None, "PRD-0003", "Wireless Optical Mouse", "Electronics", "2.4 GHz USB mouse", "8471", "PCS", Decimal("320.00"), Decimal("499.00"), Decimal("18.00"), Decimal("0.00"), 0, 6, 8),
            (business_id, None, "PRD-0004", "Gold-Plated Bangle", "Jewellery", "Festive imitation bangle", "7117", "PCS", Decimal("180.00"), Decimal("350.00"), Decimal("3.00"), Decimal("0.00"), 0, 25, 5),
            (business_id, None, "PRD-0005", "Pearl Pendant Necklace", "Jewellery", "Handcrafted necklace set", "7117", "PCS", Decimal("450.00"), Decimal("850.00"), Decimal("3.00"), Decimal("0.00"), 0, 12, 4),
            (business_id, None, "PRD-0006", "Fresh Milk (1L)", "Grocery", "Exempt daily dairy", "0401", "L", Decimal("52.00"), Decimal("60.00"), Decimal("0.00"), Decimal("0.00"), 1, 30, 10),
        ]
        cur.executemany(
            """
            INSERT INTO products (
                business_id, supplier_id, product_code, product_name, category,
                description, hsn_sac, unit, purchase_price, selling_price,
                gst_rate, cess_rate, is_exempt, quantity, min_stock_threshold
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            sample_products,
        )

        sample_customers = [
            (business_id, "CUST-0001", "Rahul Sharma", "B2C", "9876543210", "rahul@example.com", "14 MG Road, Pune", "Maharashtra", "27", ""),
            (business_id, "CUST-0002", "Priya Patel Enterprises", "B2B", "9823456781", "priya@patelent.example", "22 Navrangpura, Ahmedabad", "Gujarat", "24", "24AABCP1234F1Z2"),
            (business_id, "CUST-0003", "Rohan Verma", "B2C", "9765432109", "rohan@example.com", "88 FC Road, Pune", "Maharashtra", "27", ""),
        ]
        cur.executemany(
            """
            INSERT INTO customers (
                business_id, customer_code, customer_name, customer_type,
                phone, email, address, state, state_code, gstin
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            sample_customers,
        )
    return "Seeded 1 supplier, 6 sample products, and 3 sample customers."


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize or migrate SmartBill AI MySQL database.")
    parser.add_argument("--seed", action="store_true", help="Insert optional demo records.")
    parser.add_argument("--migrate", action="store_true", help="Run additive migrations only.")
    args = parser.parse_args()
    try:
        if args.migrate:
            changes = run_safe_migrations()
            print(f"Migrations complete: {len(changes)} change(s) applied.")
        else:
            print(initialize_database())
        if args.seed:
            print(seed_sample_data())
        return 0
    except DatabaseError as exc:
        print(f"[ERROR] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
