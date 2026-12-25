"""Invoice history, detail inspection, payment recording, PDF regeneration & safe voiding."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Dict, Optional

from database.db_connection import DatabaseError
from modules.invoice_service import get_invoice_details, list_invoices, void_invoice
from modules.payment_service import record_payment
from modules.settings import get_business_settings
from ui.theme import COLORS, FONTS, Card, add_labeled_entry, center_dialog, create_treeview
from utils.helpers import (
    INVOICES_DIR,
    PAYMENT_METHODS,
    PAYMENT_STATUSES,
    RECEIPTS_DIR,
    format_currency,
    format_date,
    format_datetime,
    open_file_with_default_app,
    sanitize_filename,
)
from documents.pdf_generator import generate_invoice_pdf, generate_receipt_pdf, generate_thermal_receipt_pdf
from documents.print_service import print_pdf
from utils.validators import ValidationError, parse_date_string


class RecordPaymentDialog(tk.Toplevel):
    """Modal dialog to record a follow-up payment on Pending/Partially Paid invoices."""

    def __init__(self, parent: tk.Widget, invoice: Dict[str, Any]):
        super().__init__(parent)
        self.invoice = invoice
        self.payment_result: Optional[Dict[str, Any]] = None
        self.title(f"Record Payment — {invoice['invoice_number']}")
        self.configure(bg=COLORS["surface"])
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)

        self.amount_var = tk.StringVar(value=f"{invoice['balance_due']:.2f}")
        self.method_var = tk.StringVar(value="UPI")
        self.note_var = tk.StringVar()

        hdr = tk.Frame(self, bg=COLORS["navy"], height=50)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(hdr, text=f"Record Payment — {invoice['invoice_number']}", bg=COLORS["navy"], fg="#FFFFFF", font=FONTS["subtitle"]).pack(side="left", padx=16)

        body = tk.Frame(self, bg=COLORS["surface"])
        body.pack(fill="both", expand=True, padx=16, pady=12)
        body.grid_columnconfigure(0, weight=1)

        tk.Label(
            body,
            text=f"Customer: {invoice['customer_name']}   |   Balance Due: {format_currency(invoice['balance_due'])}",
            bg=COLORS["info_bg"], fg=COLORS["info"], font=FONTS["small_bold"], padx=8, pady=6, anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=6, pady=(0, 8))

        add_labeled_entry(body, 1, "Amount Received (₹) *", self.amount_var, column=0)

        tk.Label(body, text="Payment Method *", bg=COLORS["surface"], font=FONTS["small_bold"]).grid(row=4, column=0, sticky="w", padx=6, pady=(6, 1))
        ttk.Combobox(body, textvariable=self.method_var, values=list(PAYMENT_METHODS), state="readonly").grid(row=5, column=0, sticky="ew", padx=6, pady=(0, 4))

        add_labeled_entry(body, 3, "Reference / Note (optional)", self.note_var, column=0)

        btns = tk.Frame(body, bg=COLORS["surface"])
        btns.grid(row=8, column=0, sticky="ew", padx=6, pady=(12, 0))
        ttk.Button(btns, text="Cancel", style="Secondary.TButton", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Save Payment & Receipt", style="Success.TButton", command=self._save).pack(side="right")

        center_dialog(self, parent, 430, 340)

    def _save(self) -> None:
        try:
            self.payment_result = record_payment(
                invoice_id=int(self.invoice["invoice_id"]),
                amount_received=self.amount_var.get(),
                payment_method=self.method_var.get(),
                reference_note=self.note_var.get(),
            )
            self.destroy()
        except (ValidationError, DatabaseError) as exc:
            messagebox.showerror("Payment Error", str(exc), parent=self)


class InvoiceDetailsDialog(tk.Toplevel):
    """Modal viewer displaying complete invoice snapshot, items, and payment receipts."""

    def __init__(self, parent: tk.Widget, invoice: Dict[str, Any], on_generate_receipt):
        super().__init__(parent)
        self.invoice = invoice
        self._on_generate_receipt = on_generate_receipt
        self.title(f"Invoice Details — {invoice['invoice_number']}")
        self.configure(bg=COLORS["bg"])
        self.transient(parent)
        self.grab_set()

        hdr = tk.Frame(self, bg=COLORS["danger"] if invoice["status"] == "VOIDED" else COLORS["navy"], height=54)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        title_txt = f"{invoice['invoice_number']} — {invoice['customer_name']}"
        if invoice["status"] == "VOIDED":
            title_txt += f"  [VOIDED: {invoice.get('void_reason', '')}]"
        tk.Label(hdr, text=title_txt, bg=hdr["bg"], fg="#FFFFFF", font=FONTS["subtitle"]).pack(side="left", padx=18)

        body = tk.Frame(self, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=16, pady=12)

        meta = Card(body, padding=10)
        meta.pack(fill="x", pady=(0, 10))
        info_text = (
            f"Date: {format_datetime(invoice['invoice_date'])}   |   "
            f"Tax Type: {'Intra-State (CGST+SGST)' if invoice['tax_type'] == 'INTRA_STATE' else 'Inter-State (IGST)'}   |   "
            f"Grand Total: {format_currency(invoice['grand_total'])}   |   "
            f"Paid: {format_currency(invoice['amount_paid'])}   |   "
            f"Balance: {format_currency(invoice['balance_due'])}"
        )
        tk.Label(meta.body, text=info_text, bg=COLORS["surface"], fg=COLORS["text"], font=FONTS["body_bold"], anchor="w").pack(fill="x")

        tk.Label(body, text="Line Items (Historical Snapshot)", bg=COLORS["bg"], fg=COLORS["navy"], font=FONTS["section"], anchor="w").pack(fill="x", pady=(2, 4))
        w1, item_tree = create_treeview(
            body,
            columns=[
                ("code", "Code", 80, "w"),
                ("name", "Product", 210, "w"),
                ("qty", "Qty", 50, "e"),
                ("price", "Unit ₹", 90, "e"),
                ("disc", "Disc ₹", 80, "e"),
                ("taxable", "Taxable ₹", 95, "e"),
                ("gst", "GST%", 60, "e"),
                ("tax", "Tax ₹", 85, "e"),
                ("total", "Total ₹", 95, "e"),
            ],
            height=7,
        )
        w1.pack(fill="both", expand=True, pady=(0, 10))
        for idx, it in enumerate(invoice.get("items", [])):
            item_tree.insert(
                "", "end",
                values=(
                    it["product_code_snapshot"],
                    it["product_name_snapshot"],
                    it["quantity"],
                    format_currency(it["unit_price"]),
                    format_currency(it["discount_amount"]),
                    format_currency(it["taxable_value"]),
                    f"{it['gst_rate']}%",
                    format_currency(it["line_tax_total"]),
                    format_currency(it["line_total"]),
                ),
                tags=("odd" if idx % 2 == 0 else "even",),
            )

        tk.Label(body, text="Payment Receipts", bg=COLORS["bg"], fg=COLORS["navy"], font=FONTS["section"], anchor="w").pack(fill="x", pady=(2, 4))
        w2, pay_tree = create_treeview(
            body,
            columns=[
                ("rcp", "Receipt #", 130, "w"),
                ("date", "Date", 150, "w"),
                ("method", "Method", 110, "center"),
                ("amt", "Amount", 110, "e"),
                ("note", "Note", 240, "w"),
                ("state", "Status", 80, "center"),
            ],
            height=5,
        )
        w2.pack(fill="x")
        self._payments = invoice.get("payments", [])
        for idx, pay in enumerate(self._payments):
            tag = "voided" if pay.get("is_voided") else ("odd" if idx % 2 == 0 else "even")
            pay_tree.insert(
                "", "end",
                iid=str(idx),
                values=(
                    pay["receipt_number"],
                    format_datetime(pay["payment_date"]),
                    pay["payment_method"],
                    format_currency(pay["amount_received"]),
                    pay.get("reference_note") or "-",
                    "VOIDED" if pay.get("is_voided") else "Valid",
                ),
                tags=(tag,),
            )

        btns = tk.Frame(body, bg=COLORS["bg"])
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(
            btns, text="Export Selected Receipt PDF", style="Primary.TButton",
            command=lambda: self._export_receipt(pay_tree),
        ).pack(side="left")
        ttk.Button(btns, text="Close", style="Secondary.TButton", command=self.destroy).pack(side="right")

        center_dialog(self, parent, 900, 560)

    def _export_receipt(self, tree: ttk.Treeview) -> None:
        sel = tree.selection()
        if not sel:
            messagebox.showinfo("Select Receipt", "Please select a payment receipt row first.", parent=self)
            return
        pay = self._payments[int(sel[0])]
        self._on_generate_receipt(pay, self.invoice)


class HistoryFrame(tk.Frame):
    """Invoice history list with search, filters, PDF regeneration, payments & safe voiding."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._search_var = tk.StringVar()
        self._pay_status_var = tk.StringVar(value="All")
        self._inv_status_var = tk.StringVar(value="All")
        self._from_var = tk.StringVar()
        self._to_var = tk.StringVar()
        self._status_var = tk.StringVar(value="")
        self._build_ui()

    def populate_top_actions(self, container: tk.Frame) -> None:
        ttk.Button(container, text="+ New Invoice", style="Primary.TButton", command=lambda: self.app.navigate("invoice")).pack(side="left", padx=4)
        ttk.Button(container, text="Refresh", style="Secondary.TButton", command=self.refresh).pack(side="left", padx=4)

    def _build_ui(self) -> None:
        bar = Card(self, padding=10)
        bar.pack(fill="x", pady=(0, 10))

        row1 = tk.Frame(bar.body, bg=COLORS["surface"])
        row1.pack(fill="x", pady=(0, 6))
        tk.Label(row1, text="Search:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        se = ttk.Entry(row1, textvariable=self._search_var, width=22)
        se.pack(side="left", padx=(0, 10))
        se.bind("<Return>", lambda _e: self._load_table())

        tk.Label(row1, text="Payment:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        ttk.Combobox(row1, textvariable=self._pay_status_var, values=["All"] + list(PAYMENT_STATUSES), state="readonly", width=13).pack(side="left", padx=(0, 10))

        tk.Label(row1, text="Record:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 4))
        ttk.Combobox(row1, textvariable=self._inv_status_var, values=["All", "ACTIVE", "VOIDED"], state="readonly", width=10).pack(side="left", padx=(0, 10))

        tk.Label(row1, text="From:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 3))
        ttk.Entry(row1, textvariable=self._from_var, width=11).pack(side="left", padx=(0, 6))
        tk.Label(row1, text="To:", bg=COLORS["surface"], font=FONTS["small_bold"]).pack(side="left", padx=(0, 3))
        ttk.Entry(row1, textvariable=self._to_var, width=11).pack(side="left", padx=(0, 8))

        ttk.Button(row1, text="Apply", style="Navy.TButton", command=self._load_table).pack(side="left", padx=(0, 4))
        ttk.Button(row1, text="Reset", style="Secondary.TButton", command=self._reset).pack(side="left")

        row2 = tk.Frame(bar.body, bg=COLORS["surface"])
        row2.pack(fill="x")
        ttk.Button(row2, text="View Details", style="Secondary.TButton", command=self._view_selected).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Generate / Save PDF", style="Primary.TButton", command=self._regenerate_pdf).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Print Invoice", style="Secondary.TButton", command=self._print_selected).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Thermal 80mm", style="Secondary.TButton", command=self._thermal_selected).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Record Payment", style="Success.TButton", command=self._record_payment).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Void / Cancel Invoice", style="Danger.TButton", command=self._void_selected).pack(side="right")

        wrap, self.tree = create_treeview(
            self,
            columns=[
                ("number", "Invoice #", 125, "w"),
                ("date", "Date", 100, "w"),
                ("customer", "Customer", 190, "w"),
                ("tax_type", "Supply", 95, "center"),
                ("total", "Grand Total", 105, "e"),
                ("paid", "Paid", 100, "e"),
                ("balance", "Balance", 100, "e"),
                ("method", "Method", 95, "center"),
                ("status", "Status", 105, "center"),
            ],
            height=17,
        )
        wrap.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _e: self._view_selected())

        footer = tk.Frame(self, bg=COLORS["bg"])
        footer.pack(fill="x", pady=(6, 0))
        tk.Label(footer, textvariable=self._status_var, bg=COLORS["bg"], fg=COLORS["text_muted"], font=FONTS["small"]).pack(side="left")
        tk.Label(
            footer,
            text="Audit Policy: Completed invoices cannot be deleted. Use Void / Cancel to preserve history and restore stock.",
            bg=COLORS["bg"], fg=COLORS["text_muted"], font=FONTS["small"],
        ).pack(side="right")

    def show_disconnected(self) -> None:
        for row in self.tree.get_children():
            self.tree.delete(row)
        self._status_var.set("Connect MySQL to view invoice history.")

    def refresh(self) -> None:
        if not self.app.db_ready:
            self.show_disconnected()
            return
        self._load_table()

    def _load_table(self) -> None:
        if not self.app.db_ready:
            return
        try:
            start_d = parse_date_string(self._from_var.get(), "From date") if self._from_var.get().strip() else None
            end_d = parse_date_string(self._to_var.get(), "To date") if self._to_var.get().strip() else None
            rows = list_invoices(
                search=self._search_var.get(),
                payment_status=self._pay_status_var.get(),
                status_filter=self._inv_status_var.get(),
                start_date=start_d,
                end_date=end_d,
            )
        except ValidationError as exc:
            messagebox.showwarning("Invalid Filter", str(exc), parent=self)
            return
        except DatabaseError as exc:
            self.app.handle_db_error(exc)
            return

        for row in self.tree.get_children():
            self.tree.delete(row)

        for idx, inv in enumerate(rows):
            if inv["status"] == "VOIDED":
                tag = "voided"
                status_lbl = "VOIDED"
            else:
                status_lbl = inv["payment_status"]
                tag = {"Paid": "paid", "Pending": "pending", "Partially Paid": "partial"}.get(
                    status_lbl, "odd" if idx % 2 == 0 else "even"
                )
            supply_lbl = "Intra-State" if inv["tax_type"] == "INTRA_STATE" else "Inter-State"
            self.tree.insert(
                "", "end",
                iid=str(inv["invoice_id"]),
                values=(
                    inv["invoice_number"],
                    format_date(inv["invoice_date"]),
                    inv["customer_name"],
                    supply_lbl,
                    format_currency(inv["grand_total"]),
                    format_currency(inv["amount_paid"]),
                    format_currency(inv["balance_due"]),
                    inv["payment_method"],
                    status_lbl,
                ),
                tags=(tag,),
            )

        self._status_var.set(f"Showing {len(rows)} invoice(s) • Date filter format: YYYY-MM-DD")

    def _reset(self) -> None:
        self._search_var.set("")
        self._pay_status_var.set("All")
        self._inv_status_var.set("All")
        self._from_var.set("")
        self._to_var.set("")
        self._load_table()

    def _selected_id(self) -> Optional[int]:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select Invoice", "Please select an invoice row first.", parent=self)
            return None
        return int(sel[0])

    def _view_selected(self) -> None:
        iid = self._selected_id()
        if iid is None:
            return
        try:
            invoice = get_invoice_details(iid)
            InvoiceDetailsDialog(self, invoice, on_generate_receipt=self._export_receipt_pdf)
        except (ValidationError, DatabaseError) as exc:
            messagebox.showerror("Error", str(exc), parent=self)

    def _export_receipt_pdf(self, payment: Dict[str, Any], invoice: Dict[str, Any]) -> None:
        try:
            settings = get_business_settings()
            RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
            chosen = filedialog.askdirectory(
                title="Choose folder to save Payment Receipt PDF",
                initialdir=str(RECEIPTS_DIR),
                parent=self,
            )
            folder = Path(chosen) if chosen else RECEIPTS_DIR
            path = generate_receipt_pdf(
                payment, invoice, settings,
                output_path=folder / f"Receipt_{sanitize_filename(payment['receipt_number'])}.pdf",
            )
            if messagebox.askyesno("Receipt Saved", f"Saved to:\n{path}\n\nOpen now?", parent=self):
                open_file_with_default_app(path)
        except Exception as exc:
            messagebox.showerror("PDF Error", f"Failed to generate receipt PDF:\n{exc}", parent=self)

    def _regenerate_pdf(self) -> None:
        iid = self._selected_id()
        if iid is None:
            return
        try:
            invoice = get_invoice_details(iid)
            settings = get_business_settings()
            INVOICES_DIR.mkdir(parents=True, exist_ok=True)
            chosen = filedialog.askdirectory(
                title="Choose folder to save Invoice PDF (existing files are never overwritten)",
                initialdir=str(INVOICES_DIR),
                parent=self,
            )
            folder = Path(chosen) if chosen else INVOICES_DIR
            path = generate_invoice_pdf(
                invoice, settings,
                output_path=folder / f"Invoice_{sanitize_filename(invoice['invoice_number'])}.pdf",
            )
            if messagebox.askyesno("Invoice PDF Saved", f"Saved to:\n{path}\n\nOpen PDF now?", parent=self):
                open_file_with_default_app(path)
        except Exception as exc:
            messagebox.showerror("PDF Error", f"Could not generate PDF:\n{exc}", parent=self)

    def _print_selected(self) -> None:
        iid = self._selected_id()
        if iid is None:
            return
        try:
            invoice = get_invoice_details(iid)
            settings = get_business_settings()
            INVOICES_DIR.mkdir(parents=True, exist_ok=True)
            path = generate_invoice_pdf(
                invoice, settings,
                output_path=INVOICES_DIR / f"Invoice_{sanitize_filename(invoice['invoice_number'])}.pdf",
            )
            ok, msg = print_pdf(path)
            if ok:
                messagebox.showinfo("Print Job Sent", msg, parent=self)
            else:
                messagebox.showerror("Print Failed", msg, parent=self)
        except Exception as exc:
            messagebox.showerror("Print Error", f"Could not print invoice:\n{exc}", parent=self)

    def _thermal_selected(self) -> None:
        iid = self._selected_id()
        if iid is None:
            return
        try:
            invoice = get_invoice_details(iid)
            settings = get_business_settings()
            path = generate_thermal_receipt_pdf(invoice, settings, width_mm=80)
            if messagebox.askyesno("Thermal Receipt Ready", f"80mm POS receipt saved to:\n{path}\n\nOpen preview now?", parent=self):
                open_file_with_default_app(path)
        except Exception as exc:
            messagebox.showerror("Thermal PDF Error", str(exc), parent=self)

    def _record_payment(self) -> None:
        iid = self._selected_id()
        if iid is None:
            return
        try:
            invoice = get_invoice_details(iid)
        except (ValidationError, DatabaseError) as exc:
            messagebox.showerror("Error", str(exc), parent=self)
            return

        if invoice["status"] != "ACTIVE":
            messagebox.showwarning("Voided Invoice", "Payments cannot be recorded on a voided invoice.", parent=self)
            return
        if float(invoice["balance_due"]) <= 0:
            messagebox.showinfo("Already Paid", f"Invoice {invoice['invoice_number']} has no balance due.", parent=self)
            return

        dlg = RecordPaymentDialog(self, invoice)
        self.wait_window(dlg)
        if dlg.payment_result:
            updated = get_invoice_details(iid)
            self._load_table()
            if messagebox.askyesno(
                "Payment Recorded",
                f"Receipt {dlg.payment_result['receipt_number']} saved for {format_currency(dlg.payment_result['amount_received'])}.\n"
                f"Remaining Balance: {format_currency(dlg.payment_result['remaining_balance'])}\n\n"
                "Generate PDF payment receipt now?",
                parent=self,
            ):
                self._export_receipt_pdf(dlg.payment_result, updated)

    def _void_selected(self) -> None:
        iid = self._selected_id()
        if iid is None:
            return
        try:
            invoice = get_invoice_details(iid)
        except (ValidationError, DatabaseError) as exc:
            messagebox.showerror("Error", str(exc), parent=self)
            return

        if invoice["status"] == "VOIDED":
            messagebox.showinfo("Already Voided", f"Invoice {invoice['invoice_number']} is already voided.", parent=self)
            return

        reason = simpledialog.askstring(
            "Void / Cancel Invoice",
            f"Void invoice {invoice['invoice_number']} ({format_currency(invoice['grand_total'])})?\n\n"
            "This will restore sold product quantities back to inventory and preserve the audit record.\n"
            "Enter cancellation reason:",
            parent=self,
        )
        if reason is None:
            return
        if not reason.strip():
            messagebox.showwarning("Reason Required", "Please provide a reason to void this invoice.", parent=self)
            return
        if not messagebox.askyesno(
            "Confirm Void",
            f"Permanently mark {invoice['invoice_number']} as VOIDED and restore stock?",
            parent=self,
        ):
            return
        try:
            void_invoice(iid, reason)
            messagebox.showinfo(
                "Invoice Voided",
                f"Invoice {invoice['invoice_number']} was voided and inventory stock has been restored.",
                parent=self,
            )
            self._load_table()
        except (ValidationError, DatabaseError) as exc:
            messagebox.showerror("Void Failed", str(exc), parent=self)
