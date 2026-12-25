# WHATSAPP_SETUP.md — free test mode with Meta's official Cloud API

Official API only (no WhatsApp Web, Selenium, unofficial libraries or QR tricks). Dashboard labels below
are from Meta's own "Cloud API Get Started" guide (updated Nov 4, 2026). Meta changes its dashboard often:
if a label differs, follow Meta's guide: https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started

You need: a Facebook account, and your **personal WhatsApp** on your phone. No new SIM, no payment.

## A. One-time Meta setup
1. Go to https://developers.facebook.com and log in; register as a developer if asked.
2. **Create app** (App Dashboard) → name + email → choose the use case **"Connect with customers through WhatsApp"** → choose or create a *business portfolio* → **Create app**.
3. You land on *Customize use case ▸ Connect on WhatsApp ▸ Quickstart*. Click **Start using the API** → *API Setup*.
4. Connect a *Messaging account* (Meta may have created one). This gives you Meta's **test phone number**.
5. On *API Setup*: **Generate access token** → copy into `.env` as `WHATSAPP_ACCESS_TOKEN`. This is **temporary** and expires quickly (commonly ~24 h), so expect to regenerate it.
6. Under the **From** number, copy the **Phone number ID** → `WHATSAPP_PHONE_NUMBER_ID`. (Keep the Messaging account ID too → optional `WHATSAPP_BUSINESS_ACCOUNT_ID`.)
7. In the **To** box, add **your personal WhatsApp number** (with country code, e.g. 91…) and verify it with the code WhatsApp sends. Only numbers on this list can receive from the test number (Meta's test number allows a handful of recipients).
8. Send Meta's sample message, then **reply to it from your phone** — this opens the **24-hour customer-service window** needed for free-form replies.
9. App secret: **App settings ▸ Basic ▸ App secret ▸ Show** → `WHATSAPP_APP_SECRET`.
10. Invent a verify token (see ENV_SETUP.md) → `WHATSAPP_VERIFY_TOKEN`.
11. Authorize your own number inside SmartBill (desktop ▸ WhatsApp AI) — otherwise the bot answers "Unauthorized sender".

## B. Webhook
Start the backend and tunnel first (LOCAL_TESTING_GUIDE.md), then in the dashboard open **WhatsApp ▸ Configuration** (webhooks):
- **Callback URL:** `https://<your-tunnel-address>/webhook`
- **Verify token:** exactly your `WHATSAPP_VERIFY_TOKEN` → **Verify and save**
- Subscribe to the **messages** field.
Verification fails (403) if the token differs, or (503) if the backend has no verify token.

## C. Test
From your phone, message the test number:
1. `today sales` → instant reply (no Gemini needed).
2. With `GEMINI_API_KEY` set: `Create an invoice for Rahul. 2 A4 Copier Paper` → you get a **preview** (no invoice yet).
3. Reply `CONFIRM` → invoice created, stock reduced once, PDF arrives. Replying `CONFIRM` again does nothing. `CANCEL` discards.
Payment is **Pending unless you say so**: e.g. "… paid by UPI" or "… paid 500 cash".

## D. Troubleshooting (common Meta error codes)
| Symptom | Likely cause |
|---|---|
| Error 190 in logs | Token expired → generate a new one, update `.env`, restart. |
| Error 131030 | Recipient not on the allowed list (step 7). |
| Error 131047 | No user message in the last 24 h → message the number first. |
| Webhook verify fails | Tunnel URL changed, or token mismatch. |
| 403 on POST | `WHATSAPP_APP_SECRET` wrong (signature check). |
| Messages ignored | Event for another phone number ID, or the sender has a WhatsApp **username** hiding their phone number (see below). |

**Usernames (BSUID):** Meta's 2026 webhook docs say the sender's phone (`from`) can be omitted when a user adopted a
WhatsApp username. SmartBill authorizes by phone number, so it **cannot verify** such a sender and refuses (with an explanation).

## E. Production later (not free, not tested here)
- A business-controlled phone number registered to the WhatsApp Business Platform, business portfolio/verification as Meta requires.
- A **permanent token**: Business Settings ▸ *System users* ▸ add ▸ *Assign assets* (your app: Manage app; your WhatsApp account: Manage WhatsApp Business accounts) ▸ *Generate token* with `business_management`, `whatsapp_business_messaging`, `whatsapp_business_management`.
- Stable public **HTTPS** hosting (a tunnel URL is not hosting; free Render sleeps and delays replies).
- Pricing (third-party summaries of Meta's rate card, checked Dec 2026 — **verify on Meta's pricing page**): messages customers send are free; since 1 Oct 2026 free-form replies are free only for the first 1,000 per business number per month, then ≈ ₹0.115 each; utility/authentication templates ≈ ₹0.115; marketing ≈ ₹0.8631 (before GST). Outside the 24-hour window you need an **approved template** (priced).
- Nothing in this project activates paid services.
