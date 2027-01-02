import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from stock_alert import DEFAULT_CONFIG, load_config, resolve_ticker, run_alerts, send_message, verify_twilio_account
from sheet_store import is_sheet_configured, load_config_from_sheet, save_config_to_sheet

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"


st.set_page_config(page_title="Stock Alert Dashboard", page_icon=":material/monitoring:", layout="wide")

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"]  { font-family: 'Manrope', sans-serif; }
.stApp {
  background:
    radial-gradient(circle at top right, rgba(22, 163, 154, 0.12), transparent 28%),
    radial-gradient(circle at left 20%, rgba(245, 158, 11, 0.10), transparent 22%),
    linear-gradient(180deg, #f6fbfa 0%, #eef6f4 100%);
}
.block-container {padding-top: 1.2rem; padding-bottom: 2rem; max-width: 1380px;}
.hero {
  background: linear-gradient(135deg, #123c3a 0%, #1f6f69 55%, #2f8f7a 100%);
  color: #f7fffd;
  padding: 1.4rem 1.5rem;
  border-radius: 22px;
  box-shadow: 0 18px 40px rgba(18, 60, 58, 0.18);
  margin-bottom: 1rem;
}
.hero h1 {margin: 0; font-size: 2rem; font-weight: 800; color: #f7fffd;}
.hero p {margin: 0.35rem 0 0 0; color: rgba(247,255,253,0.86); font-size: 0.98rem;}
.card {
  background: rgba(255,255,255,0.88);
  border: 1px solid rgba(26, 83, 78, 0.10);
  border-radius: 18px;
  padding: 1rem 1rem 0.9rem 1rem;
  box-shadow: 0 8px 24px rgba(24, 54, 52, 0.05);
}
.stat {
  background: #ffffff;
  border: 1px solid #dbeae7;
  border-radius: 16px;
  padding: 0.9rem 1rem;
  box-shadow: 0 6px 18px rgba(23, 58, 56, 0.04);
}
.stat-label {font-size: 0.8rem; color: #5f7471; text-transform: uppercase; letter-spacing: 0.06em;}
.stat-value {font-size: 1.7rem; font-weight: 800; color: #163d3a; margin-top: 0.15rem;}
.pill-ok {display:inline-block; padding:0.2rem 0.6rem; border-radius:999px; background:#e8f7ef; color:#157a4a; font-weight:700; font-size:0.78rem;}
.pill-off {display:inline-block; padding:0.2rem 0.6rem; border-radius:999px; background:#f6ecec; color:#a64646; font-weight:700; font-size:0.78rem;}
.small-note {color: #5f6f6b; font-size: 0.92rem;}
.stTabs [data-baseweb="tab-list"] {
  gap: 0.45rem;
  background: linear-gradient(180deg, #ffffff 0%, #f3faf8 100%);
  padding: 0.45rem;
  border-radius: 18px;
  border: 1px solid #d6e8e4;
  box-shadow: 0 8px 20px rgba(23, 58, 56, 0.05);
}
.stTabs [data-baseweb="tab"] {
  height: 46px;
  padding: 0 1.2rem;
  border-radius: 12px;
  font-weight: 800;
  color: #3f5f5b;
  background: #f7fbfa;
  border: 1px solid transparent;
}
.stTabs [data-baseweb="tab"]:hover {
  background: #ecf7f4;
  color: #1a5c57;
}
.stTabs [aria-selected="true"] {
  background: linear-gradient(135deg, #0f766e 0%, #22a38f 100%) !important;
  color: white !important;
  box-shadow: 0 8px 16px rgba(15, 118, 110, 0.22);
}
.stTabs [data-baseweb="tab-highlight"] {display: none;}
.stTabs [data-baseweb="tab-border"] {display: none;}
.section-title {font-size: 1.25rem; font-weight: 800; color: #163d3a; margin-bottom: 0.15rem;}
.section-sub {color: #607573; margin-bottom: 1rem;}
div[data-testid="stMetric"] {
  background: white;
  border: 1px solid #dbeae7;
  padding: 0.8rem 1rem;
  border-radius: 16px;
  box-shadow: 0 6px 18px rgba(23, 58, 56, 0.04);
}
div[data-testid="stDataFrame"] {border: 1px solid #dbeae7; border-radius: 14px; overflow: hidden;}
.stButton > button {
  border-radius: 12px;
  font-weight: 700;
  min-height: 2.8rem;
  border: 1px solid #cfe0dc;
}
.stButton > button[kind="primary"] {
  background: linear-gradient(135deg, #1f6f69 0%, #2f8f7a 100%);
  border: none;
  box-shadow: 0 8px 18px rgba(31, 111, 105, 0.22);
}
.stButton > button[kind="primary"]:hover {filter: brightness(1.03);}
.workspace-title {font-size: 1rem; font-weight: 800; color: #163d3a; margin-bottom: 0.1rem;}
.workspace-sub {font-size: 0.86rem; color: #607573; margin-bottom: 0.8rem;}
.stTextInput input, .stSelectbox div[data-baseweb="select"] > div, .stTextArea textarea {
  border-radius: 10px !important;
}
</style>
""",
    unsafe_allow_html=True,
)


def read_config() -> dict:
    if is_sheet_configured():
        try:
            return load_config_from_sheet()
        except Exception as e:
            st.warning(f"Google Sheet read failed, using local config. ({type(e).__name__}: {e})")
    if not CONFIG_PATH.exists():
        return load_config(DEFAULT_CONFIG)
    return load_config(CONFIG_PATH)


def save_config(config: dict) -> None:
    # local backup always
    CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    if is_sheet_configured():
        save_config_to_sheet(config)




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


def check_auth() -> bool:
    import hashlib
    user = _secret("APP_USER", "sabarish")
    pwd = _secret("APP_PASSWORD", "Sabarish001")
    expected = hashlib.sha256(f"{user}:{pwd}".encode("utf-8")).hexdigest()[:24]
    # persist login across refresh via query param token
    try:
        qp = st.query_params
        if qp.get("auth") == expected:
            st.session_state["authenticated"] = True
    except Exception:
        pass
    if st.session_state.get("authenticated"):
        return True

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
                if u == str(user) and p == str(pwd):
                    st.session_state["authenticated"] = True
                    try:
                        st.query_params["auth"] = expected
                    except Exception:
                        pass
                    st.rerun()
                else:
                    st.error("Invalid username or password.")
        st.caption("Tip: set APP_USER and APP_PASSWORD in Streamlit secrets for production.")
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
            try:
                if "auth" in st.query_params:
                    del st.query_params["auth"]
            except Exception:
                pass
            st.rerun()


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
    c1, c2 = st.columns(2)
    if c1.button("Enable / Disable", width="stretch"):
        routes[idx]["enabled"] = not bool(routes[idx].get("enabled", True))
        config["routes"] = routes
        with st.spinner("Saving..."):
            save_config(config)
        st.rerun()
    if c2.button("Delete route", width="stretch"):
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
            if st.button("Save settings", width="stretch", type="primary"):
                with st.spinner("Saving settings..."):
                    shared["schedule_times"] = parse_times(new_times)
                    shared["weekdays_only"] = bool(weekdays_only)
                    shared["drop_threshold_pct"] = float(drop_th)
                    shared["rise_threshold_pct"] = float(rise_th)
                    config["shared"] = shared
                    save_config(config)
                st.toast("Settings saved.", icon="✅")
                st.success("Settings saved.")



    with right:
        st.markdown("**Dry run / send now**")
        st.caption("Dry run fetches live prices and shows the exact message without sending WhatsApp/Telegram.")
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
                sent_ok = len([r for r in result.get("routes", []) if r.get("sent") or str(r.get("status","")).startswith("dry-run")])
                fails = total - sent_ok
                c1, c2, c3 = st.columns(3)
                c1.metric("Routes processed", total)
                c2.metric("Success/preview", sent_ok)
                c3.metric("Failed", fails)

                for rr in result.get("routes", []):
                    status = rr.get("status", "")
                    ok = rr.get("sent") or str(status).startswith("dry-run")
                    title = f"{'OK' if ok else 'FAIL'} — {rr['name']} -> {rr['phone']} ({rr['provider']})"
                    with st.expander(title, expanded=True):
                        st.write(f"Status: {status}")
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
st.caption("Tip: Use ‘Save to GitHub’ after changes so GitHub Actions uses the latest config. Keep tokens in secrets (not in public config).")
