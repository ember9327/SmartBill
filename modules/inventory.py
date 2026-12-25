"""Inventory management CRUD service for SmartBill."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from database.db_connection import db_cursor, db_transaction
from utils.validators import ValidationError, parse_decimal, parse_positive_int, require_non_empty

ALLOWED_SORT_COLUMNS = {
    "product_id": "product_id",
    "product_code": "product_code",
    "product_name": "product_name",
    "category": "category",
    "purchase_price": "purchase_price",
    "selling_price": "selling_price",
    "gst_rate": "gst_rate",
    "quantity": "quantity",
    "min_stock_threshold": "min_stock_threshold",
    "date_added": "date_added",
}


def validate_product_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    """Validate and normalize product fields before INSERT/UPDATE."""
    name = require_non_empty(data.get("product_name"), "Product name", 150)
    category = require_non_empty(data.get("category") or "General", "Category", 80)
    description = (data.get("description") or "").strip()
    purchase_price = parse_decimal(data.get("purchase_price"), "Purchase price", min_value=Decimal("0"))
    selling_price = parse_decimal(data.get("selling_price"), "Selling price", min_value=Decimal("0"))
    gst_rate = parse_decimal(
        data.get("gst_rate", 0),
        "GST rate (%)",
        min_value=Decimal("0"),
        max_value=Decimal("100"),
    )
    quantity = parse_positive_int(data.get("quantity"), "Available quantity", min_value=0)
    min_stock = parse_positive_int(
        data.get("min_stock_threshold", 10),
        "Minimum stock threshold",
        min_value=0,
    )
    return {
        "product_name": name,
        "category": category,
        "description": description,
        "purchase_price": purchase_price.quantize(Decimal("0.01")),
        "selling_price": selling_price.quantize(Decimal("0.01")),
        "gst_rate": gst_rate.quantize(Decimal("0.01")),
        "quantity": quantity,
        "min_stock_threshold": min_stock,
    }


def _generate_product_code(cur) -> str:
    """Generate the next unique human-readable product code (PRD-0001)."""
    cur.execute("SELECT COALESCE(MAX(product_id), 0) AS max_id FROM products")
    row = cur.fetchone()
    next_num = int(row["max_id"] if isinstance(row, dict) else row[0]) + 1
    candidate = f"PRD-{next_num:04d}"
    while True:
        cur.execute("SELECT 1 FROM products WHERE product_code = %s", (candidate,))
        if cur.fetchone() is None:
            return candidate
        next_num += 1
        candidate = f"PRD-{next_num:04d}"


def add_product(data: Dict[str, Any]) -> Dict[str, Any]:
    """Insert a new product with an automatically generated product code."""
    cleaned = validate_product_payload(data)
    with db_transaction() as (_conn, cur):
        code = _generate_product_code(cur)
        cur.execute(
            """
            INSERT INTO products (
                product_code, product_name, category, description,
                purchase_price, selling_price, gst_rate, quantity, min_stock_threshold
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                code,
                cleaned["product_name"],
                cleaned["category"],
                cleaned["description"],
                cleaned["purchase_price"],
                cleaned["selling_price"],
                cleaned["gst_rate"],
                cleaned["quantity"],
                cleaned["min_stock_threshold"],
            ),
        )
        new_id = cur.lastrowid
        cur.execute("SELECT * FROM products WHERE product_id = %s", (new_id,))
        return cur.fetchone()


def update_product(product_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
    """Update an existing product record without altering historical invoices."""
    cleaned = validate_product_payload(data)
    with db_cursor(dictionary=True, commit=True) as cur:
        cur.execute(
            "SELECT product_id FROM products WHERE product_id = %s AND is_active = 1",
            (product_id,),
        )
        if cur.fetchone() is None:
            raise ValidationError("Product not found or has been deleted.")

        cur.execute(
            """
            UPDATE products
            SET product_name = %s,
                category = %s,
                description = %s,
                purchase_price = %s,
                selling_price = %s,
                gst_rate = %s,
                quantity = %s,
                min_stock_threshold = %s
            WHERE product_id = %s
            """,
            (
                cleaned["product_name"],
                cleaned["category"],
                cleaned["description"],
                cleaned["purchase_price"],
                cleaned["selling_price"],
                cleaned["gst_rate"],
                cleaned["quantity"],
                cleaned["min_stock_threshold"],
                product_id,
            ),
        )
        cur.execute("SELECT * FROM products WHERE product_id = %s", (product_id,))
        return cur.fetchone()


def delete_product(product_id: int) -> str:
    """Safely delete a product (soft-deletes if referenced by past invoices)."""
    with db_transaction() as (_conn, cur):
        cur.execute(
            "SELECT product_name FROM products WHERE product_id = %s AND is_active = 1",
            (product_id,),
        )
        product = cur.fetchone()
        if product is None:
            raise ValidationError("Product not found.")

        cur.execute(
            "SELECT COUNT(*) AS cnt FROM invoice_items WHERE product_id = %s",
            (product_id,),
        )
        ref_count = cur.fetchone()["cnt"]

        if ref_count > 0:
            cur.execute(
                "UPDATE products SET is_active = 0 WHERE product_id = %s",
                (product_id,),
            )
            return (
                f"'{product['product_name']}' was archived from active inventory "
                f"(linked to {ref_count} historical invoice line(s))."
            )

        cur.execute("DELETE FROM products WHERE product_id = %s", (product_id,))
        return f"'{product['product_name']}' was permanently deleted."


def get_product_by_id(product_id: int) -> Optional[Dict[str, Any]]:
    """Fetch a single active product by primary key."""
    with db_cursor(dictionary=True) as cur:
        cur.execute(
            "SELECT * FROM products WHERE product_id = %s AND is_active = 1",
            (product_id,),
        )
        return cur.fetchone()


def list_products(
    search: str = "",
    category: str = "All",
    sort_by: str = "product_name",
    descending: bool = False,
    low_stock_only: bool = False,
) -> List[Dict[str, Any]]:
    """Query active products with optional search, category filter, and safe sorting."""
    clauses = ["is_active = 1"]
    params: List[Any] = []

    search_clean = (search or "").strip()
    if search_clean:
        like = f"%{search_clean}%"
        clauses.append("(product_code LIKE %s OR product_name LIKE %s OR category LIKE %s OR description LIKE %s)")
        params.extend([like, like, like, like])

    if category and category != "All":
        clauses.append("category = %s")
        params.append(category)

    if low_stock_only:
        clauses.append("quantity <= min_stock_threshold")

    order_col = ALLOWED_SORT_COLUMNS.get(sort_by, "product_name")
    order_dir = "DESC" if descending else "ASC"
    where_sql = " AND ".join(clauses)

    query = f"SELECT * FROM products WHERE {where_sql} ORDER BY {order_col} {order_dir}, product_id ASC"
    with db_cursor(dictionary=True) as cur:
        cur.execute(query, tuple(params))
        return cur.fetchall()


def list_categories() -> List[str]:
    """Return sorted distinct categories across active products."""
    with db_cursor(dictionary=False) as cur:
        cur.execute("SELECT DISTINCT category FROM products WHERE is_active = 1 ORDER BY category ASC")
        return [row[0] for row in cur.fetchall() if row[0]]


def get_low_stock_products() -> List[Dict[str, Any]]:
    """Return active products at or below their minimum stock threshold."""
    return list_products(low_stock_only=True, sort_by="quantity", descending=False)


def count_active_products() -> int:
    """Return the count of active products in inventory."""
    with db_cursor(dictionary=False) as cur:
        cur.execute("SELECT COUNT(*) FROM products WHERE is_active = 1")
        row = cur.fetchone()
        return int(row[0]) if row else 0
