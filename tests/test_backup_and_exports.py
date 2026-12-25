"""Tests for Excel (.xlsx) workbook export and backup archive verification."""

import json
import zipfile
from pathlib import Path
import pandas as pd

from services.backup_service import verify_backup_archive
from services.export_service import export_excel_workbook


def test_excel_workbook_export(tmp_path: Path):
    df1 = pd.DataFrame([{"Invoice": "SB-001", "Total": 1180.0}])
    df2 = pd.DataFrame([{"GST%": 18, "Tax": 180.0}])
    out = export_excel_workbook({"Invoices": df1, "GST": df2}, "test_wb", target_path=tmp_path / "wb.xlsx")
    assert out.exists() and out.stat().st_size > 2000


def test_verify_backup_archive(tmp_path: Path):
    zpath = tmp_path / "sample_backup.zip"
    dump = {"meta": {"created_at": "2026-12-20T21:00:00"}, "data": {"products": [{"id": 1}], "customers": []}}
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("database_dump.json", json.dumps(dump))
        zf.writestr("documents/invoices/inv1.pdf", b"%PDF-1.4 sample")

    info = verify_backup_archive(zpath)
    assert info["pdf_count"] == 1
    assert info["tables"]["products"] == 1
    assert len(info["sha256_hash"]) == 64
