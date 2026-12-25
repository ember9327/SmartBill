"""Verified Database & Document Backup / Restore UI."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from database.db_connection import DatabaseError
from services.backup_service import (
    BACKUPS_DIR,
    create_full_backup,
    list_backup_history,
    restore_from_backup,
    verify_backup_archive,
)
from ui.theme import COLORS, FONTS, Card, create_treeview
from utils.helpers import format_datetime


class BackupRestoreFrame(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._status_var = tk.StringVar(value="All backups are integrity-checked with SHA-256 checksums.")
        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="Create Full Backup", style="Primary.TButton", command=self._create_backup).pack(side="left", padx=4)
        ttk.Button(container, text="Refresh", style="Secondary.TButton", command=self.refresh).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        actions = Card(self, padding=14)
        actions.pack(fill="x", pady=(0, 10))
        tk.Label(actions.body, text="Database & PDF Document Backup", bg=COLORS["surface"], fg=COLORS["navy"], font=FONTS["subtitle"], anchor="w").pack(fill="x", pady=(0, 4))
        tk.Label(
            actions.body,
            text="Creates a verified ZIP archive containing a complete snapshot of all SmartBill MySQL tables plus generated PDF documents.",
            bg=COLORS["surface"], fg=COLORS["text_muted"], font=FONTS["small"], anchor="w",
        ).pack(fill="x", pady=(0, 10))

        row = tk.Frame(actions.body, bg=COLORS["surface"])
        row.pack(fill="x")
        ttk.Button(row, text="Backup Now (.zip)", style="Primary.TButton", command=self._create_backup).pack(side="left", padx=(0, 8))
        ttk.Button(row, text="Verify Backup File", style="Secondary.TButton", command=self._verify).pack(side="left", padx=(0, 8))
        ttk.Button(row, text="Restore From Backup", style="Danger.TButton", command=self._restore).pack(side="left")

        tk.Label(actions.body, textvariable=self._status_var, bg=COLORS["surface"], fg=COLORS["info"], font=FONTS["small_bold"], anchor="w").pack(fill="x", pady=(8, 0))

        wrap, self.tree = create_treeview(
            self,
            columns=[
                ("date", "Created At", 145, "w"),
                ("type", "Type", 85, "center"),
                ("file", "Archive Path", 320, "w"),
                ("size", "Size (KB)", 85, "e"),
                ("sha", "SHA-256 (prefix)", 125, "w"),
                ("status", "Status", 80, "center"),
                ("notes", "Notes", 140, "w"),
            ],
            height=14,
        )
        wrap.pack(fill="both", expand=True)

    def show_disconnected(self) -> None:
        self._status_var.set("Connect MySQL to create or restore database backups.")
        for r in self.tree.get_children():
            self.tree.delete(r)

    def refresh(self) -> None:
        if not self.app.db_ready:
            self.show_disconnected()
            return
        try:
            rows = list_backup_history()
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return
        for r in self.tree.get_children():
            self.tree.delete(r)
        for idx, b in enumerate(rows):
            self.tree.insert(
                "", "end",
                values=(
                    format_datetime(b["created_at"]), b["backup_type"], b["file_path"],
                    f"{b['size_bytes'] / 1024:.1f}", b["sha256_hash"][:16],
                    b["status"], b.get("notes") or "-",
                ),
                tags=("odd" if idx % 2 == 0 else "even",),
            )

    def _create_backup(self) -> None:
        if not self.app.db_ready:
            self.app.open_db_setup_dialog()
            return
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        chosen = filedialog.askdirectory(title="Select Backup Destination Folder", initialdir=str(BACKUPS_DIR), parent=self)
        target = Path(chosen) if chosen else BACKUPS_DIR
        try:
            res = create_full_backup(target_dir=target)
            msg = (
                f"Backup verified and saved!\n\n"
                f"File: {res['file_path']}\n"
                f"Tables: {res['tables']} ({res['row_count']} rows)\n"
                f"PDFs included: {res['pdf_count']}\n"
                f"SHA-256: {res['sha256_hash'][:20]}..."
            )
            self._status_var.set(f"Last verified backup: {Path(res['file_path']).name}")
            messagebox.showinfo("Backup Verified", msg, parent=self)
            self.refresh()
        except Exception as exc:
            messagebox.showerror("Backup Failed", str(exc), parent=self)

    def _verify(self) -> None:
        path = filedialog.askopenfilename(title="Select Backup ZIP to Verify", initialdir=str(BACKUPS_DIR), filetypes=[("ZIP archives", "*.zip")], parent=self)
        if not path:
            return
        try:
            info = verify_backup_archive(Path(path))
            summary = f"Archive OK!\nCreated: {info['created_at']}\nPDFs: {info['pdf_count']}\nSHA-256: {info['sha256_hash'][:24]}...\n"
            summary += "\nRows per table:\n" + "\n".join(f"• {k}: {v}" for k, v in info["tables"].items())
            messagebox.showinfo("Backup Integrity Verified", summary, parent=self)
        except Exception as exc:
            messagebox.showerror("Corrupt or Invalid Backup", str(exc), parent=self)

    def _restore(self) -> None:
        if not self.app.db_ready:
            self.app.open_db_setup_dialog()
            return
        path = filedialog.askopenfilename(title="Select SmartBill AI Backup ZIP to Restore", initialdir=str(BACKUPS_DIR), filetypes=[("ZIP archives", "*.zip")], parent=self)
        if not path:
            return
        if not messagebox.askyesno(
            "Confirm Full Restore",
            "WARNING: Restoring will replace current database records with the selected backup archive.\n\n"
            "Make sure you have taken a fresh backup first. Continue?",
            parent=self,
        ):
            return
        try:
            res = restore_from_backup(Path(path), restore_documents=True)
            messagebox.showinfo(
                "Restore Complete",
                f"Restored {len(res['restored_tables'])} tables and {res['restored_pdfs']} PDF document(s).",
                parent=self,
            )
            self.refresh()
        except Exception as exc:
            messagebox.showerror("Restore Failed", str(exc), parent=self)
