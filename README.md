# Stock Alert Dashboard (Indian Market)

Streamlit dashboard + scheduled WhatsApp alerts for an NSE/BSE watchlist.
Live prices come from Yahoo Finance (`yfinance`); messages are sent with Twilio WhatsApp (Telegram is also supported).

## Features
- **Routes**: create, edit, view, test, enable/disable, duplicate, delete. Each route has its own stocks, provider, destination and IST times.
- **Stocks master**: search live symbols, add/edit/delete tickers, pick them per route.
- **Scheduled alerts**: GitHub Actions runs at 09:30, 12:00 and 15:00 IST (Mon-Fri) and sends only routes scheduled for that slot.
- **Smart message**: ticker-only lines with price, change and %, `[BIG MOVE]` / `[RISE]` / `[DIP]` tags, a `Summary: X up · Y down` block, Nifty 50 and Bank Nifty points, plus Top 3 Up / Top 3 Down.
- **Big-move filter**: `notify_only_big_move_pct` (Test & Schedule tab). `0` = always send; above `0` = skip that run when no stock in the route moves at least that % from the previous close.
- **Auto NSE holidays**: official NSE weekday closures for 2026 and 2027 are built in (toggle + extra manual dates in settings). Holidays and weekends are skipped automatically; manual runs (`--force`) still send.
- **Market status strip**: market open/closed/holiday, next scheduled alert, and the last GitHub Actions run status with a link to the run.
- **Failure alert**: if a scheduled workflow run fails, a short WhatsApp failure notice is sent to enabled routes.
- **Mobile-first PWA**: responsive layout, swipeable tabs, and "Add to Home Screen" support with app icons.
- **Auth**: signed, expiring session cookie (HMAC-SHA256, default 7 days). The old permanent `?auth=` query link is no longer accepted.
- **Config source of truth**: private Google Sheet (`settings`, `stock_master`, `routes`) with a local JSON fallback.

## 1) Install & run locally
```powershell
cd C:\Users\HP\Proj\stock_dashboard
pip install -r requirements.txt
python -m streamlit run app.py
```

## 2) Secrets
Copy `.streamlit/secrets.toml.example` (or create `.streamlit/secrets.toml`, gitignored):

```toml
APP_USER = "sabarish"
APP_PASSWORD = "choose-a-strong-password"
AUTH_SECRET = "long-random-string"      # optional; changing it signs out all devices
AUTH_SESSION_DAYS = 7                   # optional
GOOGLE_SHEET_ID = "your-sheet-id"
GOOGLE_SERVICE_ACCOUNT_JSON = '''{ ...service account json... }'''
GITHUB_REPO = "pksabarish/stock_dashboard"   # optional, default shown
GITHUB_TOKEN = ""                            # optional; only needed for private repos / rate limits
```

- Twilio credentials live in the `routes` worksheet (or env vars `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `TWILIO_TO_NUMBER` for a single fallback route).
- The dashboard saves a local backup to `config.local.json` (gitignored), never to the tracked `config.json`.

## 3) Command line
```powershell
python stock_alert.py --dry-run            # preview, no messages sent
python stock_alert.py                      # send enabled routes due now
python stock_alert.py --at-time 09:30      # only routes scheduled at 09:30 IST
python stock_alert.py --force              # run even on a weekend / market holiday
```

## 4) GitHub Actions
Workflow: `.github/workflows/stock-alert.yml`
- Cron: `0 4 * * 1-5` (09:30 IST), `30 6 * * 1-5` (12:00 IST), `30 9 * * 1-5` (15:00 IST).
- Repository secrets: `GOOGLE_SHEET_ID`, `GOOGLE_SERVICE_ACCOUNT_JSON`, plus `TWILIO_*` fallbacks.
- Scheduled runs respect weekends + auto/manual NSE holidays. Manual `workflow_dispatch` runs pass `--force` and can send any day/slot.
- Failure step: if the job fails, `--notify-failure` sends a WhatsApp note with the run URL to enabled routes.

## 5) Notes
- Informational only, not investment advice.
- `sent_log.json` (local) stores the last dashboard test/send results; it is gitignored.
