"""Safe PDF preview/open/print helpers for Windows printers & POS thermal printers."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Tuple, Union

from utils.helpers import open_file_with_default_app


def preview_pdf(file_path: Union[str, Path]) -> Tuple[bool, str]:
    """Open a PDF in the default viewer for visual preview."""
    try:
        open_file_with_default_app(file_path)
        return True, f"Opened PDF preview: {file_path}"
    except Exception as exc:
        return False, f"Failed to open PDF preview: {exc}"


def print_pdf(file_path: Union[str, Path]) -> Tuple[bool, str]:
    """Send a PDF to the OS default printer with honest error reporting.

    On Windows, uses ``os.startfile(path, 'print')`` which invokes the registered
    PDF handler's print verb (e.g., Adobe Reader, Edge, SumatraPDF).
    """
    target = Path(file_path).resolve()
    if not target.exists():
        return False, f"Cannot print: PDF file not found at {target}."

    try:
        if sys.platform.startswith("win"):
            os.startfile(str(target), "print")  # type: ignore[attr-defined]
            return True, f"Print job sent to default Windows printer for {target.name}."
        elif sys.platform in ("darwin", "linux"):
            result = subprocess.run(["lp", str(target)], capture_output=True, text=True, timeout=15)
            if result.returncode == 0:
                return True, f"Sent {target.name} to default printer via lp."
            return False, f"Printer command failed: {result.stderr.strip() or result.stdout.strip()}"
        return False, f"Direct printing is not supported on platform '{sys.platform}'. Open the PDF manually to print."
    except OSError as exc:
        return False, (
            f"Could not print '{target.name}': {exc}\n"
            "Ensure a default printer and PDF viewer with print support are configured in Windows."
        )
    except Exception as exc:
        return False, f"Unexpected print error: {exc}"
