"""
Stock WhatsApp/Telegram alert engine.

- Reads config.json (routes + shared settings).
- Fetches current/previous close price using yfinance.
- Sends one message per enabled route.
- Supports providers: twilio_whatsapp, telegram, callmebot.

Usage:
  python stock_alert.py --dry-run
  python stock_alert.py
  python stock_alert.py --config config.json
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import math
import os
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

try:
    import yfinance as yf
except Exception:  # pragma: no cover
    yf = None

try:
    import requests
except Exception:  # pragma: no cover
    requests = None


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG = BASE_DIR / "config.local.json" if (BASE_DIR / "config.local.json").exists() else BASE_DIR / "config.json"


@dataclass
class Quote:
    ticker: str
    name: str
    price: Optional[float]
    prev_close: Optional[float]
    currency: str

    @property
    def change(self) -> Optional[float]:
        if self.price is None or self.prev_close is None or self.prev_close == 0:
            return None
        return self.price - self.prev_close

    @property
    def change_pct(self) -> Optional[float]:
        if self.price is None or self.prev_close is None or self.prev_close == 0:
            return None
        return ((self.price - self.prev_close) / self.prev_close) * 100.0


COMMON_TICKERS = {
    "ITC": "ITC.NS",
    "TCS": "TCS.NS",
    "INFOSYS": "INFY.NS",
    "INFY": "INFY.NS",
    "TMPV": "TMPV.NS",
    "TMCV": "TMCV.NS",
    "CIPLA": "CIPLA.NS",
    "DRREDDY": "DRREDDY.NS",
    "DR REDDY": "DRREDDY.NS",
    "WIPRO": "WIPRO.NS",
    "GOLDBEES": "GOLDBEES.NS",
    "GOLD BEES": "GOLDBEES.NS",
    "RELIANCE": "RELIANCE.NS",
    "HDFCBANK": "HDFCBANK.NS",
    "HDFC BANK": "HDFCBANK.NS",
    "SBIN": "SBIN.NS",
    "SBI": "SBIN.NS",
    "LT": "LT.NS",
    "NIFTY": "^NSEI",
    "NIFTY50": "^NSEI",
    "NIFTY 50": "^NSEI",
}


def resolve_ticker(name: str, ticker: str = "") -> str:
    t = str(ticker or "").strip().upper()
    if t:
        return t
    n = str(name or "").strip().upper()
    if not n:
        return ""
    if n in COMMON_TICKERS:
        return COMMON_TICKERS[n]
    # If user typed a ticker-like value in name
    if "." in n or n.startswith("^"):
        return n
    # default guess: NSE stock symbol
    return f"{n}.NS"


def _to_float(x):
    try:
        if x is None:
            return None
        x = float(x)
        if math.isnan(x) or math.isinf(x):
            return None
        return x
    except Exception:
        return None


def _fmt_price(v: Optional[float], currency: str) -> str:
    if v is None:
        return "N/A"
    sym = "Rs." if currency in ("INR", "Rs", "") else f"{currency} "
    if currency == "USD":
        sym = "$"
    if abs(v) >= 1000:
        return f"{sym}{v:,.2f}"
    return f"{sym}{v:.2f}"


def _fmt_change(q: Quote) -> str:
    if q.change is None or q.change_pct is None:
        return "change: N/A"
    sign = "+" if q.change >= 0 else ""
    direction = "UP" if q.change >= 0 else "DOWN"
    return f"{direction} {sign}{q.change:.2f} ({sign}{q.change_pct:.2f}%)"


def _movement_tag(q: Quote, drop_th: float, rise_th: float, big_move_pct: float = 0.0) -> str:
    pct = q.change_pct
    if pct is None:
        return ""
    tags = []
    if pct <= drop_th:
        tags.append("DIP")
    if pct >= rise_th:
        tags.append("RISE")
    if big_move_pct and abs(pct) >= abs(big_move_pct):
        tags.append("BIG MOVE")
    return f" [{', '.join(tags)}]" if tags else ""


def fetch_quote(ticker: str, display_name: str | None = None) -> Quote:
    if yf is None:
        raise RuntimeError("yfinance is not installed. Run: pip install yfinance requests")
    t = yf.Ticker(ticker)
    price = None
    prev_close = None
    currency = ""
    name = display_name or ticker

    # history is reliable across yfinance versions
    try:
        hist = t.history(period="5d", interval="1d", auto_adjust=False)
        if hist is not None and not hist.empty:
            closes = hist["Close"].dropna()
            if len(closes) >= 1:
                price = float(closes.iloc[-1])
            if len(closes) >= 2:
                prev_close = float(closes.iloc[-2])
            elif len(closes) == 1:
                prev_close = float(closes.iloc[-1])
    except Exception:
        pass

    # info fallback (only when history missing)
    if (price is None or prev_close is None) and hasattr(t, "info"):
        try:
            info = t.info
            if isinstance(info, dict):
                price = price if price is not None else _to_float(info.get("regularMarketPrice") or info.get("currentPrice"))
                prev_close = prev_close if prev_close is not None else _to_float(info.get("previousClose") or info.get("regularMarketPreviousClose"))
                currency = currency or info.get("currency") or ""
                if not display_name:
                    name = info.get("shortName") or info.get("longName") or name
        except Exception:
            pass

    # name/currency fallback
    if not display_name:
        try:
            info = t.get_info()
            if isinstance(info, dict):
                name = info.get("shortName") or info.get("longName") or name
                currency = currency or info.get("currency") or ""
        except Exception:
            pass

    return Quote(
        ticker=ticker,
        name=name,
        price=_to_float(price),
        prev_close=_to_float(prev_close),
        currency=currency or "",
    )


def _now_ist() -> dt.datetime:
    # IST = UTC+5:30 (no DST)
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("Asia/Kolkata"))
    except Exception:
        return dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)


def build_message(quotes: list[Quote], route: dict, shared: dict, now: Optional[dt.datetime] = None) -> str:
    now = now or _now_ist()
    date_str = now.strftime("%a, %d %b %Y")
    time_str = now.strftime("%I:%M %p")
    drop_th = float(route.get("drop_threshold_pct", shared.get("drop_threshold_pct", -1.0)))
    rise_th = float(route.get("rise_threshold_pct", shared.get("rise_threshold_pct", 1.0)))
    big_move_pct = float(route.get("notify_only_big_move_pct", shared.get("notify_only_big_move_pct", 0.0)) or 0.0)

    lines = [f"{date_str} | {time_str}", ""]
    dips = []
    ups = []
    for i, q in enumerate(quotes, start=1):
        tag = _movement_tag(q, drop_th, rise_th, big_move_pct=big_move_pct)
        lines.append(f"{i}. {q.name} - {_fmt_price(q.price, q.currency)} - {_fmt_change(q)}{tag}")
        if q.change_pct is not None:
            if q.change_pct <= drop_th:
                dips.append(q)
            elif q.change_pct >= rise_th:
                ups.append(q)

    # Summary: top 3 down stocks
    down_sorted = sorted([q for q in quotes if (q.change_pct is not None and q.change_pct < 0)], key=lambda x: x.change_pct)
    lines.append("")
    lines.append("Summary (Top 3 Down):")
    if down_sorted:
        for q in down_sorted[:3]:
            lines.append(f"- {q.name} ({q.change_pct:+.2f}%)")
    else:
        lines.append("- No down stocks")
    return "\n".join(lines)


def _http_post_form(url: str, data: dict, headers: dict | None = None, timeout: int = 30) -> tuple[bool, str]:
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(url, data=encoded, headers=headers or {}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace").strip()
            status = getattr(resp, "status", 200)
            return (200 <= status < 300), f"HTTP {status}: {body[:300]}"
    except Exception as e:
        # try to surface response body for HTTP errors
        body = ""
        if hasattr(e, "read"):
            try:
                body = e.read().decode("utf-8", errors="replace").strip()
            except Exception:
                body = ""
        return False, f"Request error: {e} {body[:300]}".strip()


def _http_get(url: str, timeout: int = 30) -> tuple[bool, str]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace").strip()
            status = getattr(resp, "status", 200)
            return (200 <= status < 300), f"HTTP {status}: {body[:300]}"
    except Exception as e:
        body = ""
        if hasattr(e, "read"):
            try:
                body = e.read().decode("utf-8", errors="replace").strip()
            except Exception:
                body = ""
        return False, f"Request error: {e} {body[:300]}".strip()


TWILIO_401_HINT = (
    "Twilio authentication failed (401 / error 20003): the Auth Token does not match the Account SID. "
    "Copy the current token from Twilio Console -> Account -> API keys & tokens -> Auth tokens "
    "(use 'View' / 'Create new' if you rotated it), paste it in Routes -> Edit -> Twilio Auth Token -> Save route, then retry."
)


def verify_twilio_account(account_sid: str, auth_token: str, timeout: int = 15) -> tuple[bool, str]:
    """Check that Account SID + Auth Token are a valid pair (no message is sent)."""
    sid = str(account_sid or "").strip()
    tok = str(auth_token or "").strip()
    if not sid or not tok:
        return False, "Twilio Account SID / Auth Token is empty."
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}.json"
    basic = base64.b64encode(f"{sid}:{tok}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {basic}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            name = data.get("friendly_name", "")
            status = data.get("status", "")
            return True, f"Twilio credentials OK (account: {name or sid}, status: {status})."
    except Exception as e:
        body = ""
        if hasattr(e, "read"):
            try:
                body = e.read().decode("utf-8", errors="replace").strip()
            except Exception:
                body = ""
        if "401" in str(e) or "20003" in body:
            return False, TWILIO_401_HINT
        return False, f"Twilio check failed: {e} {body[:200]}".strip()


def send_twilio_whatsapp(message: str, account_sid: str, auth_token: str, from_number: str, to_number: str, timeout: int = 30) -> tuple[bool, str]:
    # from_number/to_number should look like: whatsapp:+14155238886 / whatsapp:+919876543210
    url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
    token = base64.b64encode(f"{account_sid}:{auth_token}".encode("utf-8")).decode("ascii")
    headers = {"Authorization": f"Basic {token}", "Content-Type": "application/x-www-form-urlencoded"}
    data = {"From": from_number, "To": to_number, "Body": message}
    ok, status = _http_post_form(url, data, headers=headers, timeout=timeout)
    if not ok and ("401" in status or "20003" in status):
        status = status + " | " + TWILIO_401_HINT
    return ok, status


def send_telegram(message: str, bot_token: str, chat_id: str, timeout: int = 30) -> tuple[bool, str]:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    # Use POST to avoid URL length issues
    return _http_post_form(url, {"chat_id": chat_id, "text": message}, timeout=timeout)


def _env_or(value: str, env_name: str) -> str:
    v = str(value or "").strip()
    if not v or v.startswith("PASTE_"):
        return os.environ.get(env_name, "").strip()
    return v


def send_message(route: dict, message: str) -> tuple[bool, str]:
    provider = (route.get("provider") or "twilio_whatsapp").strip().lower()

    if provider == "twilio_whatsapp":
        tw = route.get("twilio") or {}
        sid = _env_or(tw.get("account_sid", ""), "TWILIO_ACCOUNT_SID")
        token = _env_or(tw.get("auth_token", ""), "TWILIO_AUTH_TOKEN")
        from_no = _env_or(tw.get("from_number", ""), "TWILIO_FROM_NUMBER") or "whatsapp:+14155238886"
        to_no = _env_or(tw.get("to_number", ""), "TWILIO_TO_NUMBER")
        # allow fallback to route.phone
        if not to_no:
            phone = str(route.get("phone", "")).strip()
            if phone and not phone.startswith("whatsapp:"):
                phone = "whatsapp:+" + phone.lstrip("+")
            to_no = phone
        return send_twilio_whatsapp(message, sid, token, from_no, to_no)

    if provider == "telegram":
        tg = route.get("telegram") or {}
        return send_telegram(message, str(tg.get("bot_token", "")).strip(), str(tg.get("chat_id", "")).strip())

    return False, f"Unknown provider: {provider}. Supported: twilio_whatsapp, telegram"


def is_market_day(now: dt.datetime) -> bool:
    return now.weekday() < 5


def is_holiday(now: dt.datetime, holidays: list[str]) -> bool:
    today = now.strftime("%Y-%m-%d")
    return today in {str(h).strip() for h in (holidays or [])}


def load_config(path: Path, prefer_sheet: bool = True) -> dict:
    # Prefer Google Sheet when configured (works on GitHub Actions / hosted).
    # prefer_sheet=False forces reading the given JSON file (used by dashboard "Send now").
    if prefer_sheet:
        try:
            from sheet_store import is_sheet_configured, load_config_from_sheet
            if is_sheet_configured():
                data = load_config_from_sheet()
                if isinstance(data, dict):
                    data.setdefault("shared", {})
                    data.setdefault("routes", [])
                    data.setdefault("stock_master", [])
                    return data
        except Exception:
            pass

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("config.json must be a JSON object")
    data.setdefault("shared", {})
    data.setdefault("routes", [])
    data.setdefault("stock_master", [])
    return data


def validate_route(route: dict, dry_run: bool) -> list[str]:
    errs = []
    name = route.get("name") or "route"
    watchlist = [str(x).strip() for x in (route.get("watchlist") or []) if str(x).strip()]
    if not watchlist:
        errs.append(f"[{name}] watchlist is empty")
    if dry_run:
        return errs

    provider = (route.get("provider") or "twilio_whatsapp").strip().lower()
    if provider == "twilio_whatsapp":
        tw = route.get("twilio") or {}
        sid = _env_or(tw.get("account_sid", ""), "TWILIO_ACCOUNT_SID")
        token = _env_or(tw.get("auth_token", ""), "TWILIO_AUTH_TOKEN")
        from_no = _env_or(tw.get("from_number", ""), "TWILIO_FROM_NUMBER") or "whatsapp:+14155238886"
        to_no = _env_or(tw.get("to_number", ""), "TWILIO_TO_NUMBER") or str(route.get("phone", "")).strip()
        if not sid:
            errs.append(f"[{name}] Twilio account_sid is missing")
        if not token:
            errs.append(f"[{name}] Twilio auth_token is missing")
        if not from_no:
            errs.append(f"[{name}] Twilio from_number is missing (sandbox: whatsapp:+14155238886)")
        if not to_no or "X" in to_no.upper():
            errs.append(f"[{name}] Twilio to_number/phone is missing")
    elif provider == "telegram":
        tg = route.get("telegram") or {}
        if not str(tg.get("bot_token", "")).strip():
            errs.append(f"[{name}] Telegram bot_token is missing")
        if not str(tg.get("chat_id", "")).strip():
            errs.append(f"[{name}] Telegram chat_id is missing")
    else:
        errs.append(f"[{name}] unknown provider '{provider}' (supported: twilio_whatsapp, telegram)")
    return errs


def _route_times(route: dict, shared: dict) -> list[str]:
    times = route.get("schedule_times") or shared.get("schedule_times") or []
    out = []
    for t in times:
        t = str(t).strip()
        if t:
            # normalize 9:30 -> 09:30
            parts = t.split(":")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                out.append(f"{int(parts[0]):02d}:{int(parts[1]):02d}")
            else:
                out.append(t)
    return out


def append_log(config_path: Path, entry: dict) -> None:
    log_path = config_path.parent / "sent_log.json"
    logs = []
    if log_path.exists():
        try:
            logs = json.loads(log_path.read_text(encoding="utf-8"))
            if not isinstance(logs, list):
                logs = []
        except Exception:
            logs = []
    logs.insert(0, entry)
    logs = logs[:200]
    log_path.write_text(json.dumps(logs, ensure_ascii=False, indent=2), encoding="utf-8")


def run_alerts(config_path: Path, dry_run: bool = False, force: bool = False, at_time: str | None = None, prefer_sheet: bool = True) -> dict:
    config = load_config(config_path, prefer_sheet=prefer_sheet)
    shared = config.get("shared", {}) or {}
    routes = config.get("routes", []) or []
    now = _now_ist()

    result = {"ok": True, "dry_run": dry_run, "now": now.isoformat(), "routes": [], "skipped": False, "message": ""}

    if shared.get("weekdays_only", True) and not is_market_day(now) and not force and not dry_run:
        result["skipped"] = True
        result["message"] = f"{now.strftime('%Y-%m-%d')} is not a weekday. Use --force to override."
        return result
    if is_holiday(now, shared.get("holidays") or []) and not force and not dry_run:
        result["skipped"] = True
        result["message"] = f"{now.strftime('%Y-%m-%d')} is configured as a market holiday. Use --force to override."
        return result

    enabled_routes = [r for r in routes if r.get("enabled", True)]
    if at_time:
        # normalize
        parts = at_time.split(":")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            at_time = f"{int(parts[0]):02d}:{int(parts[1]):02d}"
        due = []
        for r in enabled_routes:
            times = _route_times(r, shared)
            # if route has no times configured, allow when at_time filter is used? better require match or default
            if not times or at_time in times:
                due.append(r)
        enabled_routes = due
        if not enabled_routes:
            result["skipped"] = True
            result["message"] = f"No routes scheduled for {at_time}."
            return result

    if not enabled_routes:
        result["ok"] = False
        result["message"] = "No enabled routes found in config."
        return result

    errors = []
    for r in enabled_routes:
        errors.extend(validate_route(r, dry_run=dry_run))
    if errors:
        result["ok"] = False
        result["message"] = "Configuration errors:\n" + "\n".join(errors)
        return result

    # name lookup from master list
    master = {str(m.get("ticker")): str(m.get("name")) for m in (config.get("stock_master") or []) if m.get("ticker")}
    # also allow per-route names
    cache: dict[str, Quote] = {}
    any_fail = False
    for route in enabled_routes:
        name = route.get("name") or "route"
        watchlist = [str(t).strip() for t in (route.get("watchlist") or []) if str(t).strip()]
        wl_names = route.get("watchlist_names") or []
        quotes = []
        for idx, ticker in enumerate(watchlist):
            display = None
            if idx < len(wl_names) and str(wl_names[idx]).strip():
                display = str(wl_names[idx]).strip()
            elif ticker in master:
                display = master[ticker]
            resolved = resolve_ticker(display or ticker, ticker)
            if resolved not in cache:
                try:
                    cache[resolved] = fetch_quote(resolved, display_name=display or ticker)
                except Exception as e:
                    cache[resolved] = Quote(ticker=resolved, name=display or ticker, price=None, prev_close=None, currency="")
                    print(f"[warn] failed to fetch {resolved}: {e}", file=sys.stderr)
            else:
                q = cache[resolved]
                if (display or ticker) and q.name == q.ticker:
                    cache[resolved] = Quote(q.ticker, display or ticker, q.price, q.prev_close, q.currency)
            quotes.append(cache[resolved])

        message = build_message(quotes, route, shared, now=now)
        route_result = {
            "name": name,
            "provider": route.get("provider", ""),
            "phone": route.get("phone", "") or (route.get("twilio", {}) or {}).get("to_number", "") or (route.get("telegram", {}) or {}).get("chat_id", ""),
            "watchlist": watchlist,
            "message": message,
            "sent": False,
            "status": "",
        }

        if dry_run:
            route_result["status"] = "dry-run (not sent)"
        else:
            ok, status = send_message(route, message)
            route_result["sent"] = ok
            route_result["status"] = status
            if not ok:
                any_fail = True
        result["routes"].append(route_result)

        # log
        try:
            append_log(config_path, {
                "time": now.isoformat(),
                "route": name,
                "destination": route_result["phone"],
                "provider": route.get("provider", ""),
                "dry_run": dry_run,
                "ok": bool(route_result["sent"] or dry_run),
                "status": route_result["status"],
            })
        except Exception:
            pass

    result["ok"] = not any_fail
    return result


def main() -> int:
    p = argparse.ArgumentParser(description="Send stock alerts from config.json")
    p.add_argument("--config", default=str(DEFAULT_CONFIG), help="Path to config.json")
    p.add_argument("--dry-run", action="store_true", help="Preview messages without sending")
    p.add_argument("--force", action="store_true", help="Run even on weekends")
    p.add_argument("--at-time", default=None, help="Only send routes scheduled at this HH:MM (e.g. 09:30).")
    args = p.parse_args()

    res = run_alerts(Path(args.config), dry_run=args.dry_run, force=args.force, at_time=args.at_time)

    if res.get("skipped"):
        print(f"[skip] {res['message']}")
        return 0
    if not res.get("ok") and not res.get("routes"):
        print(res.get("message") or "Error")
        return 2

    for rr in res.get("routes", []):
        print(f"\n===== {rr['name']} -> {rr['phone']} ({rr['provider']}) =====")
        print(rr["message"])
        print("STATUS:", rr["status"])

    if args.dry_run:
        print("\n[dry-run] No messages were sent.")
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
