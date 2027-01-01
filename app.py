import base64
import json
import os
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from stock_alert import DEFAULT_CONFIG, load_config, resolve_ticker, run_alerts, send_message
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


def github_save_config(config: dict) -> tuple[bool, str]:
    token = os.environ.get("GITHUB_TOKEN") or _secret("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPO") or _secret("GITHUB_REPO", "")
    branch = os.environ.get("GITHUB_BRANCH") or _secret("GITHUB_BRANCH", "main")
    path = os.environ.get("GITHUB_CONFIG_PATH") or _secret("GITHUB_CONFIG_PATH", "config.json")
    if not token or not repo:
        return False, "Missing GITHUB_TOKEN or GITHUB_REPO. Add them in Streamlit secrets."

    api = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    r = requests.get(api, headers=headers, params={"ref": branch}, timeout=20)
    sha = None
    if r.status_code == 200:
        sha = r.json().get("sha")
    elif r.status_code not in (404,):
        return False, f"GitHub read failed: {r.status_code} {r.text[:200]}"

    content = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    payload = {"message": "Update stock alert config from dashboard", "content": base64.b64encode(content.encode("utf-8")).decode("utf-8"), "branch": branch}
    if sha:
        payload["sha"] = sha
    wr = requests.put(api, headers=headers, json=payload, timeout=20)
    if wr.status_code in (200, 201):
        return True, f"Saved to GitHub ({repo}/{path} on {branch})."
    return False, f"GitHub save failed: {wr.status_code} {wr.text[:300]}"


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
    user = _secret("APP_USER", "sabarish")
    pwd = _secret("APP_PASSWORD", "Sabarish001")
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
        qa1, qa2 = st.columns([1.4, 1])
        if qa1.button("Save config", width="stretch", type="primary"):
            with st.spinner("Saving config..."):
                save_config(config)
            st.toast("Config saved" + (" to Google Sheet." if is_sheet_configured() else " locally."), icon="✅")
            st.success("Saved" + (" to Google Sheet." if is_sheet_configured() else " locally."))
        if qa2.button("Logout", width="stretch"):
            st.session_state["authenticated"] = False
            st.rerun()


# Summary
s1, s2, s3, s4 = st.columns(4)
s1.metric("Routes", len(routes))
s2.metric("Enabled", len([r for r in routes if r.get("enabled", True)]))
s3.metric("Master stocks", len(stock_master))
s4.metric("Schedule slots", len(shared.get("schedule_times") or []))

st.divider()
tab_routes, tab_edit, tab_stocks, tab_test = st.tabs(["  Routes  ", "  Add / Edit  ", "  Stocks  ", "  Test & Schedule  "])


with tab_routes:
    left, right = st.columns([1.5, 1], gap="large")
    with left:
        st.markdown('<div class="section-title">Configured numbers</div>', unsafe_allow_html=True)
        st.markdown('<div class="section-sub">Search, enable/disable, and manage your alert numbers.</div>', unsafe_allow_html=True)
        search_route = st.text_input("Search route / number / stock", placeholder="Type name, number, or stock...")
        if not routes:
            st.info("No routes yet. Use the ‘Add / edit route’ tab to create one.")
        else:
            rows = []
            for i, r in enumerate(routes):
                row = {
                    "#": i + 1,
                    "Name": r.get("name", ""),
                    "Number / destination": route_destination(r),
                    "Stocks": ", ".join((r.get("watchlist_names") or r.get("watchlist") or [])[:4]) + ("..." if len((r.get("watchlist") or [])) > 4 else ""),
                    "Times (IST)": ", ".join(r.get("schedule_times") or []),
                    "Provider": r.get("provider", ""),
                    "Enabled": bool(r.get("enabled", True)),
                }
                hay = " ".join(str(v).lower() for v in row.values())
                if not search_route.strip() or search_route.lower().strip() in hay:
                    rows.append(row)
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

            st.markdown("**Quick enable/disable**")
            for i, r in enumerate(routes):
                c1, c2, c3, c4 = st.columns([2.2, 2.2, 1.2, 1.2])
                c1.write(r.get("name", f"Route {i+1}"))
                c2.caption(route_destination(r))
                new_enabled = c3.toggle("Enabled", value=bool(r.get("enabled", True)), key=f"enabled_{i}")
                if new_enabled != bool(r.get("enabled", True)):
                    routes[i]["enabled"] = new_enabled
                    config["routes"] = routes
                    save_config(config)
                    st.rerun()
                if c4.button("View", key=f"view_{i}", width="stretch"):
                    st.session_state["selected_route_index"] = i

    with right:
        st.markdown('<div class="section-title">Route details</div>', unsafe_allow_html=True)
        st.markdown('<div class="section-sub">Check configuration and send a test message.</div>', unsafe_allow_html=True)
        idx_options = list(range(len(routes)))
        if not idx_options:
            st.info("Select or create a route to see details.")
        else:
            default_idx = st.session_state.get("selected_route_index", 0)
            if default_idx not in idx_options:
                default_idx = 0
            selected_idx = st.selectbox(
                "Select route",
                options=idx_options,
                index=default_idx,
                format_func=lambda i: f"{i+1}. {routes[i].get('name','Route')}",
            )
            st.session_state["selected_route_index"] = selected_idx
            r = routes[selected_idx]
            tw = r.get("twilio") or {}
            tg = r.get("telegram") or {}
            cb = r.get("callmebot") or {}

            with st.container(border=True):
                st.markdown(f"### {r.get('name','Route')}")
                status = "Enabled" if r.get("enabled", True) else "Disabled"
                st.write(f"**Status:** {status}")
                st.write(f"**Provider:** {r.get('provider','')}")
                st.write(f"**Destination:** {route_destination(r)}")
                st.write(f"**Times (IST):** {', '.join(r.get('schedule_times') or []) or 'Not set'}")
                st.write("**Stocks:**")
                names = r.get("watchlist_names") or []
                tickers = r.get("watchlist") or []
                for n, t in zip(names + [""] * max(0, len(tickers)-len(names)), tickers):
                    st.write(f"- {n or t} (`{t}`)")

                with st.expander("Configuration details"):
                    st.write(f"Phone: {r.get('phone','')}")
                    st.write(f"Twilio SID: {mask(tw.get('account_sid',''))}")
                    st.write(f"Twilio Auth Token: {mask(tw.get('auth_token',''))}")
                    st.write(f"Twilio From: {tw.get('from_number','')}")
                    st.write(f"Twilio To: {tw.get('to_number','')}")
                    st.write(f"Telegram chat ID: {tg.get('chat_id','')}")
                    st.write(f"Telegram token: {mask(tg.get('bot_token',''))}")

            a1, a2, a3, a4 = st.columns(4)
            if a1.button("Edit this route", width="stretch"):
                st.session_state["edit_route_index"] = selected_idx
                load_route_into_form(r)
                st.success("Route loaded into the Add / edit form.")
            if a2.button("Send test message", width="stretch"):
                test_msg = f"Test message from Stock Alert Dashboard\nRoute: {r.get('name')}\nDestination: {route_destination(r)}\nThis confirms your Twilio/WhatsApp setup is working."
                with st.spinner("Sending test message..."):
                    ok, status = send_message(r, test_msg)
                (st.success if ok else st.error)(f"Test result: {status}")
            if a3.button("Delete this route", width="stretch"):
                removed = routes.pop(selected_idx)
                config["routes"] = routes
                save_config(config)
                st.session_state["selected_route_index"] = 0
                st.success(f"Deleted {removed.get('name','route')}")
                st.rerun()
            if a4.button("Duplicate route", width="stretch"):
                clone = json.loads(json.dumps(r))
                clone["name"] = f"{clone.get('name','Route')} copy"
                routes.append(clone)
                config["routes"] = routes
                save_config(config)
                st.success("Route duplicated. Edit the copy.")
                st.rerun()


with tab_edit:
    st.markdown('<div class="section-title">Add or edit a route</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Add a new number, Twilio account, stocks, and schedule. Load an existing route from Routes to edit.</div>', unsafe_allow_html=True)

    editing_idx = st.session_state.get("edit_route_index")
    if editing_idx is not None and 0 <= editing_idx < len(routes):
        st.info(f"Editing: {routes[editing_idx].get('name','Route')} (save will update this route)")
    else:
        st.caption("Creating a new route.")

    master_options = {f"{m['name']} ({m['ticker']})": m for m in stock_master}
    default_labels = st.session_state.get("form_stock_labels", [])
    default_labels = [l for l in default_labels if l in master_options]

    with st.form("route_form"):
        c1, c2 = st.columns(2)
        name = c1.text_input("Route name", value=st.session_state.get("form_name", ""), placeholder="My number / Friend name")
        provider_options = ["twilio_whatsapp", "telegram"]
        current_provider = st.session_state.get("form_provider","twilio_whatsapp")
        if current_provider not in provider_options:
            current_provider = "twilio_whatsapp"
        provider = c2.selectbox("Provider", provider_options, index=provider_options.index(current_provider))
        enabled = st.checkbox("Enabled", value=bool(st.session_state.get("form_enabled", True)))
        times_raw = st.text_input("Send times (IST, comma separated)", value=st.session_state.get("form_times", "09:30, 12:00, 15:00"), placeholder="09:30, 12:00, 15:00")

        st.markdown("**Stocks for this number**")
        selected_labels = st.multiselect("Choose from stock master", options=list(master_options.keys()), default=default_labels)
        extra_tickers = st.text_input("Extra tickers (optional)", value=st.session_state.get("form_extra_tickers", ""), placeholder="RELIANCE.NS, HDFCBANK.NS")

        st.markdown("**Destination / account details**")
        phone = st.text_input("Phone number (reference)", value=st.session_state.get("form_phone", ""), placeholder="919659654697")

        tw_sid = tw_token = tw_from = tw_to = tg_token = tg_chat = ""
        if provider == "twilio_whatsapp":
            tw_sid = st.text_input("Twilio Account SID", value=st.session_state.get("form_tw_sid", ""))
            tw_token = st.text_input("Twilio Auth Token", value=st.session_state.get("form_tw_token", ""), type="password")
            tw_from = st.text_input("Twilio From (WhatsApp)", value=st.session_state.get("form_tw_from", "whatsapp:+14155238886"))
            tw_to = st.text_input("Twilio To (WhatsApp)", value=st.session_state.get("form_tw_to", "whatsapp:+91XXXXXXXXXX"))
        elif provider == "telegram":
            tg_token = st.text_input("Telegram bot token", value=st.session_state.get("form_tg_token", ""), type="password")
            tg_chat = st.text_input("Telegram chat ID", value=st.session_state.get("form_tg_chat", ""))

        b1, b2 = st.columns(2)
        save_btn = b1.form_submit_button("Save route", type="primary", width="stretch")
        new_btn = b2.form_submit_button("Clear / new route", width="stretch")

    if new_btn:
        clear_form()
        st.rerun()

    if save_btn:
        watchlist = [master_options[l]["ticker"] for l in selected_labels if l in master_options]
        watchlist_names = [master_options[l]["name"] for l in selected_labels if l in master_options]
        for t in normalize_tickers(extra_tickers):
            if t not in watchlist:
                watchlist.append(t)
                watchlist_names.append(t)

        errors = []
        if not name.strip():
            errors.append("Route name is required.")
        if not watchlist:
            errors.append("Select at least one stock.")
        if provider == "twilio_whatsapp":
            if not tw_to.strip() or "X" in tw_to.upper():
                errors.append("Twilio To number is required (whatsapp:+91...).")
            if not (tw_sid.strip() or os.environ.get("TWILIO_ACCOUNT_SID") or _secret("TWILIO_ACCOUNT_SID", "")):
                errors.append("Twilio SID is required (or set TWILIO_ACCOUNT_SID secret).")
            if not (tw_token.strip() or os.environ.get("TWILIO_AUTH_TOKEN") or _secret("TWILIO_AUTH_TOKEN", "")):
                errors.append("Twilio Auth Token is required (or set TWILIO_AUTH_TOKEN secret).")
        elif provider == "telegram":
            if not tg_token.strip() or not tg_chat.strip():
                errors.append("Telegram token and chat ID are required.")

        if errors:
            for e in errors:
                st.error(e)
        else:
            route = {
                "name": name.strip(),
                "enabled": bool(enabled),
                "provider": provider,
                "phone": phone.strip(),
                "watchlist": watchlist,
                "watchlist_names": watchlist_names,
                "schedule_times": parse_times(times_raw),
                "twilio": {"account_sid": tw_sid.strip(), "auth_token": tw_token.strip(), "from_number": tw_from.strip() or "whatsapp:+14155238886", "to_number": tw_to.strip()},
                "telegram": {"bot_token": tg_token.strip(), "chat_id": tg_chat.strip()},
            }
            if editing_idx is not None and 0 <= editing_idx < len(routes):
                routes[editing_idx] = route
                msg = f"Updated route: {route['name']}"
            else:
                routes.append(route)
                msg = f"Added route: {route['name']}"
            config["routes"] = routes
            with st.spinner("Saving route..."):
                save_config(config)
            st.session_state["selected_route_index"] = (editing_idx if editing_idx is not None else len(routes)-1)
            st.toast("Route saved.", icon="✅")
            clear_form()
            st.rerun()


with tab_stocks:
    st.subheader("Stock master")
    st.write("Add, edit, or remove stocks. **Ticker is optional** — you can search by company name and add the correct NSE stock.")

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
    st.caption("You can edit names, leave ticker blank (auto), or add rows manually. Remove a row to delete a stock (it also removes from routes).")
    stock_filter = st.text_input("Search stock master", placeholder="Filter by stock name or ticker...")
    master_df = pd.DataFrame(stock_master)
    if master_df.empty:
        master_df = pd.DataFrame(columns=["name", "ticker"])
    else:
        master_df = master_df[["name", "ticker"]].copy()
    if stock_filter.strip():
        m = master_df["name"].astype(str).str.lower().str.contains(stock_filter.lower().strip()) | master_df["ticker"].astype(str).str.lower().str.contains(stock_filter.lower().strip())
        st.dataframe(master_df[m], width="stretch", hide_index=True)
        st.caption("Filtered view shown above. Full editable table below.")

    edited = st.data_editor(
        master_df,
        width="stretch",
        num_rows="dynamic",
        hide_index=True,
        column_config={
            "name": st.column_config.TextColumn("Stock name", help="Company name", required=True),
            "ticker": st.column_config.TextColumn("Ticker (optional)", help="Optional. Leave blank for auto-detect. Example: ITC.NS, TCS.NS"),
        },
        key="stock_master_editor",
    )

    def _save_master_from_editor(push_github=False):
        new_master = []
        seen = set()
        for _, row in edited.iterrows():
            name = str(row.get("name", "")).strip()
            ticker = str(row.get("ticker", "")).strip().upper()
            if not name and not ticker:
                continue
            if not name:
                name = ticker
            resolved = resolve_ticker(name, ticker)
            key = resolved.upper()
            if key in seen:
                continue
            seen.add(key)
            new_master.append({"name": name, "ticker": ticker})

        old_keys = {resolve_ticker(m.get('name',''), m.get('ticker','')).upper() for m in stock_master}
        new_keys = {resolve_ticker(m.get('name',''), m.get('ticker','')).upper() for m in new_master}
        removed_keys = old_keys - new_keys
        for r in routes:
            wl = r.get("watchlist") or []
            names = r.get("watchlist_names") or []
            new_wl, new_names = [], []
            for i, t in enumerate(wl):
                disp = names[i] if i < len(names) else t
                resolved_t = resolve_ticker(disp, t)
                if resolved_t.upper() in removed_keys:
                    continue
                new_wl.append(t)
                new_names.append(disp)
            r["watchlist"] = new_wl
            r["watchlist_names"] = new_names

        config["stock_master"] = new_master
        config["routes"] = routes
        save_config(config)
        if push_github:
            ok, msg = github_save_config(config)
            return ok, ("Stock master saved. " + msg), removed_keys
        return True, "Stock master saved.", removed_keys

    if st.button("Save stock master", type="primary", width="content"):
        with st.spinner("Saving stock master..."):
            ok, msg, removed_keys = _save_master_from_editor(False)
        st.toast("Stock master saved.", icon="✅")
        st.success(msg + (f" Removed from routes: {', '.join(sorted(removed_keys))}" if removed_keys else ""))
        st.rerun()

    st.markdown("**Quick edit / delete**")
    if stock_master:
        labels = [f"{m.get('name','')} ({resolve_ticker(m.get('name',''), m.get('ticker',''))})" for m in stock_master]
        sel = st.selectbox("Select stock", labels, key="stock_action_select")
        idx = labels.index(sel)
        e1, e2, e3 = st.columns([2,2,1])
        new_name = e1.text_input("Edit stock name", value=stock_master[idx].get("name",""), key="edit_stock_name")
        new_ticker = e2.text_input("Edit ticker (optional)", value=stock_master[idx].get("ticker",""), key="edit_stock_ticker")
        if e3.button("Save edit", width="stretch"):
            old = stock_master[idx]
            old_key = resolve_ticker(old.get('name',''), old.get('ticker','')).upper()
            stock_master[idx] = {"name": new_name.strip(), "ticker": new_ticker.strip().upper()}
            new_key = resolve_ticker(new_name, new_ticker).upper()
            # update routes if key changed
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
            save_config(config)
            st.success("Stock updated.")
            st.rerun()
        if st.button("Delete selected stock", type="secondary"):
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
            save_config(config)
            st.success(f"Deleted {removed.get('name','stock')} and removed it from routes.")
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

        with st.container(border=True):
            st.markdown("**GitHub Actions (when laptop is off)**")
            st.code(
                "Repo -> Actions -> Stock WhatsApp Alert -> Run workflow\n"
                "dry_run=true for preview, false for real send\n"
                "at_time=09:30 (optional) to send only that slot",
                language="text",
            )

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
                result = run_alerts(tmp_path, dry_run=(run_mode.startswith("Dry run")), force=True)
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
