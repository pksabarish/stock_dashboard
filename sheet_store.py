import json
import os
from typing import Any

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def _get_secret(name: str, default: str = "") -> str:
    # Streamlit secrets may not be available in plain python context
    val = os.environ.get(name, "")
    if val:
        return val
    try:
        import streamlit as st
        return str(st.secrets.get(name, default) or default)
    except Exception:
        return default


def is_sheet_configured() -> bool:
    return bool(_get_secret("GOOGLE_SHEET_ID")) and bool(_get_secret("GOOGLE_SERVICE_ACCOUNT_JSON"))


def _client():
    import gspread
    from google.oauth2.service_account import Credentials

    raw = _get_secret("GOOGLE_SERVICE_ACCOUNT_JSON")
    info = json.loads(raw)
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    return gspread.authorize(creds)


def _open_sheet():
    sheet_id = _get_secret("GOOGLE_SHEET_ID")
    return _client().open_by_key(sheet_id)


def _ws(sh, title: str, headers: list[str]):
    try:
        ws = sh.worksheet(title)
    except Exception:
        ws = sh.add_worksheet(title=title, rows=200, cols=max(10, len(headers)))
        ws.append_row(headers)
    existing = ws.row_values(1)
    if existing != headers:
        # ensure headers exist (don't overwrite data)
        if not existing:
            ws.append_row(headers)
    return ws


def _bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v or "").strip().lower()
    return s in ("1", "true", "yes", "y", "on")


def _list(v: Any) -> list[str]:
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    s = str(v or "").strip()
    if not s:
        return []
    # allow JSON list or comma separated
    if s.startswith("["):
        try:
            arr = json.loads(s)
            if isinstance(arr, list):
                return [str(x).strip() for x in arr if str(x).strip()]
        except Exception:
            pass
    return [x.strip() for x in s.replace(";", ",").split(",") if x.strip()]


def load_config_from_sheet() -> dict:
    sh = _open_sheet()
    settings_ws = _ws(sh, "settings", ["key", "value"])
    stocks_ws = _ws(sh, "stock_master", ["name", "ticker"])
    routes_ws = _ws(sh, "routes", [
        "name","enabled","provider","phone","watchlist","watchlist_names","schedule_times",
        "twilio_account_sid","twilio_auth_token","twilio_from_number","twilio_to_number",
        "telegram_bot_token","telegram_chat_id","callmebot_apikey"
    ])

    # settings
    shared = {
        "weekdays_only": True,
        "drop_threshold_pct": -1.0,
        "rise_threshold_pct": 1.0,
        "schedule_times": ["09:30", "12:00", "15:00"],
        "market_label": "Indian Share Market",
        "holidays": [],
        "notify_only_big_move_pct": 0.0,
    }
    for row in settings_ws.get_all_records():
        key = str(row.get("key", "")).strip()
        val = row.get("value", "")
        if not key:
            continue
        if key in ("weekdays_only",):
            shared[key] = _bool(val)
        elif key in ("drop_threshold_pct", "rise_threshold_pct", "notify_only_big_move_pct"):
            try:
                shared[key] = float(val)
            except Exception:
                pass
        elif key in ("schedule_times", "holidays"):
            shared[key] = _list(val)
        else:
            shared[key] = str(val)

    # stocks
    stock_master = []
    for row in stocks_ws.get_all_records():
        name = str(row.get("name", "")).strip()
        ticker = str(row.get("ticker", "")).strip().upper()
        if name and ticker:
            stock_master.append({"name": name, "ticker": ticker})

    # routes
    routes = []
    for row in routes_ws.get_all_records():
        name = str(row.get("name", "")).strip()
        if not name:
            continue
        route = {
            "name": name,
            "enabled": _bool(row.get("enabled", True)),
            "provider": str(row.get("provider", "twilio_whatsapp")).strip() or "twilio_whatsapp",
            "phone": str(row.get("phone", "")).strip(),
            "watchlist": _list(row.get("watchlist", "")),
            "watchlist_names": _list(row.get("watchlist_names", "")),
            "schedule_times": _list(row.get("schedule_times", "")),
            "twilio": {
                "account_sid": str(row.get("twilio_account_sid", "")).strip(),
                "auth_token": str(row.get("twilio_auth_token", "")).strip(),
                "from_number": str(row.get("twilio_from_number", "whatsapp:+14155238886")).strip() or "whatsapp:+14155238886",
                "to_number": str(row.get("twilio_to_number", "")).strip(),
            },
            "telegram": {
                "bot_token": str(row.get("telegram_bot_token", "")).strip(),
                "chat_id": str(row.get("telegram_chat_id", "")).strip(),
            },
            "callmebot": {
                "apikey": str(row.get("callmebot_apikey", "")).strip(),
            },
        }
        routes.append(route)

    return {"shared": shared, "stock_master": stock_master, "routes": routes}


def _clear_and_write(ws, headers: list[str], rows: list[list[Any]]):
    ws.clear()
    ws.update("A1", [headers] + rows)


def save_config_to_sheet(config: dict) -> tuple[bool, str]:
    sh = _open_sheet()
    settings_ws = _ws(sh, "settings", ["key", "value"])
    stocks_ws = _ws(sh, "stock_master", ["name", "ticker"])
    routes_ws = _ws(sh, "routes", [
        "name","enabled","provider","phone","watchlist","watchlist_names","schedule_times",
        "twilio_account_sid","twilio_auth_token","twilio_from_number","twilio_to_number",
        "telegram_bot_token","telegram_chat_id","callmebot_apikey"
    ])

    shared = config.get("shared", {}) or {}
    settings_rows = []
    for key in ["weekdays_only","drop_threshold_pct","rise_threshold_pct","schedule_times","market_label","holidays","notify_only_big_move_pct"]:
        val = shared.get(key, "")
        if isinstance(val, (list, dict)):
            val = json.dumps(val, ensure_ascii=False)
        settings_rows.append([key, val])
    _clear_and_write(settings_ws, ["key", "value"], settings_rows)

    stock_rows = [[m.get("name", ""), m.get("ticker", "")] for m in (config.get("stock_master") or [])]
    _clear_and_write(stocks_ws, ["name", "ticker"], stock_rows)

    route_rows = []
    for r in (config.get("routes") or []):
        tw = r.get("twilio") or {}
        tg = r.get("telegram") or {}
        cb = r.get("callmebot") or {}
        route_rows.append([
            r.get("name", ""),
            "TRUE" if r.get("enabled", True) else "FALSE",
            r.get("provider", "twilio_whatsapp"),
            r.get("phone", ""),
            ",".join(r.get("watchlist") or []),
            ",".join(r.get("watchlist_names") or []),
            ",".join(r.get("schedule_times") or []),
            tw.get("account_sid", ""),
            tw.get("auth_token", ""),
            tw.get("from_number", ""),
            tw.get("to_number", ""),
            tg.get("bot_token", ""),
            tg.get("chat_id", ""),
            cb.get("apikey", ""),
        ])
    _clear_and_write(routes_ws, ["name","enabled","provider","phone","watchlist","watchlist_names","schedule_times","twilio_account_sid","twilio_auth_token","twilio_from_number","twilio_to_number","telegram_bot_token","telegram_chat_id","callmebot_apikey"], route_rows)

    return True, "Saved config to Google Sheet."
