# ENV_SETUP.md — every setting explained

1. Copy the template: `Copy-Item .env.example .env`
2. Fill in values (open `.env` in VS Code). `.env` is git-ignored. **Never share it or paste it into chats.**
3. Check: `python -m config` (desktop) or `python -m config --component api` (WhatsApp backend). Secrets are shown masked.

> **If you already have a `.env`:** it keeps working. Old names are accepted: `META_APP_SECRET`,
> `META_GRAPH_API_VERSION`, `BACKEND_HOST`, `BACKEND_PORT`. If it contains `META_GRAPH_API_VERSION=v21.0`,
> change it to `WHATSAPP_API_VERSION=v23.0` (Meta's current guide uses v23.0 — re-check Meta's changelog).

| Variable | Needed? | What / where to get it |
|---|---|---|
| `APP_ENV` | optional | `development` (default) or `production` (strict checks: DB password, https URL). |
| `LOG_LEVEL` | optional | `INFO` (default), `DEBUG` for troubleshooting. |
| `DEFAULT_BUSINESS_ID` | optional | Business the desktop app uses. `1` unless you added more businesses. |
| `DB_HOST` `DB_PORT` `DB_NAME` `DB_USER` `DB_PASSWORD` | **required** | Your MySQL. Defaults: localhost, 3306, smartbill_db, root. `DB_PASSWORD` is what you chose when installing MySQL. |
| `WHATSAPP_ACCESS_TOKEN` | **required for WhatsApp** | Meta dashboard → WhatsApp → API Setup → *Generate access token* (temporary; expires quickly). |
| `WHATSAPP_PHONE_NUMBER_ID` | **required for WhatsApp** | Same page, shown under the *From* number. |
| `WHATSAPP_VERIFY_TOKEN` | **required for WhatsApp** | You invent it (≥16 random characters). Same value goes into Meta's webhook settings. |
| `WHATSAPP_APP_SECRET` | **required for WhatsApp** | Meta dashboard → App settings → Basic → *App secret*. Used to verify webhook signatures. |
| `WHATSAPP_BUSINESS_ACCOUNT_ID` | optional | Shown on API Setup ("Messaging account ID"). Not used by the code today. |
| `WHATSAPP_API_VERSION` | optional | Default `v23.0`. |
| `GEMINI_API_KEY` | optional | Google AI Studio. Without it only exact commands work (CONFIRM, CANCEL, "today sales", "low stock", "outstanding"). Natural-language invoicing needs it. |
| `GEMINI_MODEL` | optional | Default `gemini-2.5-flash` (check Google's current model list). |
| `API_HOST` / `API_PORT` | optional | Defaults `0.0.0.0` / `8000`. |
| `PUBLIC_BASE_URL` | optional (dev) / required (prod) | Your public https address; only used to print the webhook URL. |
| `CONFIRMATION_TTL_MINUTES` | optional | How long an invoice preview stays confirmable (15). |
| `RATE_LIMIT_PER_MINUTE` | optional | Messages per sender per minute (30). |
| `IRP_*` | optional | Only if you have e-invoicing (IRP) credentials. |

Not included on purpose: `APP_SECRET_KEY` and `DEBUG` — nothing in this code uses them.
Generate a verify token: `python -c "import secrets; print(secrets.token_urlsafe(24))"`
