# SmartBill AI — Business Management, GST Invoicing, Inventory & WhatsApp AI System

**SmartBill AI** is a modular, commercial-grade business management platform for Indian shopkeepers and small businesses with two connected interfaces sharing **one authoritative MySQL database** and **one trusted billing/GST engine**:

1. **Desktop Application** (`main.py`) — Python, Tkinter/ttk, MySQL, Pandas, Matplotlib, ReportLab, openpyxl.
2. **Cloud WhatsApp AI Backend** (`whatsapp/app.py`) — FastAPI, Official Meta WhatsApp Business Cloud API, Google Gemini API (`google-genai`).

> **Important Compliance & Verification Disclaimers**
> - SmartBill AI helps calculate GST (CGST+SGST vs IGST, Cess, Exempt, Bill of Supply) using your configured business/product data and validates conditional particulars aligned with CGST Rule 46. It does **not** replace professional CA/tax-advisor review or constitute automated legal compliance certification.
> - GSTIN checks validate **format only**, not active GST registration.
> - SmartBill AI **never fabricates IRNs, acknowledgement numbers, or QR codes**. E-invoicing (Rule 48(4)) requires genuine authorized IRP API credentials.
> - GST summary reports are **for accountant review only** — they are **not** automatically filed GST returns.
> - External integrations (MySQL, Meta WhatsApp Cloud API, Google Gemini API, IRP) are clearly marked *Awaiting Credentials* until real keys are configured in `.env`.

---

## Desktop Application — All 13 Sections

1. **Dashboard** — Live KPIs (today's sales, monthly/total sales, cash collected, outstanding receivables, products, customers, low-stock alerts, recent invoices) + embedded Matplotlib charts.
2. **Billing / Create Invoice** — Multi-item cart, live stock validation, Decimal-exact GST & discount calculations, PDF generation.
3. **Invoice History & Audit Trail** — Search/filter, historical snapshots, record payments, print PDF, 80mm thermal POS receipt, safe void workflow restoring stock.
4. **Inventory Management** — Full CRUD with HSN/SAC, unit, barcode, Cess, exempt toggle, supplier link, low-stock/out-of-stock highlights.
5. **Customer Management** — Full CRUD, GSTIN format check, purchase history, outstanding dues.
6. **Supplier Management** — Vendor directory, product linking, record stock purchases logged into `inventory_movements`.
7. **Payments & Receivables** — Unified collected receipts ledger vs pending/partially paid invoices.
8. **Sales Reports** — Pandas analytics, 4 Matplotlib charts (`FigureCanvasTkAgg`), CSV export.
9. **Inventory Reports** — Cost vs retail valuation, stock movement history ledger, Excel `.xlsx` export.
10. **GST Reports** — Rate-wise summary, HSN/SAC summary, B2B/B2C counts, Credit/Debit notes, Excel `.xlsx` export.
11. **WhatsApp AI** — Live readiness indicators (Meta API, Webhook HMAC secret, Gemini API, IRP) + multi-business authorized E.164 phone-number management.
12. **Business Settings** — Legal/trade name, GSTIN, state code, prefixes, terms, round-off, MySQL setup dialog.
13. **Backup & Restore** — Verified SHA-256 ZIP backups (MySQL snapshot + generated PDFs), integrity checker, safe restore with zip-slip protection.

---

## Setup & Exact Commands

### 1. Install Dependencies
```powershell
cd C:\Users\HP\Desktop\Python\SmartBill
C:\Users\HP\Desktop\Python\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Configure Environment (`.env`)
```powershell
Copy-Item .env.example .env
python -m config --component api    # validates and shows what is missing (secrets masked)
```
Every variable is explained in **ENV_SETUP.md**. Existing `.env` files keep working (old `META_*`/`BACKEND_*` names are still accepted).

### 3. Initialize or Migrate MySQL Database
```powershell
# Fresh install (creates all 17 SmartBill AI tables)
C:\Users\HP\Desktop\Python\.venv\Scripts\python.exe -m database.db_setup

# Safe additive migration for existing SmartBill v1 databases
C:\Users\HP\Desktop\Python\.venv\Scripts\python.exe -m database.db_setup --migrate

# Optional demo supplier, products & customers (testing only)
C:\Users\HP\Desktop\Python\.venv\Scripts\python.exe -m database.db_setup --seed
```

### 4. Start the Desktop App
```powershell
C:\Users\HP\Desktop\Python\.venv\Scripts\python.exe main.py
```

### 5. Start the WhatsApp AI FastAPI Backend
```powershell
C:\Users\HP\Desktop\Python\.venv\Scripts\python.exe -m uvicorn whatsapp.app:app --host 0.0.0.0 --port 8000
```
Health check: `http://localhost:8000/health`

### 6. Run All Automated Tests
```powershell
C:\Users\HP\Desktop\Python\.venv\Scripts\python.exe -m pytest -v
```

---

## WhatsApp (official Meta Cloud API) & Gemini
Free test mode (Meta's test number + your own WhatsApp): **WHATSAPP_SETUP.md** · local tunnel & commands: **LOCAL_TESTING_GUIDE.md** ·
audit of what was found/fixed: **PROJECT_AUDIT.md** · test evidence: **TEST_REPORT.md**.

Flow: natural-language message -> **preview only** (real MySQL prices/GST/stock) -> exact **CONFIRM** from the same authorized
number -> invoice + stock + audit committed in one transaction -> PDF sent. Payment is *Pending* unless the sender states otherwise.

### Remaining limitations
- Meta live tests, Gemini live parsing and the Tkinter desktop screens were **not run** by me (no credentials/display) — see TEST_REPORT.md.
- `modules/customers|inventory|reports` (desktop) still assume one business; invoicing, payments, settings and WhatsApp are business-scoped.
- Senders using a WhatsApp username that hides their phone number cannot be verified and are refused.
- Invoice numbers are `prefix + calendar year + sequence`; the financial year is stored separately (computed from the date).
- A tunnel is not production hosting; the temporary Meta token expires quickly.

## Cloud Deployment & Honest Hosting Cost Guide

Included deployment files: `Dockerfile`, `Procfile`, `render.yaml`.

| Option | Cost | Always-On? | Notes |
|---|---|---|---|
| **Render Free Web Service** | Free | **No** (sleeps after ~15 min idle) | Good for testing only; delayed cold-start webhook replies |
| **Render Starter / Railway / Fly.io** | ~\$5–\$7/month | **Yes** | True always-on HTTPS container for reliable WhatsApp webhooks |
| **Managed MySQL (Aiven / Railway / DigitalOcean / RDS)** | Free trial / ~\$5–\$15/mo | **Yes** | Required so cloud FastAPI backend & desktop app share one secure MySQL DB (do NOT expose local PC MySQL directly to the internet) |

> Do not activate any paid hosting or API tier without verifying current provider pricing.

---

## Printing Setup

- **A4 Inkjet/Laser Printers:** Click **Print Invoice** in Invoice History (uses Windows' registered PDF print verb with honest error reporting if no printer/viewer is configured).
- **80mm / 58mm Thermal POS Printers:** Click **Thermal 80mm** in Invoice History to generate compact POS receipts (marked as compact receipts, not substitutes for full legally required Tax Invoices).
