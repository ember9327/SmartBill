"""Excel (.xlsx) and CSV export helpers using Pandas & openpyxl."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

import pandas as pd

from utils.helpers import REPORTS_DIR, ensure_unique_path, sanitize_filename


def export_excel_workbook(
    sheets: Dict[str, pd.DataFrame],
    suggested_name: str,
    target_path: Optional[Path] = None,
) -> Path:
    """Export one or more Pandas DataFrames into a formatted Excel ``.xlsx`` workbook."""
    if target_path is not None:
        final_path = ensure_unique_path(Path(target_path))
    else:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        final_path = ensure_unique_path(REPORTS_DIR / f"{sanitize_filename(suggested_name)}.xlsx")

    with pd.ExcelWriter(final_path, engine="openpyxl") as writer:
        for sheet_name, df in sheets.items():
            safe_sheet = sanitize_filename(sheet_name)[:31] or "Sheet1"
            df.to_excel(writer, sheet_name=safe_sheet, index=False)
            ws = writer.sheets[safe_sheet]
            for col_cells in ws.columns:
                max_len = max((len(str(c.value)) if c.value is not None else 0) for c in col_cells)
                ws.column_dimensions[col_cells[0].column_letter].width = min(max(max_len + 3, 12), 45)
    return final_path
