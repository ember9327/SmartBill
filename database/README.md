# database/ — MySQL setup (Windows, MySQL Workbench or command line)

**Which file?** The project already has its own mechanism, so I kept it instead of adding a competing
`setup.sql`: **`database/schema.sql`** is the full, re-runnable schema (`CREATE … IF NOT EXISTS`), and
`python -m database.db_setup` runs it plus safe additive upgrades for older (v1) databases. No schema
changes were needed for the WhatsApp work.

## Option A — Python (recommended)
```powershell
python -m database.db_setup            # create/upgrade (safe to repeat; never deletes data)
python -m database.db_setup --seed     # OPTIONAL: demo products/customers, for testing only
python -m database.db_setup --migrate  # only the additive v1 -> v2 column upgrades
```
Uses your `.env` (`DB_*`). Works with any `DB_NAME`.

## Option B — MySQL Workbench
1. Connect to your local instance → **File ▸ Open SQL Script…** → choose `database/schema.sql`.
2. Click the lightning-bolt ▸ (Execute). Refresh the Schemas panel: `smartbill_db` appears.
   (This file hard-codes the name `smartbill_db`; for another name use Option A.)

## Option C — command line
```powershell
mysql -u root -p < database\schema.sql
```

## Verified
Running `schema.sql` twice on MySQL 8.0.46 succeeded and kept existing rows (see TEST_REPORT.md).

## Design guarantees
DECIMAL for all money · per-business unique invoice/receipt numbers · invoice items are snapshots
(editing a product later never changes old invoices) · invoice creation, stock deduction, payment and
(for WhatsApp) the confirmation claim + audit log commit in **one transaction** · `whatsapp_messages.meta_message_id`
is UNIQUE (duplicate webhook deliveries) · `whatsapp_sessions` confirmation is claimed once.

## Authorize a WhatsApp number
Desktop app → **WhatsApp AI** → add the owner's number with country code (e.g. `+91 98xxxxxxxx`).
Only authorized numbers can use the bot; each number maps to exactly one business.

## Backups
Use the desktop **Backup & Restore** screen. Do not commit SQL dumps (they hold customer data; `.gitignore` blocks common names).
