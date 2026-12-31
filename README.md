# Stock WhatsApp Alert Dashboard

Local dashboard to configure stock watchlists and send daily WhatsApp price alerts (CallMeBot).

## What it supports
- Add tracker routes one by one: **stocks (array) + WhatsApp number + API key**
- View already configured list: **which stocks -> which number**
- Enable/disable/delete routes
- Dry-run preview and "Send now"
- Scheduler command for **Mon-Fri 09:35** (market days)

## 1) Install
```powershell
cd C:\Users\HP\Proj\stock_dashboard
pip install -r requirements.txt
```

## 2) Run dashboard
```powershell
cd C:\Users\HP\Proj\stock_dashboard
python -m streamlit run app.py
```
Or double-click `start_dashboard.bat`.

## 3) Configure CallMeBot (per receiving number)
CallMeBot works per receiving WhatsApp number. Each number gets its own API key.

For each number:
1. Save the CallMeBot contact on that phone.
2. From that same phone's WhatsApp, send the activation message from:
   https://www.callmebot.com/blog/free-api-whatsapp-messages/
3. Copy the API key returned by CallMeBot.
4. In dashboard, enter that number + that key + stocks.

Example:
- `919876543210` + `apikey_1` + `TCS.NS`
- `919123456789` + `apikey_2` + `ITC.NS`

## 4) Test alert
```powershell
python stock_alert.py --dry-run
python stock_alert.py
```

## 5) Schedule (daily 09:35, Mon-Fri)
Run once in PowerShell:
```powershell
schtasks /Create /SC WEEKLY /D MON,TUE,WED,THU,FRI /TN "StockWhatsAppAlert" /TR "\"C:\Users\HP\Proj\stock_dashboard\run_alert.bat\"" /ST 09:35 /F
```

## Config file
`config.json` stores routes and settings. The dashboard edits this file.

## Notes
- Stock prices are fetched using Yahoo Finance (`yfinance`).
- This is informational only, not investment advice.
- Weekends are skipped by setting; exchange holidays are not auto-detected.