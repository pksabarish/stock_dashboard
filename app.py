import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import time
from pathlib import Path

import pandas as pd
import streamlit as st

from stock_alert import (
    DEFAULT_CONFIG,
    load_config,
    resolve_ticker,
    run_alerts,
    send_message,
    verify_twilio_account,
    market_status,
    next_alert_time,
    upcoming_holidays,
    fetch_github_last_run,
)
from sheet_store import is_sheet_configured, load_config_from_sheet, save_config_to_sheet

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"
LOCAL_BACKUP_PATH = APP_DIR / "config.local.json"


st.set_page_config(page_title="Stock Alert Dashboard", page_icon=":material/monitoring:", layout="wide")

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700;800&display=swap');
:root {
  --ink: #0f2f2c;
  --muted: #5c7471;
  --brand: #0f766e;
  --brand-2: #16a394;
  --brand-soft: #e6f5f2;
  --accent: #f59e0b;
  --line: #d8e9e5;
  --surface: #ffffff;
  --radius: 18px;
  --shadow-sm: 0 6px 18px rgba(18, 60, 58, 0.05);
  --shadow-md: 0 12px 30px rgba(18, 60, 58, 0.08);
}
html, body, [class*="css"] { font-family: 'Manrope', sans-serif; color: var(--ink); }
.stApp {
  background:
    radial-gradient(circle at 92% -5%, rgba(22, 163, 148, 0.16), transparent 34%),
    radial-gradient(circle at -5% 30%, rgba(245, 158, 11, 0.10), transparent 28%),
    linear-gradient(180deg, #f4fbf9 0%, #edf6f4 55%, #eaf3f1 100%);
}
.block-container {padding-top: 1.2rem; padding-bottom: 2.4rem; max-width: 1380px;}

/* ---------- Hero ---------- */
.hero {
  position: relative;
  overflow: hidden;
  background:
    radial-gradient(circle at 88% 15%, rgba(255, 255, 255, 0.16), transparent 32%),
    linear-gradient(135deg, #0d3431 0%, #125753 48%, #1c8a78 100%);
  color: #f6fffd;
  padding: 1.5rem 1.6rem;
  border-radius: 22px;
  box-shadow: 0 18px 42px rgba(13, 52, 49, 0.24);
  margin-bottom: 1rem;
}
.hero::after {
  content: "";
  position: absolute;
  right: -40px;
  bottom: -70px;
  width: 190px;
  height: 190px;
  border-radius: 50%;
  background: rgba(245, 158, 11, 0.22);
  filter: blur(6px);
}
.hero h1 {margin: 0; font-size: clamp(1.5rem, 2.4vw, 2.05rem); font-weight: 800; letter-spacing: -0.02em; color: #f7fffd;}
.hero p {margin: 0.4rem 0 0 0; color: rgba(240, 255, 251, 0.88); font-size: 0.98rem; max-width: 62ch;}

/* ---------- Cards / containers ---------- */
div[data-testid="stVerticalBlockBorderWrapper"] {
  background: rgba(255, 255, 255, 0.92);
  border: 1px solid var(--line) !important;
  border-radius: var(--radius) !important;
  box-shadow: var(--shadow-sm);
  padding: 0.25rem 0.35rem;
  transition: box-shadow 0.2s ease, transform 0.2s ease;
}
div[data-testid="stVerticalBlockBorderWrapper"]:hover {box-shadow: var(--shadow-md);}
.card {
  background: rgba(255,255,255,0.9);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 1rem 1rem 0.9rem 1rem;
  box-shadow: var(--shadow-sm);
}

/* ---------- Stats ---------- */
div[data-testid="stMetric"] {
  position: relative;
  overflow: hidden;
  background: linear-gradient(180deg, #ffffff 0%, #f8fdfc 100%);
  border: 1px solid var(--line);
  padding: 0.9rem 1rem 0.85rem 1.15rem;
  border-radius: 16px;
  box-shadow: var(--shadow-sm);
  transition: transform 0.18s ease, box-shadow 0.18s ease;
}
div[data-testid="stMetric"]:hover {transform: translateY(-2px); box-shadow: var(--shadow-md);}
div[data-testid="stMetric"]::before {
  content: "";
  position: absolute;
  left: 0; top: 0; bottom: 0;
  width: 5px;
  background: linear-gradient(180deg, var(--brand) 0%, var(--brand-2) 60%, var(--accent) 100%);
}
div[data-testid="stMetricLabel"] p {
  font-size: 0.76rem !important;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--muted) !important;
}
div[data-testid="stMetricValue"] {font-weight: 800; color: var(--ink); font-size: 1.75rem;}

/* ---------- Pills / text helpers ---------- */
.pill-ok, .pill-off {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.2rem 0.65rem;
  border-radius: 999px;
  font-weight: 700;
  font-size: 0.78rem;
  line-height: 1.35;
}
.pill-ok {background: #e3f6ec; color: #0f7a48;}
.pill-off {background: #fbeaea; color: #b03a3a;}
.pill-ok::before, .pill-off::before {
  content: "";
  width: 7px; height: 7px; border-radius: 50%;
  background: currentColor;
  box-shadow: 0 0 0 3px rgba(15, 122, 72, 0.14);
}
.pill-off::before {box-shadow: 0 0 0 3px rgba(176, 58, 58, 0.12);}
.small-note {color: var(--muted); font-size: 0.92rem;}

/* ---------- Tabs ---------- */
/* Targets both classic BaseWeb tabs and the react-aria tabs used by Streamlit 1.65+. */
.stTabs [data-baseweb="tab-list"],
.stTabs [role="tablist"] {
  gap: 0.45rem;
  background: rgba(255, 255, 255, 0.92);
  padding: 0.45rem;
  border-radius: 18px;
  border: 1px solid var(--line);
  box-shadow: var(--shadow-sm);
}
.stTabs [data-baseweb="tab"],
.stTabs [data-testid="stTab"] {
  height: 46px;
  padding: 0 1.2rem;
  border-radius: 12px;
  font-weight: 800;
  color: #3f5f5b;
  background: #f5fbf9;
  border: 1px solid transparent;
  transition: background 0.18s ease, color 0.18s ease, transform 0.18s ease;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  min-width: 0;
  cursor: pointer;
}
.stTabs [data-baseweb="tab"]:hover,
.stTabs [data-testid="stTab"]:hover {background: #e7f5f1; color: #0e5f58; transform: translateY(-1px);}
.stTabs [data-baseweb="tab"][aria-selected="true"],
.stTabs [data-testid="stTab"][aria-selected="true"],
.stTabs [aria-selected="true"] {
  background: linear-gradient(135deg, #0f766e 0%, #19a58e 100%) !important;
  color: #ffffff !important;
  box-shadow: 0 8px 18px rgba(15, 118, 110, 0.26);
}
.stTabs [aria-selected="true"] * {color: #ffffff !important;}
.stTabs [data-baseweb="tab-highlight"] {display: none;}
.stTabs [data-baseweb="tab-border"] {display: none;}

/* ---------- Section headings ---------- */
.section-title {
  display: flex;
  align-items: center;
  gap: 0.55rem;
  font-size: 1.22rem;
  font-weight: 800;
  letter-spacing: -0.01em;
  color: var(--ink);
  margin-bottom: 0.15rem;
}
.section-title::before {
  content: "";
  width: 6px;
  height: 1.15rem;
  border-radius: 99px;
  background: linear-gradient(180deg, var(--brand) 0%, var(--accent) 100%);
}
.section-sub {color: var(--muted); margin-bottom: 1rem;}
.workspace-title {font-size: 1rem; font-weight: 800; color: var(--ink); margin-bottom: 0.1rem;}
.workspace-sub {
  display: inline-block;
  font-size: 0.82rem;
  font-weight: 700;
  color: var(--brand);
  background: var(--brand-soft);
  border-radius: 999px;
  padding: 0.15rem 0.6rem;
  margin-bottom: 0.75rem;
}

/* ---------- Buttons ---------- */
.stButton > button {
  border-radius: 12px;
  font-weight: 700;
  min-height: 2.7rem;
  border: 1px solid #c9e2dc;
  background: #ffffff;
  color: #174f4a;
  transition: transform 0.15s ease, box-shadow 0.15s ease, background 0.15s ease, border-color 0.15s ease;
}
.stButton > button:hover {
  border-color: #8fcbbf;
  background: #f0faf7;
  color: #0e5f58;
  transform: translateY(-1px);
  box-shadow: 0 6px 14px rgba(15, 118, 110, 0.12);
}
.stButton > button:active {transform: translateY(0);}
.stButton > button:focus-visible {outline: 3px solid rgba(22, 163, 148, 0.35); outline-offset: 2px;}
.stButton > button[kind="primary"] {
  background: linear-gradient(135deg, #0f766e 0%, #1aa38c 100%);
  border: none;
  color: #ffffff;
  box-shadow: 0 8px 18px rgba(15, 118, 110, 0.26);
}
.stButton > button[kind="primary"]:hover {
  background: linear-gradient(135deg, #0d6a63 0%, #179680 100%);
  color: #ffffff;
  filter: brightness(1.03);
  box-shadow: 0 10px 22px rgba(15, 118, 110, 0.32);
}
.stButton > button:disabled {opacity: 0.55; transform: none; box-shadow: none;}

/* ---------- Inputs ---------- */
.stTextInput input, .stNumberInput input, .stTextArea textarea,
.stSelectbox div[data-baseweb="select"] > div,
div[data-baseweb="input"], div[data-baseweb="base-input"] {
  border-radius: 12px !important;
  border-color: #cfe3df !important;
  background: #ffffff;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.stTextInput input, .stNumberInput input, .stTextArea textarea {padding: 0.55rem 0.75rem;}
.stTextInput input:focus, .stNumberInput input:focus, .stTextArea textarea:focus {
  border-color: var(--brand-2) !important;
  box-shadow: 0 0 0 3px rgba(22, 163, 148, 0.16) !important;
}
.stTextInput label p, .stSelectbox label p, .stNumberInput label p, .stTextArea label p {font-weight: 600; color: #35534f;}

/* ---------- Expander / dialog / dataframe ---------- */
.stExpander, div[data-testid="stExpander"] {
  border: 1px solid var(--line) !important;
  border-radius: 14px !important;
  background: rgba(255, 255, 255, 0.85);
  box-shadow: none;
}
div[data-testid="stExpander"] summary {font-weight: 700; color: var(--ink);}
div[data-testid="stExpander"] summary:hover {color: var(--brand);}
div[data-testid="stDialog"] > div {border-radius: 20px;}
div[data-testid="stDataFrame"] {border: 1px solid var(--line); border-radius: 14px; overflow: hidden;}
hr {border-color: var(--line) !important;}
[data-testid="stAlert"] {border-radius: 12px;}

/* ---------- Scrollbar & footer ---------- */
::-webkit-scrollbar {width: 10px; height: 10px;}
::-webkit-scrollbar-thumb {background: #b9d8d2; border-radius: 99px; border: 2px solid transparent; background-clip: content-box;}
::-webkit-scrollbar-thumb:hover {background: #8fc3ba; border: 2px solid transparent; background-clip: content-box;}
footer {visibility: hidden;}

/* ---------- Live status strip ---------- */
.status-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.75rem;
  margin: 0.9rem 0 0.85rem 0;
}
.status-item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem 0.55rem;
  background: rgba(255, 255, 255, 0.92);
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 0.7rem 0.9rem;
  box-shadow: var(--shadow-sm);
}
.status-k {
  width: 100%;
  font-size: 0.72rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--muted);
}
.status-strong {font-weight: 800; color: var(--ink); font-size: 0.98rem;}
.status-v {color: var(--muted); font-size: 0.8rem;}
.status-link {font-size: 0.78rem; font-weight: 700; color: var(--brand); text-decoration: none;}
.status-link:hover {text-decoration: underline;}
.pill-warn {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.2rem 0.65rem;
  border-radius: 999px;
  background: #fff4df;
  color: #a86407;
  font-weight: 700;
  font-size: 0.78rem;
  line-height: 1.35;
}
.pill-warn::before {content: ""; width: 7px; height: 7px; border-radius: 50%; background: currentColor;}

/* ---------- Responsive (tablet) ---------- */
@media (max-width: 900px) {
  .block-container {padding-left: 1rem; padding-right: 1rem;}
  .hero {padding: 1.15rem 1.1rem;}
  .hero h1 {font-size: 1.45rem;}
  .stTabs [data-baseweb="tab"], .stTabs [data-testid="stTab"] {padding: 0 0.75rem; font-size: 0.85rem;}
}

/* ---------- Mobile & touch (phone-first) ---------- */
@media (max-width: 760px) {
  .block-container {padding: 0.7rem 0.8rem 2.2rem 0.8rem !important;}
  .hero {padding: 1.05rem 1rem; border-radius: 18px; margin-bottom: 0.75rem;}
  .hero h1 {font-size: 1.3rem; line-height: 1.25;}
  .hero p {font-size: 0.88rem;}
  .status-strip {grid-template-columns: 1fr; gap: 0.5rem;}
  .status-item {padding: 0.6rem 0.75rem;}
  /* stack all top-level column rows into full-width blocks */
  div[data-testid="stHorizontalBlock"] {flex-wrap: wrap !important; gap: 0.55rem !important;}
  div[data-testid="stColumn"] {flex: 1 1 100% !important; width: 100% !important; min-width: 100% !important;}
  /* nested rows (action buttons, compact input pairs) stay side by side */
  div[data-testid="stColumn"] div[data-testid="stHorizontalBlock"] {flex-wrap: nowrap !important; gap: 0.4rem !important;}
  div[data-testid="stColumn"] div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
    flex: 1 1 0 !important; min-width: 0 !important; width: auto !important;
  }
  /* KPI metrics: 2 per row */
  div[data-testid="stHorizontalBlock"]:has(div[data-testid="stMetric"]) {gap: 0.5rem !important;}
  div[data-testid="stHorizontalBlock"]:has(div[data-testid="stMetric"]) > div[data-testid="stColumn"] {
    flex: 1 1 calc(50% - 0.5rem) !important; min-width: calc(50% - 0.5rem) !important; width: auto !important;
  }
  div[data-testid="stMetric"] {padding: 0.7rem 0.75rem 0.65rem 0.95rem;}
  div[data-testid="stMetricValue"] {font-size: 1.35rem;}
  div[data-testid="stMetricLabel"] p {font-size: 0.68rem !important;}
  /* swipeable tabs */
  .stTabs [data-baseweb="tab-list"],
  .stTabs [role="tablist"] {overflow-x: auto; flex-wrap: nowrap; padding: 0.3rem; border-radius: 14px; scrollbar-width: none; gap: 0.3rem; justify-content: flex-start;}
  .stTabs [data-baseweb="tab-list"]::-webkit-scrollbar,
  .stTabs [role="tablist"]::-webkit-scrollbar {display: none;}
  .stTabs [data-baseweb="tab"],
  .stTabs [data-testid="stTab"] {height: 42px; padding: 0 0.9rem; font-size: 0.85rem; flex: 0 0 auto;}
  /* touch-friendly controls, no iOS zoom on focus */
  .stButton > button {min-height: 2.85rem; font-size: 0.92rem; padding: 0.35rem 0.6rem;}
  .stTextInput input, .stNumberInput input, .stTextArea textarea,
  .stSelectbox div[data-baseweb="select"] > div {font-size: 16px !important;}
  .section-title {font-size: 1.05rem;}
  .section-sub {font-size: 0.86rem;}
  div[data-testid="stDialog"] > div {max-width: 94vw; width: 94vw;}
  .stExpander summary {font-size: 0.92rem;}
  pre, code {white-space: pre-wrap !important; word-break: break-word;}
}
</style>
""",
    unsafe_allow_html=True,
)


# PWA metadata (manifest + icons are served from /app/static via enableStaticServing)
st.markdown(
    """
<link rel="manifest" href="/app/static/manifest.json">
<meta name="theme-color" content="#0f766e">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="Stock Alerts">
<link rel="apple-touch-icon" href="/app/static/icon-192.png">
""",
    unsafe_allow_html=True,
)


@st.cache_data(ttl=20, show_spinner=False)
def _load_sheet_config_cached() -> tuple[dict | None, str]:
    """Read the Google Sheet at most once per 20s per server process.

    The dashboard reruns on every click; reading 3+ worksheets each time burns
    the Sheets API read quota (60 reads/min) quickly. Failed reads are cached
    briefly too so a quota error does not trigger a retry storm on every rerun.
    """
    try:
        data = load_config_from_sheet()
        if isinstance(data, dict):
            data.setdefault("shared", {})
            data.setdefault("routes", [])
            data.setdefault("stock_master", [])
            return data, ""
        return None, "Google Sheet returned an empty config."
    except Exception as e:
        msg = str(e).strip() or type(e).__name__
        return None, msg


def read_config() -> dict:
    if is_sheet_configured():
        data, err = _load_sheet_config_cached()
        if data is not None:
            return data
        short_err = err if len(err) <= 240 else err[:237] + "..."
        st.warning(f"Google Sheet read failed, using the saved local copy. ({short_err})")
    for candidate in (LOCAL_BACKUP_PATH, CONFIG_PATH):
        if candidate.exists():
            return load_config(candidate)
    return load_config(DEFAULT_CONFIG)


def save_config(config: dict) -> None:
    # Local backup goes to the gitignored config.local.json so secrets (Twilio
    # tokens etc.) are never written into the tracked, public config.json.
    LOCAL_BACKUP_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    if is_sheet_configured():
        save_config_to_sheet(config)
    try:
        _load_sheet_config_cached.clear()
    except Exception:
        pass


@st.cache_data(ttl=120, show_spinner=False)
def _last_workflow_run(repo: str, token: str) -> dict:
    return fetch_github_last_run(repo, token)


def _fmt_run_time(iso: str) -> str:
    try:
        ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
        d = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(ist)
        return d.strftime("%d %b, %I:%M %p IST").replace(" 0", " ")
    except Exception:
        return str(iso or "")




def mask(v: str) -> str:
    v = str(v or "")
    if not v:
        return "Not set"
    if len(v) <= 6:
        return "*" * len(v)
    return v[:3] + "*" * (len(v) - 6) + v[-3:]


def normalize_tickers(raw: str) -> list[str]:
    out, seen = [], set()
    for chunk in raw.replace("\n", ",").replace(";", ",").split(","):
        item = chunk.strip().upper()
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def parse_times(raw: str) -> list[str]:
    times = []
    for t in raw.replace(";", ",").split(","):
        t = t.strip()
        if not t:
            continue
        parts = t.split(":")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            times.append(f"{int(parts[0]):02d}:{int(parts[1]):02d}")
        else:
            times.append(t)
    return times


def route_destination(route: dict) -> str:
    provider = route.get("provider", "")
    if provider == "twilio_whatsapp":
        return (route.get("twilio") or {}).get("to_number") or route.get("phone", "")
    if provider == "telegram":
        return f"Telegram: {(route.get('telegram') or {}).get('chat_id', '')}"
    return route.get("phone", "")


def get_route_by_index(routes: list[dict], idx: int) -> dict | None:
    if idx is None or idx < 0 or idx >= len(routes):
        return None
    return routes[idx]


def ensure_state():
    st.session_state.setdefault("edit_route_index", None)
    st.session_state.setdefault("form_nonce", 0)


def load_route_into_form(route: dict):
    # store editable values in session state keys
    st.session_state["form_name"] = route.get("name", "")
    st.session_state["form_provider"] = route.get("provider", "twilio_whatsapp")
    st.session_state["form_enabled"] = bool(route.get("enabled", True))
    st.session_state["form_phone"] = route.get("phone", "")
    st.session_state["form_times"] = ", ".join(route.get("schedule_times") or [])
    names = route.get("watchlist_names") or []
    tickers = route.get("watchlist") or []
    st.session_state["form_stock_labels"] = [f"{n} ({t})" for n, t in zip(names + [""] * max(0, len(tickers)-len(names)), tickers)]
    extras = []
    master_tickers = {m.get("ticker") for m in st.session_state.get("_master", [])}
    for t in tickers:
        if t not in master_tickers:
            extras.append(t)
    st.session_state["form_extra_tickers"] = ", ".join(extras)
    tw = route.get("twilio") or {}
    tg = route.get("telegram") or {}
    st.session_state["form_tw_sid"] = tw.get("account_sid", "")
    st.session_state["form_tw_token"] = tw.get("auth_token", "")
    st.session_state["form_tw_from"] = tw.get("from_number", "whatsapp:+14155238886")
    st.session_state["form_tw_to"] = tw.get("to_number", "")
    st.session_state["form_tg_token"] = tg.get("bot_token", "")
    st.session_state["form_tg_chat"] = tg.get("chat_id", "")


def clear_form():
    for k in ["form_name","form_provider","form_enabled","form_phone","form_times","form_stock_labels","form_extra_tickers","form_tw_sid","form_tw_token","form_tw_from","form_tw_to","form_tg_token","form_tg_chat"]:
        st.session_state.pop(k, None)
    st.session_state["edit_route_index"] = None
    st.session_state["form_nonce"] += 1


def _secret(name: str, default: str = "") -> str:
    try:
        return str(st.secrets.get(name, os.environ.get(name, default)))
    except Exception:
        return os.environ.get(name, default)


COOKIE_NAME = "stock_alert_session"
SESSION_DAYS_DEFAULT = 7


def _auth_material() -> tuple[str, str]:
    return str(_secret("APP_USER", "sabarish")), str(_secret("APP_PASSWORD", "Sabarish001"))


def _session_secret() -> bytes:
    explicit = str(_secret("AUTH_SECRET", "") or "").strip()
    if explicit:
        return explicit.encode("utf-8")
    user, pwd = _auth_material()
    return hmac.new(f"{user}:{pwd}".encode("utf-8"), b"stock-alert-session-v1", hashlib.sha256).digest()


def _session_days() -> int:
    try:
        return max(1, int(str(_secret("AUTH_SESSION_DAYS", str(SESSION_DAYS_DEFAULT))).strip() or SESSION_DAYS_DEFAULT))
    except Exception:
        return SESSION_DAYS_DEFAULT


def _sign_session(username: str) -> tuple[str, int]:
    exp = int(time.time()) + _session_days() * 86400
    payload = json.dumps({"u": username, "exp": exp}, separators=(",", ":")).encode("utf-8")
    body = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(_session_secret(), body.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{body}.{sig}", exp


def _verify_session(token: str | None) -> str | None:
    try:
        if not token or "." not in str(token):
            return None
        body, sig = str(token).rsplit(".", 1)
        expected = hmac.new(_session_secret(), body.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        user, _ = _auth_material()
        if data.get("u") != user:
            return None
        return str(data.get("u"))
    except Exception:
        return None


def _cookie_manager():
    try:
        import extra_streamlit_components as stx
        return stx.CookieManager(key="stock_alert_cookies")
    except Exception:
        return None


COOKIES = _cookie_manager()


def _clear_legacy_auth_param():
    # Old permanent ?auth=... links are no longer accepted; strip them from the URL.
    try:
        if "auth" in st.query_params:
            del st.query_params["auth"]
    except Exception:
        pass


def _set_session_cookie(token: str, exp: int):
    if COOKIES is None:
        return
    # A unique component key per write forces the browser component to re-run.
    # Reusing one key means identical args are never re-rendered after the first write.
    try:
        COOKIES.set(
            COOKIE_NAME,
            token,
            key=f"cookie_set_{time.time_ns()}",
            path="/",
            expires_at=dt.datetime.fromtimestamp(exp, dt.timezone.utc),
            max_age=max(60, int(exp - time.time())),
            same_site="lax",
        )
    except Exception:
        pass


def _expire_session_cookie():
    """Remove the session cookie by overwriting it with an already-expired value."""
    if COOKIES is None:
        return
    try:
        COOKIES.set(
            COOKIE_NAME,
            "",
            key=f"cookie_expire_{time.time_ns()}",
            path="/",
            expires_at=dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc),
            max_age=0,
            same_site="lax",
        )
    except Exception:
        pass
    try:
        COOKIES.cookies.pop(COOKIE_NAME, None)
    except Exception:
        pass


def _cookie_op(op) -> None:
    """Queue a cookie write/expire for the next run.

    The cookie component only writes from the browser after the script run finishes,
    so calling set right before st.rerun() would drop the write.
    """
    st.session_state["_cookie_op"] = op


def _apply_pending_cookie_op() -> None:
    op = st.session_state.pop("_cookie_op", None)
    if isinstance(op, tuple) and op and op[0] == "set":
        _set_session_cookie(op[1], op[2])
    elif op == "expire":
        _expire_session_cookie()


def check_auth() -> bool:
    _clear_legacy_auth_param()
    _apply_pending_cookie_op()
    if st.session_state.get("authenticated"):
        return True

    # Signed, expiring cookie (HMAC-SHA256) instead of the old permanent query token
    try:
        token = COOKIES.get(cookie=COOKIE_NAME) if COOKIES is not None else None
    except Exception:
        token = None
    if token:
        username = _verify_session(token)
        if username:
            st.session_state["authenticated"] = True
            st.session_state["auth_user"] = username
            return True
        # Invalid or expired token: clear it once (avoid rewriting on every rerun).
        tried = st.session_state.setdefault("_expired_cookie_tokens", set())
        token_fp = hashlib.sha256(str(token).encode("utf-8")).hexdigest()[:16]
        if token_fp not in tried:
            tried.add(token_fp)
            _expire_session_cookie()

    user, pwd = _auth_material()
    left, center, right = st.columns([1, 1.1, 1])
    with center:
        st.markdown(
            """
            <div class="hero">
              <h1>Stock alert dashboard</h1>
              <p>Sign in to manage routes, schedules, and live market alerts.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            st.markdown("### Sign in")
            st.caption("Use your dashboard username and password.")
            with st.form("login_form"):
                u = st.text_input("Username", placeholder="Enter username")
                p = st.text_input("Password", type="password", placeholder="Enter password")
                submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
            if submitted:
                if u == user and p == pwd:
                    st.session_state["authenticated"] = True
                    st.session_state["auth_user"] = user
                    token, exp = _sign_session(user)
                    _cookie_op(("set", token, exp))
                    st.rerun()
                else:
                    st.error("Invalid username or password.")
        st.caption(f"Session stays signed in for {_session_days()} days on this device.")
    return False


ensure_state()
if not check_auth():
    st.stop()

config = read_config()
shared = config.setdefault("shared", {})
routes = config.setdefault("routes", [])
stock_master = config.setdefault("stock_master", [])
st.session_state["_master"] = stock_master

# Header
h1, h2 = st.columns([1.8, 1.2], gap="large")
with h1:
    st.markdown(
        """
        <div class="hero">
          <h1>Stock alert dashboard</h1>
          <p>Track your watchlist, manage numbers, and send scheduled market updates automatically.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
with h2:
    with st.container(border=True):
        st.markdown('<div class="workspace-title">Workspace</div>', unsafe_allow_html=True)
        storage = "Google Sheet connected" if is_sheet_configured() else "Local JSON mode"
        st.markdown(f'<div class="workspace-sub">Storage: {storage}</div>', unsafe_allow_html=True)
        qa1, qa2, qa3 = st.columns([1.2, 0.8, 0.8])
        if qa1.button("Save config", width="stretch", type="primary"):
            with st.spinner("Saving config..."):
                save_config(config)
            st.toast("Config saved" + (" to Google Sheet." if is_sheet_configured() else " locally."), icon="✅")
            st.success("Saved" + (" to Google Sheet." if is_sheet_configured() else " locally."))
        if qa2.button("Help", width="stretch"):
            st.session_state["show_help"] = True
        if qa3.button("Logout", width="stretch"):
            st.session_state["authenticated"] = False
            st.session_state.pop("auth_user", None)
            st.session_state.pop("_expired_cookie_tokens", None)
            _cookie_op("expire")
            _clear_legacy_auth_param()
            st.rerun()


# ---------- Live status strip: market, next alert, last GitHub workflow ----------
_manual_holidays = shared.get("holidays") or []
_use_auto_holidays = bool(shared.get("use_auto_nse_holidays", True))
_ms = market_status(manual_holidays=_manual_holidays, use_auto=_use_auto_holidays)
_now_ist = _ms["now"]
_na = next_alert_time(shared, routes, now=_now_ist, manual_holidays=_manual_holidays, use_auto=_use_auto_holidays)
if _na is None:
    _next_txt, _next_sub = "No schedule", "Enable a route to schedule alerts"
else:
    _prefix = "Today " if _na.date() == _now_ist.date() else _na.strftime("%a, %d %b ")
    _next_txt = _prefix + _na.strftime("%I:%M %p IST").lstrip("0")
    _next_sub = "Next scheduled alert"

_market_cls = "pill-ok" if _ms["state"] == "open" else ("pill-warn" if _ms["state"] == "preopen" else "pill-off")
_market_pill = f'<span class="{_market_cls}">{_ms["label"]}</span>'

_gh_repo = _secret("GITHUB_REPO", "pksabarish/stock_dashboard")
_gh_token = _secret("GITHUB_TOKEN", "")
_gh = _last_workflow_run(_gh_repo, _gh_token) if _gh_repo else {"ok": False, "message": "GITHUB_REPO not set."}
_run_url = ""
if _gh.get("ok") and _gh.get("found"):
    _concl = str(_gh.get("conclusion") or _gh.get("status") or "unknown").lower()
    if _concl == "success":
        _gh_pill = '<span class="pill-ok">Success</span>'
    elif _concl in ("failure", "timed_out", "startup_failure"):
        _gh_pill = '<span class="pill-off">Failed</span>'
    elif _concl in ("in_progress", "queued", "waiting", "requested", "pending"):
        _gh_pill = '<span class="pill-warn">Running</span>'
    else:
        _gh_pill = f'<span class="pill-warn">{_concl.capitalize()}</span>'
    _ev = str(_gh.get("event") or "").replace("_", " ")
    _gh_sub = _fmt_run_time(_gh.get("created_at", ""))
    if _ev:
        _gh_sub += f" · {_ev}"
    _run_url = str(_gh.get("html_url") or "")
elif _gh.get("ok"):
    _gh_pill = '<span class="pill-warn">No runs</span>'
    _gh_sub = str(_gh.get("message") or "")
else:
    _gh_pill = '<span class="pill-warn">Unavailable</span>'
    _gh_sub = str(_gh.get("message") or "Could not fetch workflow status")
_gh_link = f' <a class="status-link" href="{_run_url}" target="_blank" rel="noopener">View run</a>' if _run_url else ""

st.markdown(
    f"""
<div class="status-strip">
  <div class="status-item">
    <span class="status-k">Market</span>
    {_market_pill}
    <span class="status-v">{_ms['detail']}</span>
  </div>
  <div class="status-item">
    <span class="status-k">Next alert</span>
    <span class="status-strong">{_next_txt}</span>
    <span class="status-v">{_next_sub}</span>
  </div>
  <div class="status-item">
    <span class="status-k">Last workflow</span>
    {_gh_pill}
    <span class="status-v">{_gh_sub}</span>{_gh_link}
  </div>
</div>
""",
    unsafe_allow_html=True,
)

# Summary
s1, s2, s3, s4 = st.columns(4)
s1.metric("Routes", len(routes))
s2.metric("Enabled", len([r for r in routes if r.get("enabled", True)]))
s3.metric("Master stocks", len(stock_master))
s4.metric("Schedule slots", len(shared.get("schedule_times") or []))

st.divider()

@st.dialog("Setup checklist / Help")
def _help_dialog():
    st.markdown("""
**Automatic WhatsApp alerts (Mon-Fri)**
- GitHub Actions runs at **09:30, 12:00, 15:00 IST** (Mon-Fri)
- Laptop can be off (runs on GitHub)

**Must be OK**
1. Code pushed to GitHub
2. GitHub Actions secrets: `GOOGLE_SHEET_ID`, `GOOGLE_SERVICE_ACCOUNT_JSON`
3. Google Sheet shared with service account email (Editor)
4. `routes` sheet row has correct Twilio SID/token/from/to, stocks, times, `enabled=TRUE`
5. WhatsApp sandbox joined from receiver number (`join percent-upper` to `+14155238886`)

**Check GitHub Actions**
- Repo -> **Actions** tab -> enable workflows if needed
- Open **Stock WhatsApp Alert** -> **Run workflow** (`dry_run=true` to test)

**Workflow permissions**
- Repo -> Settings -> Actions -> General -> Workflow permissions
- **Read repository contents and packages permissions** is enough for this project.
- Workflow status card uses `GITHUB_REPO` (default `pksabarish/stock_dashboard`) and optional `GITHUB_TOKEN` in Streamlit secrets.

**Auth & session**
- Login is stored in a signed cookie (default 7 days on that device). Set `AUTH_SECRET` (long random text) and optionally `AUTH_SESSION_DAYS` in Streamlit secrets.
- Changing `AUTH_SECRET` or `APP_PASSWORD` signs out all devices. Old `?auth=` links no longer work.
""")

if st.session_state.get("show_help"):
    st.session_state["show_help"] = False
    _help_dialog()

tab_routes, tab_stocks, tab_test = st.tabs(["  Routes  ", "  Stocks  ", "  Test & Schedule  "])



@st.dialog("Route details")
def _show_route_details_dialog(idx: int):
    r = routes[idx]
    enabled = bool(r.get("enabled", True))
    badge = '<span class="pill-ok">Enabled</span>' if enabled else '<span class="pill-off">Disabled</span>'
    st.markdown(f"### {r.get('name','Route')}")
    st.markdown(f"**Status:** {badge}", unsafe_allow_html=True)
    st.write(f"**Destination:** {route_destination(r)}")
    st.write(f"**Times (IST):** {', '.join(r.get('schedule_times') or []) or 'Not set'}")
    st.write("**Stocks:** " + ", ".join(r.get("watchlist_names") or r.get("watchlist") or []))
    st.divider()
    c1, c2, c3 = st.columns(3)
    if c1.button("Enable / Disable", width="stretch"):
        routes[idx]["enabled"] = not bool(routes[idx].get("enabled", True))
        config["routes"] = routes
        with st.spinner("Saving..."):
            save_config(config)
        st.rerun()
    if c2.button("Duplicate route", width="stretch"):
        clone = json.loads(json.dumps(r))
        base = str(clone.get("name", "Route")).strip() or "Route"
        existing_names = {str(x.get("name", "")) for x in routes}
        new_name = f"{base} copy"
        n = 2
        while new_name in existing_names:
            new_name = f"{base} copy {n}"
            n += 1
        clone["name"] = new_name
        routes.append(clone)
        config["routes"] = routes
        with st.spinner("Duplicating route..."):
            save_config(config)
        st.toast(f"Duplicated as {new_name}", icon="✅")
        st.rerun()
    if c3.button("Delete route", width="stretch"):
        removed = routes.pop(idx)
        config["routes"] = routes
        with st.spinner("Deleting..."):
            save_config(config)
        st.toast(f"Deleted {removed.get('name','route')}", icon="✅")
        st.rerun()
    if (r.get("provider") or "").strip().lower() == "twilio_whatsapp":
        tw = r.get("twilio") or {}
        if st.button("Verify Twilio login", width="stretch"):
            with st.spinner("Checking Twilio credentials..."):
                ok, msg = verify_twilio_account(tw.get("account_sid", ""), tw.get("auth_token", ""))
            (st.success if ok else st.error)(msg)
        st.caption("Checks Account SID + Auth Token only. No message is sent.")

# show dialog if requested
_dialog_idx = st.session_state.pop("dialog_route_idx", None)
if _dialog_idx is not None and 0 <= _dialog_idx < len(routes):
    _show_route_details_dialog(_dialog_idx)

with tab_routes:
    st.markdown('<div class="section-title">Routes</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Create, edit, view, test, and manage all alert routes in one place.</div>', unsafe_allow_html=True)

    # --- create / edit form ---
    edit_idx = st.session_state.get("edit_route_index")
    editing = edit_idx is not None and 0 <= edit_idx < len(routes)
    form_title = f"Edit route: {routes[edit_idx].get('name','Route')}" if editing else "Create new route"
    with st.expander(form_title, expanded=editing):
        route = routes[edit_idx] if editing else {}
        master_options = {f"{m['name']} ({m.get('ticker') or resolve_ticker(m['name'],'')})": m for m in stock_master}
        names = route.get("watchlist_names") or []
        tickers = route.get("watchlist") or []
        default_labels = []
        for n,t in zip(names + [""] * max(0, len(tickers)-len(names)), tickers):
            label = f"{n} ({t or resolve_ticker(n,t)})"
            if label in master_options:
                default_labels.append(label)
        tw = route.get("twilio") or {}
        tg = route.get("telegram") or {}

        with st.form("route_main_form"):
            c1, c2 = st.columns(2)
            name = c1.text_input("Route name", value=route.get("name", ""))
            provider = c2.selectbox("Provider", ["twilio_whatsapp", "telegram"], index=0 if route.get("provider","twilio_whatsapp")=="twilio_whatsapp" else 1)
            enabled = st.checkbox("Enabled", value=bool(route.get("enabled", True)))
            times_raw = st.text_input("Send times (IST, comma separated)", value=", ".join(route.get("schedule_times") or ["09:30","12:00","15:00"]))
            st.markdown("**Stocks**")
            selected_labels = st.multiselect("Choose stocks", options=list(master_options.keys()), default=default_labels)
            st.markdown("**Destination / account**")
            phone = st.text_input("Phone number (reference)", value=route.get("phone", ""))
            if provider == "twilio_whatsapp":
                tw_sid = st.text_input("Twilio Account SID", value=tw.get("account_sid", ""))
                tw_token = st.text_input("Twilio Auth Token", value=tw.get("auth_token", ""), type="password")
                tw_from = st.text_input("Twilio From (WhatsApp)", value=tw.get("from_number", "whatsapp:+14155238886"))
                tw_to = st.text_input("Twilio To (WhatsApp)", value=tw.get("to_number", "whatsapp:+91"))
                tg_token, tg_chat = tg.get("bot_token",""), tg.get("chat_id","")
            else:
                tg_token = st.text_input("Telegram bot token", value=tg.get("bot_token", ""), type="password")
                tg_chat = st.text_input("Telegram chat ID", value=tg.get("chat_id", ""))
                tw_sid, tw_token, tw_from, tw_to = tw.get("account_sid",""), tw.get("auth_token",""), tw.get("from_number","whatsapp:+14155238886"), tw.get("to_number","")

            b1, b2 = st.columns(2)
            save_btn = b1.form_submit_button("Save route", type="primary", width="stretch")
            clear_btn = b2.form_submit_button("Clear form", width="stretch")

        if clear_btn:
            st.session_state["edit_route_index"] = None
            st.rerun()
        if save_btn:
            watchlist = [master_options[l]["ticker"] or resolve_ticker(master_options[l]["name"],"") for l in selected_labels if l in master_options]
            watchlist_names = [master_options[l]["name"] for l in selected_labels if l in master_options]
            errors = []
            if not name.strip(): errors.append("Route name is required.")
            if not watchlist: errors.append("Select at least one stock.")
            if provider == "twilio_whatsapp" and (not tw_to.strip() or "X" in tw_to.upper()):
                errors.append("Twilio To number is required (whatsapp:+91...).")
            if errors:
                for e in errors: st.error(e)
            else:
                new_route = {
                    "name": name.strip(), "enabled": bool(enabled), "provider": provider, "phone": phone.strip(),
                    "watchlist": watchlist, "watchlist_names": watchlist_names, "schedule_times": parse_times(times_raw),
                    "twilio": {"account_sid": tw_sid.strip(), "auth_token": tw_token.strip(), "from_number": tw_from.strip() or "whatsapp:+14155238886", "to_number": tw_to.strip()},
                    "telegram": {"bot_token": tg_token.strip(), "chat_id": tg_chat.strip()},
                }
                with st.spinner("Saving route..."):
                    if editing:
                        routes[edit_idx] = new_route
                    else:
                        routes.append(new_route)
                    config["routes"] = routes
                    save_config(config)
                st.session_state["edit_route_index"] = None
                st.toast("Route saved.", icon="✅")
                st.rerun()

    st.markdown("### Configured routes")
    search_route = st.text_input("Search route / number / stock", placeholder="Type name, number, or stock...", key="route_search")
    if not routes:
        st.info("No routes yet. Use Create new route above.")
    else:
        for i, r in enumerate(routes):
            hay = " ".join([str(r.get('name','')), str(route_destination(r)), " ".join(r.get('watchlist_names') or []) , " ".join(r.get('watchlist') or [])]).lower()
            if search_route.strip() and search_route.lower().strip() not in hay:
                continue
            with st.container(border=True):
                c1, c2, c3, c4 = st.columns([2.4, 2.8, 1.0, 2.2])
                enabled = bool(r.get("enabled", True))
                badge = '<span class="pill-ok">Enabled</span>' if enabled else '<span class="pill-off">Disabled</span>'
                c1.markdown(f"**{r.get('name','Route')}**")
                c1.caption(route_destination(r))
                c2.write(", ".join((r.get("watchlist_names") or r.get("watchlist") or [])[:6]) or "-")
                c3.markdown(badge, unsafe_allow_html=True)
                c3.caption(", ".join(r.get("schedule_times") or []))
                b1,b2,b3 = c4.columns(3)
                if b1.button("View", key=f"view_{i}", width="stretch"):
                    st.session_state["dialog_route_idx"] = i
                    st.rerun()
                if b2.button("Edit", key=f"edit_{i}", width="stretch"):
                    st.session_state["edit_route_index"] = i
                    st.rerun()
                if b3.button("Test", key=f"test_{i}", width="stretch"):
                    test_msg = f"Test message from Stock Alert Dashboard\nRoute: {r.get('name')}\nDestination: {route_destination(r)}\nThis confirms your Twilio/WhatsApp setup is working."
                    with st.spinner("Sending test message..."):
                        ok, status = send_message(r, test_msg)
                    (st.success if ok else st.error)(f"Test: {status}")

with tab_stocks:
    st.markdown('<div class="section-title">Stock master</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Search, add, edit, or remove stocks. Ticker is optional (auto-detected for common symbols).</div>', unsafe_allow_html=True)

    with st.container(border=True):
        st.markdown("#### Find and add stock")
        st.caption("Type a company name or symbol, then press Enter or click Search.")
        c_search, c_btn = st.columns([4, 1.2], vertical_alignment="bottom")
        with c_search:
            query = st.text_input("Stock name or symbol", placeholder="Type Infosys, INFY, TCS...", key="stock_search_query", label_visibility="collapsed")
        with c_btn:
            do_search = st.button("Search", width="stretch", type="secondary")

        prev_q = st.session_state.get("_last_stock_query", "")
        should_search = do_search or (query.strip() and query.strip() != prev_q and len(query.strip()) >= 2)
        if should_search and query.strip():
            st.session_state["_last_stock_query"] = query.strip()
            with st.spinner("Searching stocks..."):
                try:
                    import yfinance as yf
                    res = yf.Search(query.strip(), max_results=8)
                    quotes = res.quotes or []
                    rows = []
                    for q in quotes:
                        sym = str(q.get("symbol", "")).strip().upper()
                        name = str(q.get("shortname") or q.get("longname") or sym).strip()
                        exch = str(q.get("exchDisp") or q.get("exchange") or "").strip()
                        qtype = str(q.get("quoteType") or "").strip()
                        if sym:
                            rows.append({"Stock name": name, "Ticker": sym, "Exchange": exch, "Type": qtype})
                    st.session_state["stock_search_results"] = rows
                    if not rows:
                        st.warning("No results found. Try NSE symbol like INFY, TCS, RELIANCE.")
                except Exception as e:
                    st.error(f"Search failed: {e}")

        results = st.session_state.get("stock_search_results", [])
        if results:
            st.dataframe(pd.DataFrame(results), width="stretch", hide_index=True)
            labels = [f"{r.get('Stock name','')}  |  {r.get('Ticker','')}  |  {r.get('Exchange','')}" for r in results]
            pick = st.selectbox("Select the correct stock", labels, key="stock_pick")
            add1, _ = st.columns([1.2, 3])
            if add1.button("Add selected stock", type="primary", width="stretch"):
                sel = results[labels.index(pick)]
                name = str(sel.get("Stock name") or "").strip() or str(sel.get("Ticker") or "").strip()
                ticker = str(sel.get("Ticker") or "").strip().upper()
                if not ticker:
                    st.error("Selected result has no ticker.")
                elif any(resolve_ticker(m.get('name',''), m.get('ticker','')).upper() == resolve_ticker(name,ticker).upper() for m in stock_master):
                    st.warning("This stock is already in master.")
                else:
                    stock_master.append({"name": name, "ticker": ticker})
                    config["stock_master"] = stock_master
                    save_config(config)
                    st.success(f"Added {name} ({ticker})")
                    st.rerun()

    st.markdown("**Stock master table**")
    st.caption("Edit or delete from the Actions column. Ticker is optional.")
    stock_filter = st.text_input("Search stock master", placeholder="Filter by stock name or ticker...", key="stock_filter")

    filtered = []
    for idx, m in enumerate(stock_master):
        name = str(m.get("name",""))
        ticker = str(m.get("ticker",""))
        if stock_filter.strip():
            q = stock_filter.lower().strip()
            if q not in name.lower() and q not in ticker.lower():
                continue
        filtered.append((idx, m))

    h1,h2,h3,h4 = st.columns([2.2,1.6,0.8,0.8])
    h1.markdown("**Stock name**")
    h2.markdown("**Ticker**")
    h3.markdown("**Edit**")
    h4.markdown("**Delete**")

    for idx, m in filtered:
        c1,c2,c3,c4 = st.columns([2.2,1.6,0.8,0.8])
        c1.write(m.get("name",""))
        c2.write(m.get("ticker","") or resolve_ticker(m.get("name",""), ""))
        if c3.button("Edit", key=f"edit_stock_{idx}", width="stretch"):
            st.session_state["editing_stock_idx"] = idx
        if c4.button("Delete", key=f"del_stock_{idx}", width="stretch"):
            removed = stock_master.pop(idx)
            rem_key = resolve_ticker(removed.get('name',''), removed.get('ticker','')).upper()
            for r in routes:
                wl = r.get("watchlist") or []
                names = r.get("watchlist_names") or []
                new_wl, new_names = [], []
                for i, t in enumerate(wl):
                    disp = names[i] if i < len(names) else t
                    if resolve_ticker(disp, t).upper() == rem_key:
                        continue
                    new_wl.append(t)
                    new_names.append(disp)
                r["watchlist"] = new_wl
                r["watchlist_names"] = new_names
            config["stock_master"] = stock_master
            config["routes"] = routes
            with st.spinner("Deleting stock..."):
                save_config(config)
            st.toast("Stock deleted.", icon="✅")
            st.rerun()

    edit_idx = st.session_state.get("editing_stock_idx")
    if edit_idx is not None and 0 <= edit_idx < len(stock_master):
        st.markdown("**Edit stock**")
        with st.form("edit_stock_form"):
            e1,e2 = st.columns(2)
            new_name = e1.text_input("Stock name", value=stock_master[edit_idx].get("name",""))
            new_ticker = e2.text_input("Ticker (optional)", value=stock_master[edit_idx].get("ticker",""))
            s1,s2 = st.columns(2)
            save_edit = s1.form_submit_button("Save changes", type="primary", width="stretch")
            cancel = s2.form_submit_button("Cancel", width="stretch")
        if cancel:
            st.session_state["editing_stock_idx"] = None
            st.rerun()
        if save_edit:
            old = stock_master[edit_idx]
            old_key = resolve_ticker(old.get('name',''), old.get('ticker','')).upper()
            stock_master[edit_idx] = {"name": new_name.strip(), "ticker": new_ticker.strip().upper()}
            new_key = resolve_ticker(new_name, new_ticker).upper()
            if old_key != new_key:
                for r in routes:
                    wl = r.get("watchlist") or []
                    names = r.get("watchlist_names") or []
                    for i, t in enumerate(wl):
                        disp = names[i] if i < len(names) else t
                        if resolve_ticker(disp, t).upper() == old_key:
                            wl[i] = new_ticker.strip().upper() or new_key
                            if i < len(names):
                                names[i] = new_name.strip() or disp
                    r["watchlist"] = wl
                    r["watchlist_names"] = names
            config["stock_master"] = stock_master
            config["routes"] = routes
            with st.spinner("Saving stock..."):
                save_config(config)
            st.session_state["editing_stock_idx"] = None
            st.toast("Stock updated.", icon="✅")
            st.rerun()

with tab_test:
    st.markdown('<div class="section-title">Test, dry run, and schedule</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Preview messages, send manually, and review recent delivery logs.</div>', unsafe_allow_html=True)
    left, right = st.columns([1, 1.4], gap="large")

    with left:
        with st.container(border=True):
            st.markdown("**Schedule**")
            st.write("Configured default times (IST): " + ", ".join(shared.get("schedule_times") or ["Not set"]))
            st.caption("Per-route times can be different. GitHub Actions workflow runs at 09:30, 12:00, 15:00 IST and sends only matching routes.")

            t1, t2 = st.columns(2)
            new_times = t1.text_input("Default times (IST)", value=", ".join(shared.get("schedule_times") or []))
            weekdays_only = t2.checkbox("Weekdays only (Mon-Fri)", value=bool(shared.get("weekdays_only", True)))
            th1, th2 = st.columns(2)
            drop_th = th1.number_input("DIP threshold (%)", value=float(shared.get("drop_threshold_pct", -1.0)), step=0.1)
            rise_th = th2.number_input("RISE threshold (%)", value=float(shared.get("rise_threshold_pct", 1.0)), step=0.1)
            big_move_only = st.number_input(
                "Send only on big moves (%) — 0 = always send",
                min_value=0.0,
                max_value=50.0,
                value=float(shared.get("notify_only_big_move_pct", 0.0) or 0.0),
                step=0.25,
                help="When above 0, an alert is sent only if at least one stock in the route moves at least this % from previous close. Otherwise that run is skipped.",
            )
            if big_move_only > 0:
                st.caption(f"Alerts will be skipped when no stock moves ≥ {big_move_only:.2f}%. Set 0 to receive every scheduled alert.")
            auto_holidays = st.checkbox("Auto-skip NSE trading holidays", value=bool(shared.get("use_auto_nse_holidays", True)))
            manual_holidays_raw = st.text_input("Extra holidays (YYYY-MM-DD, comma separated)", value=", ".join(shared.get("holidays") or []))
            _hol_preview = upcoming_holidays(manual_holidays=(shared.get("holidays") or []), use_auto=bool(shared.get("use_auto_nse_holidays", True)), limit=4)
            if _hol_preview:
                st.caption("Upcoming closures: " + ", ".join(f"{d} ({n})" for d, n in _hol_preview))
            if st.button("Save settings", width="stretch", type="primary"):
                with st.spinner("Saving settings..."):
                    shared["schedule_times"] = parse_times(new_times)
                    shared["weekdays_only"] = bool(weekdays_only)
                    shared["drop_threshold_pct"] = float(drop_th)
                    shared["rise_threshold_pct"] = float(rise_th)
                    shared["notify_only_big_move_pct"] = float(big_move_only)
                    shared["use_auto_nse_holidays"] = bool(auto_holidays)
                    shared["holidays"] = [h.strip() for h in manual_holidays_raw.replace(";", ",").split(",") if h.strip()]
                    config["shared"] = shared
                    save_config(config)
                st.toast("Settings saved.", icon="✅")
                st.success("Settings saved.")



    with right:
        st.markdown("**Dry run / send now**")
        st.caption("Dry run fetches the latest available prices (works even when the market is closed) and shows the exact message format without sending WhatsApp/Telegram.")
        run_mode = st.radio("Mode", ["Dry run (preview only)", "Send now (real)"], horizontal=True)
        selected_route = st.selectbox("Target", ["All enabled routes"] + [r.get("name", f"Route {i+1}") for i, r in enumerate(routes)])

        if st.button("Run", type="primary", width="stretch"):
            # optional single-route test by temporarily filtering config
            test_config = json.loads(json.dumps(config))
            if selected_route != "All enabled routes":
                test_config["routes"] = [r for r in test_config.get("routes", []) if r.get("name") == selected_route]
            tmp_path = APP_DIR / ".tmp_test_config.json"
            tmp_path.write_text(json.dumps(test_config, ensure_ascii=False, indent=2), encoding="utf-8")
            with st.spinner("Fetching prices and building messages..."):
                result = run_alerts(tmp_path, dry_run=(run_mode.startswith("Dry run")), force=True, prefer_sheet=False)
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass

            if result.get("message") and not result.get("routes"):
                (st.warning if result.get("skipped") else st.error)(result.get("message"))
            else:
                if result.get("ok"):
                    st.success("Dry run completed." if run_mode.startswith("Dry run") else "Send completed.")
                else:
                    st.warning("Completed with some errors.")

                # summary cards
                total = len(result.get("routes", []))
                sent_ok = len([r for r in result.get("routes", []) if r.get("sent") or str(r.get("status","")).startswith("dry-run") or r.get("skipped")])
                fails = total - sent_ok
                c1, c2, c3 = st.columns(3)
                c1.metric("Routes processed", total)
                c2.metric("Success/preview", sent_ok)
                c3.metric("Failed", fails)

                for rr in result.get("routes", []):
                    status = rr.get("status", "")
                    skipped = bool(rr.get("skipped"))
                    ok = bool(rr.get("sent")) or str(status).startswith("dry-run") or skipped
                    if skipped:
                        title = f"SKIPPED — {rr['name']}"
                    else:
                        title = f"{'OK' if ok else 'FAIL'} — {rr['name']} -> {rr['phone']} ({rr['provider']})"
                    with st.expander(title, expanded=True):
                        st.write(f"Status: {status}")
                        if rr.get("message"):
                            st.code(rr["message"], language="text")

        st.markdown("**Last sent log**")
        log_path = APP_DIR / "sent_log.json"
        if log_path.exists():
            try:
                logs = json.loads(log_path.read_text(encoding="utf-8"))
            except Exception:
                logs = []
            if logs:
                st.dataframe(pd.DataFrame(logs)[:30], width="stretch", hide_index=True)
            else:
                st.info("No log entries yet.")
        else:
            st.info("No log entries yet.")

st.divider()
st.caption("Tip: Click ‘Save config’ after changes so the Google Sheet (and scheduled runs) use the latest settings. Keep tokens in secrets, not in public files.")
