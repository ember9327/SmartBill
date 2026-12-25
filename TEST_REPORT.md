# TEST_REPORT.md

Environment: Linux sandbox, Python 3.12, **real MySQL 8.0.46** (local, throwaway), FastAPI/uvicorn. No internet access to Meta or Google.

## Result: `pytest` → **83 passed** (41 original + 22 new unit/mocked + 20 new real-MySQL). Without MySQL: 63 passed, 20 skipped.

## 1. Unit tests (no network/DB)
Original 41 (unchanged, still pass) · `tests/test_config.py` (11): defaults, legacy aliases, missing vars with guidance, placeholders,
production strictness, masking, log redaction, CLI exit codes.

## 2. Mocked API tests (FastAPI TestClient; Meta/Workflow replaced by recorders — **not live Meta**)
`tests/test_webhook_events.py` (11): GET verify ok / bad token 403 / no token 503 · invalid, missing, wrong-secret signature 403 ·
sender taken from payload `from`, not from text · status updates separated · unsupported types/fields/other phone-number-id ignored ·
username-only sender routed to refusal · malformed JSON 400 / odd shapes 200 · background failure still ACKs and tells user ·
per-sender rate limit · startup fails fast with readable error · startup OK when configured.

## 3. Real MySQL integration (no DB mocking; Meta = recorder, Gemini = canned parser)
Schema re-init preserves data · all money columns DECIMAL · desktop invoice: snapshots, stock deducted, partial payment, overpayment rejected ·
history unchanged after product edit · numbering independent per business, cross-business product refused · settings edit reaches `businesses` ·
unauthorized sender creates nothing · **preview writes no invoice/stock; CONFIRM creates exactly one; PDF generated (ReportLab) and "sent"; audit row written; second CONFIRM does nothing** ·
Meta re-delivery of same message id ignored · unstated payment ⇒ Pending · partial payment needs/uses amount · preview total == issued total incl. exempt item ·
price changed after preview ⇒ blocked, nothing written · stock sold elsewhere ⇒ clean rollback · ambiguous customer not guessed ·
CANCEL · business isolation · **4 threads CONFIRM simultaneously ⇒ exactly 1 invoice, stock deducted once** · username-only sender + duplicate.

## 4. Live local-server checks (real uvicorn + curl + real MySQL; still no Meta)
Health OK (DB connected) · GET verify 200/403 · POST bad signature 403 · POST validly-signed message → 200, processed in background, logged as `unauthorized`,
recorded in `whatsapp_messages` · missing config ⇒ server refuses to start with the 4 missing variables listed · **0 occurrences of secrets in the server log** ·
`schema.sql` executed twice via `mysql` CLI (Workbench-equivalent): OK, row preserved, 18 tables.
(The outgoing reply failed with "Name or service not known" because the sandbox has no internet — expected, and handled without crashing.)

## 5. NOT tested (could not be, and not claimed)
- **Actual Meta test-number tests** (no Meta account/credentials): real webhook handshake from Meta, real message delivery, real PDF upload/send, real 24-hour-window behaviour, the dashboard click-path (taken from Meta's docs, not clicked).
- **Gemini live** parsing (no key): only the schema/prompt and the deterministic paths were tested. Test with a real key before relying on it.
- **Tkinter desktop UI** (no display): I did not launch screens. I checked call-compatibility by reading (`get_business_settings()` and `create_invoice(...)` keep their old signatures) — please click through Billing, Settings and Payments once.
- **Cloudflare tunnel** and Windows/PowerShell/Workbench steps (written from standard usage; run on Linux equivalents only).
- **Upgrading a real v1 database** (v1 DDL is not in the ZIP): `run_safe_migrations` was not exercised on genuine v1 data. Back up first (desktop Backup screen) and run `python -m database.db_setup --migrate`.
- Load/performance; hosting/Docker/Render files.

## 6. Bugs found by testing (and fixed)
`id = 1` SQL (invoice/payment/settings) · preview≠invoice for exempt/cess items · unchecked price drift · "Partially Paid" ⇒ Paid · wrong-customer guessing ·
split confirmation transaction · slow webhook ACK · silent drop of BSUID senders · split business identity. (Two further failures during development were mistakes in my own tests and were corrected.)

## 7. Behaviour changes you should know about
Unstated payment is now **Pending** (was Paid) · preview now shows payment line · financial year computed from invoice date (was constant `2026-27`) ·
Settings edits also update `businesses` · default Graph API `v23.0` (was `v21.0`) · bad/missing config stops the API at startup.
