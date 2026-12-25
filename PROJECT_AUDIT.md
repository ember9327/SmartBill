# PROJECT_AUDIT.md — SmartBill AI

Audit of the uploaded `SmartBill.zip`, done **before** any change. Evidence comes from running the code
against a real MySQL 8.0.46 server, not just reading it.

## 1. Architecture (as found)

| Layer | Files | Notes |
|---|---|---|
| Desktop app | `main.py`, `ui/*` (Tkinter) | 13 screens. Not runnable in my Linux sandbox (no display) — UI code was read, not run. |
| Business logic | `modules/*` (customers, inventory, invoices, payments, reports, settings) | **Written for the old single-business v1 schema.** |
| Services | `services/*` (billing_engine, gst_engine, business, stock, supplier, audit, backup, e-invoice) | Business-aware (v2). One central GST engine. |
| WhatsApp backend | `whatsapp/app.py`, `meta_client.py`, `gemini_service.py`, `invoice_workflow.py` | FastAPI + official Meta Cloud API + Gemini. |
| PDF | `documents/pdf_generator.py` (ReportLab) | Works (tested). `utils/pdf_generator.py` is an older duplicate. |
| Database | `database/schema.sql`, `db_setup.py` (+ idempotent additive migrations), `db_connection.py` | 18 tables, InnoDB, DECIMAL money. Migration approach = `db_setup.py`; `migrations/002…sql` is only a placeholder. |
| Deploy | `Dockerfile`, `Procfile`, `render.yaml` | Untouched. |

## 2. Module status (measured)

| Feature | Status before | Evidence |
|---|---|---|
| Schema creation / seeding | Works | 23 statements, all required tables created. |
| Reads: dashboard, inventory, customers, suppliers, stock, audit, GST, products | Works | 16 zero-argument read functions OK. |
| **Invoice creation (desktop *and* WhatsApp CONFIRM)** | **BROKEN on a fresh v2 database** | `1054 Unknown column 'id'`: SQL used `business_settings WHERE id = 1`, but v2 has `business_id` as key. |
| **Settings screen, invoice-number preview** | **BROKEN** (same cause) | |
| **Payments** | **BROKEN** (same cause) | |
| Existing 41 tests | Pass | …but they fake the DB cursor, so none could catch the above. |
| Webhook GET verify / HMAC signature | Works | |
| WhatsApp preview → CONFIRM design | Sound idea, gaps below | |
| Gemini parsing | Implemented; **never run** (no key) | CONFIRM/CANCEL are deterministic (good). |
| E-invoice / IRP | Honest stub (never fabricates IRNs) | Needs real IRP credentials. |

## 3. Database (as found)
Tables: businesses, business_settings, users, whatsapp_authorized_numbers, suppliers, products,
inventory_movements, customers, invoices, invoice_items, payments, document_files, einvoice_records,
whatsapp_messages (UNIQUE `meta_message_id`), whatsapp_sessions (UNIQUE `idempotency_key`),
audit_logs, backup_history, schema_migrations. Invoices unique on `(business_id, invoice_number)`.
**No schema change was needed or made.**

## 4. Errors and risks found
1. **Critical:** `id = 1` SQL in `invoice_service`, `payment_service`, `settings` (above).
2. **No `business_id` anywhere in `modules/`** despite README claiming multi-business; `DEFAULT_BUSINESS_ID` was never read.
3. Invoice INSERT omitted `business_id`, HSN/unit/cess/exempt snapshots, `source`, `created_by`, financial year (DB default `'2026-27'` forever).
4. Preview passed cess/exempt/HSN to the engine; `create_invoice` did not → **preview total could differ from issued total**.
5. `expected_grand_total` was stored in the draft but **never compared** → prices not truly revalidated.
6. Gemini `"Partially Paid"` with no amount silently became **fully Paid** (engine default); an unstated payment defaulted to **Paid**.
7. Customer match was `LIKE '%name%' LIMIT 1` → "Rahul" could silently pick the wrong customer.
8. Confirmation used two separate commits (claim, then create) — crash window; now one transaction.
9. Webhook did all slow work (Gemini, DB, PDF, replies) before answering Meta → timeouts and retries.
10. Rate limit keyed on IP (behind a tunnel everyone shares one IP).
11. Status updates not handled; malformed JSON → HTTP 500.
12. **Split business identity:** desktop PDFs read `business_settings`, WhatsApp PDFs read `businesses` → GSTIN/name edits in Settings never reached WhatsApp invoices.
13. Env names differ from your brief (`META_APP_SECRET`…); Graph API default `v21.0` is stale (Meta's current guide uses `v23.0`); no startup validation; `.env` in the ZIP pinned `v21.0`.
14. **2026 Meta change:** webhooks may omit `from` when a user has a WhatsApp username (BSUID). Old code silently dropped such messages.

## 5. Implementation plan (carried out — see TEST_REPORT.md)
Config module → fix v2 SQL in modules (minimal, signature-compatible) → atomic, revalidating WhatsApp confirm →
webhook hardening → tests against real MySQL → docs.

## 6. Still open after my work
See "Remaining limitations" in README.md and TEST_REPORT.md.
