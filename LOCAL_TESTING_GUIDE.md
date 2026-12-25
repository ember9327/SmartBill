# LOCAL_TESTING_GUIDE.md — Windows, VS Code, Python, MySQL Workbench

## 1. One-time setup (PowerShell, in the project folder)
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked:  Set-ExecutionPolicy -Scope Process Bypass
python -m pip install -r requirements.txt
Copy-Item .env.example .env           # then edit .env (ENV_SETUP.md); skip if you already have one
python -m config --component api      # shows what is still missing (secrets masked)
python -m database.db_setup           # creates/upgrades MySQL (add --seed for demo data)
```
## 2. Run the tests
```powershell
python -m pytest -q
```
The 20 real-database tests need MySQL and use a throwaway database (`smartbill_it_<pid>`, dropped afterwards). Set
`$env:SMARTBILL_TEST_DB_PASSWORD="your-mysql-password"` first (user defaults to root); without MySQL they are skipped.

## 3. Start things (separate terminals, venv activated)
```powershell
python main.py                                                       # desktop app
python -m uvicorn whatsapp.app:app --host 0.0.0.0 --port 8000        # WhatsApp backend
```
Check: http://localhost:8000/health . The backend **refuses to start** and lists what is missing if WhatsApp settings are absent.

## 4. Expose it with a free tunnel (development only)
Meta must reach your PC over public HTTPS. Cloudflare's free "quick tunnel" needs no account:
```powershell
winget install --id Cloudflare.cloudflared
cloudflared tunnel --url http://localhost:8000
```
It prints `https://<random>.trycloudflare.com`. Your webhook URL is that + `/webhook`.
**Caveats:** this is not hosting — the URL changes every restart (update Meta's Callback URL each time), it stops when your PC sleeps,
and quick tunnels are for testing. (I could not run the tunnel in my environment; confirm the current command in Cloudflare's docs. ngrok's free plan is an alternative.)

## 5. Connect and test
Follow WHATSAPP_SETUP.md sections B–C. Watch the backend terminal: it logs message IDs and outcomes, never tokens or message text.

## 6. Offline test of the webhook (no Meta needed)
Signed requests like Meta's are exercised by `tests/test_webhook_events.py` and the real-database workflow in `tests/test_integration_mysql.py`.
