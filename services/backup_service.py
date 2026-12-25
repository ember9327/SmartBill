"""Verified database & document backup/restore service for SmartBill AI."""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from database.db_connection import db_cursor, db_transaction
from services.audit_service import log_audit_event
from utils.helpers import EXPORTS_DIR, PROJECT_ROOT, ensure_unique_path

BACKUPS_DIR = PROJECT_ROOT / "backups"

BACKUP_TABLES = (
    "businesses",
    "business_settings",
    "suppliers",
    "products",
    "customers",
    "inventory_movements",
    "invoices",
    "invoice_items",
    "payments",
    "document_files",
    "einvoice_records",
    "whatsapp_authorized_numbers",
    "audit_logs",
)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return str(obj)
    return str(obj)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def create_full_backup(
    target_dir: Optional[Path] = None,
    backup_type: str = "MANUAL",
    notes: str = "",
    business_id: int = 1,
    actor: str = "desktop",
) -> Dict[str, Any]:
    """Export all MySQL tables + generated PDFs into a verified SHA-256 ZIP archive."""
    folder = Path(target_dir) if target_dir else BACKUPS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_path = ensure_unique_path(folder / f"SmartBillAI_Backup_{stamp}.zip")

    dump: Dict[str, Any] = {
        "meta": {
            "app": "SmartBill AI",
            "created_at": datetime.now().isoformat(),
            "tables": list(BACKUP_TABLES),
        },
        "data": {},
    }

    with db_cursor(dictionary=True) as cur:
        for tbl in BACKUP_TABLES:
            cur.execute(f"SELECT * FROM `{tbl}`")
            dump["data"][tbl] = cur.fetchall()

    payload_bytes = json.dumps(dump, default=_json_default, indent=2).encode("utf-8")

    pdf_count = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("database_dump.json", payload_bytes)
        if EXPORTS_DIR.exists():
            for pdf in EXPORTS_DIR.rglob("*.pdf"):
                arcname = f"documents/{pdf.relative_to(EXPORTS_DIR).as_posix()}"
                zf.write(pdf, arcname=arcname)
                pdf_count += 1

    # Verify archive integrity immediately
    with zipfile.ZipFile(zip_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Backup archive failed integrity verification at member: {bad}")
        if "database_dump.json" not in zf.namelist():
            raise RuntimeError("Backup verification failed: database_dump.json missing.")

    checksum = _sha256_file(zip_path)
    size_bytes = zip_path.stat().st_size

    with db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO backup_history (business_id, backup_type, file_path, size_bytes, sha256_hash, status, notes)
            VALUES (%s, %s, %s, %s, %s, 'VERIFIED', %s)
            """,
            (business_id, backup_type, str(zip_path), size_bytes, checksum, notes or f"PDFs included: {pdf_count}"),
        )
        log_audit_event(business_id, "BACKUP_CREATED", "backup", zip_path.name, f"{size_bytes} bytes, sha256={checksum[:12]}", actor=actor, cursor=cur)

    return {
        "file_path": str(zip_path),
        "size_bytes": size_bytes,
        "sha256_hash": checksum,
        "pdf_count": pdf_count,
        "tables": len(BACKUP_TABLES),
        "row_count": sum(len(rows) for rows in dump["data"].values()),
    }


def verify_backup_archive(zip_path: Path) -> Dict[str, Any]:
    """Verify ZIP integrity and summarize tables/documents inside before restoring."""
    path = Path(zip_path)
    if not path.exists():
        raise FileNotFoundError(f"Backup file not found: {path}")
    with zipfile.ZipFile(path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt backup archive member: {bad}")
        if "database_dump.json" not in zf.namelist():
            raise RuntimeError("Not a valid SmartBill AI backup (missing database_dump.json).")
        dump = json.loads(zf.read("database_dump.json").decode("utf-8"))
        pdf_members = [n for n in zf.namelist() if n.startswith("documents/") and n.lower().endswith(".pdf")]
    return {
        "created_at": dump.get("meta", {}).get("created_at", "unknown"),
        "tables": {k: len(v) for k, v in dump.get("data", {}).items()},
        "pdf_count": len(pdf_members),
        "sha256_hash": _sha256_file(path),
    }


def restore_from_backup(zip_path: Path, restore_documents: bool = True) -> Dict[str, Any]:
    """Restore database tables and PDFs from a verified SmartBill AI backup archive."""
    info = verify_backup_archive(zip_path)
    with zipfile.ZipFile(zip_path, "r") as zf:
        dump = json.loads(zf.read("database_dump.json").decode("utf-8"))
        data = dump["data"]

        with db_transaction() as (_conn, cur):
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            try:
                for tbl in BACKUP_TABLES:
                    if tbl not in data:
                        continue
                    cur.execute(f"DELETE FROM `{tbl}`")
                    rows = data[tbl]
                    if not rows:
                        continue
                    cols = list(rows[0].keys())
                    col_sql = ", ".join(f"`{c}`" for c in cols)
                    placeholders = ", ".join(["%s"] * len(cols))
                    sql = f"INSERT INTO `{tbl}` ({col_sql}) VALUES ({placeholders})"
                    values = [tuple(row.get(c) for c in cols) for row in rows]
                    cur.executemany(sql, values)
            finally:
                cur.execute("SET FOREIGN_KEY_CHECKS = 1")

        restored_pdfs = 0
        if restore_documents:
            for member in zf.namelist():
                if member.startswith("documents/") and member.lower().endswith(".pdf"):
                    rel = member[len("documents/"):]
                    target = (EXPORTS_DIR / rel).resolve()
                    # Prevent path traversal (zip-slip)
                    if not str(target).startswith(str(EXPORTS_DIR.resolve())):
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(zf.read(member))
                    restored_pdfs += 1

    return {"restored_tables": info["tables"], "restored_pdfs": restored_pdfs}


def list_backup_history(limit: int = 50) -> List[Dict[str, Any]]:
    with db_cursor(dictionary=True) as cur:
        cur.execute("SELECT * FROM backup_history ORDER BY backup_id DESC LIMIT %s", (int(limit),))
        return cur.fetchall()
