import base64
import json
import os
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from stock_alert import DEFAULT_CONFIG, load_config, run_alerts, send_message
from sheet_store import is_sheet_configured, load_config_from_sheet, save_config_to_sheet

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"


st.set_page_config(page_title="Stock Alert Dashboard", page_icon=":material/monitoring:", layout="wide")

st.markdown(
    """
<style>
.block-container {padding-top: 1.5rem; padding-bottom: 2rem; max-width: 1400px;}
.small-note {color: #5f6f6b; font-size: 0.92rem;}
.route-card {border: 1px solid #dbe7e4; border-radius: 14px; padding: 1rem 1rem 0.75rem 1rem; background: #ffffff;}
.metric-row {margin-bottom: 0.5rem;}
.stTabs [data-baseweb="tab-list"] {gap: 0.5rem;}
.stTabs [data-baseweb="tab"] {padding-left: 0.9rem; padding-right: 0.9rem;}
</style>
""",
    unsafe_allow_html=True,
)


def read_config() -> dict:
    if is_sheet_configured():
        try:
            return load_config_from_sheet()
        except Exception as e:
            st.warning(f"Google Sheet read failed, using local config. ({e})")
    if not CONFIG_PATH.exists():
        return load_config(DEFAULT_CONFIG)
    return load_config(CONFIG_PATH)


def save_config(config: dict) -> None:
    # local backup always
    CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    if is_sheet_configured():
        save_config_to_sheet(config)


def github_save_config(config: dict) -> tuple[bool, str]:
    token = os.environ.get("GITHUB_TOKEN") or st.secrets.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPO") or st.secrets.get("GITHUB_REPO", "")
    branch = os.environ.get("GITHUB_BRANCH") or st.secrets.get("GITHUB_BRANCH", "main")
    path = os.environ.get("GITHUB_CONFIG_PATH") or st.secrets.get("GITHUB_CONFIG_PATH", "config.json")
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
    cb = route.get("callmebot") or {}
    st.session_state["form_tw_sid"] = tw.get("account_sid", "")
    st.session_state["form_tw_token"] = tw.get("auth_token", "")
    st.session_state["form_tw_from"] = tw.get("from_number", "whatsapp:+14155238886")
    st.session_state["form_tw_to"] = tw.get("to_number", "")
    st.session_state["form_tg_token"] = tg.get("bot_token", "")
    st.session_state["form_tg_chat"] = tg.get("chat_id", "")
    st.session_state["form_cb_key"] = cb.get("apikey", "")


def clear_form():
    for k in ["form_name","form_provider","form_enabled","form_phone","form_times","form_stock_labels","form_extra_tickers","form_tw_sid","form_tw_token","form_tw_from","form_tw_to","form_tg_token","form_tg_chat","form_cb_key"]:
        st.session_state.pop(k, None)
    st.session_state["edit_route_index"] = None
    st.session_state["form_nonce"] += 1


def check_auth() -> bool:
    user = st.secrets.get("APP_USER", os.environ.get("APP_USER", "sabarish"))
    pwd = st.secrets.get("APP_PASSWORD", os.environ.get("APP_PASSWORD", "Sabarish001"))
    if st.session_state.get("authenticated"):
        return True
    st.title("Stock alert dashboard")
    st.caption("Sign in to manage alerts.")
    with st.container(border=True):
        u = st.text_input("Username")
        p = st.text_input("Password", type="password")
        if st.button("Sign in", type="primary"):
            if u == str(user) and p == str(pwd):
                st.session_state["authenticated"] = True
                st.rerun()
            else:
                st.error("Invalid username or password.")
    st.caption("Set APP_USER and APP_PASSWORD in Streamlit secrets for production.")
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
h1, h2 = st.columns([1.7, 1])
with h1:
    st.title("Stock alert dashboard")
    st.caption("Manage WhatsApp/Telegram stock alerts, routes, schedules, and test messages from one place.")
with h2:
    with st.container(border=True):
        st.markdown("**Quick actions**")
        qa1, qa2, qa3 = st.columns(3)
        if qa1.button("Save config", width="stretch"):
            save_config(config)
            st.success("Saved." + (" (Google Sheet)" if is_sheet_configured() else " (local)"))
        if qa2.button("Save to GitHub", width="stretch"):
            save_config(config)
            ok, msg = github_save_config(config)
            (st.success if ok else st.error)(msg)
        if qa3.button("Logout", width="stretch"):
            st.session_state["authenticated"] = False
            st.rerun()
        st.caption("Storage: " + ("Google Sheet (private)" if is_sheet_configured() else "Local JSON (configure Google Sheet for hosted use)"))

# Summary
s1, s2, s3, s4 = st.columns(4)
s1.metric("Routes", len(routes))
s2.metric("Enabled", len([r for r in routes if r.get("enabled", True)]))
s3.metric("Master stocks", len(stock_master))
s4.metric("Schedule slots", len(shared.get("schedule_times") or []))

st.divider()
tab_routes, tab_edit, tab_stocks, tab_test = st.tabs(["Routes", "Add / edit route", "Stock master", "Test & schedule"])


with tab_routes:
    left, right = st.columns([1.5, 1], gap="large")
    with left:
        st.subheader("Configured numbers")
        st.write("Enable or disable a number, view details, or load it for editing.")
        if not routes:
            st.info("No routes yet. Use the ‘Add / edit route’ tab to create one.")
        else:
            rows = []
            for i, r in enumerate(routes):
                rows.append({
                    "#": i + 1,
                    "Name": r.get("name", ""),
                    "Number / destination": route_destination(r),
                    "Stocks": len(r.get("watchlist") or []),
                    "Times (IST)": ", ".join(r.get("schedule_times") or []),
                    "Provider": r.get("provider", ""),
                    "Enabled": bool(r.get("enabled", True)),
                })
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
        st.subheader("Route details")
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
                    st.write(f"CallMeBot key: {mask(cb.get('apikey',''))}")

            a1, a2, a3, a4 = st.columns(4)
            if a1.button("Edit this route", width="stretch"):
                st.session_state["edit_route_index"] = selected_idx
                load_route_into_form(r)
                st.success("Route loaded into the Add / edit form.")
            if a2.button("Send test message", width="stretch"):
                test_msg = f"Test message from Stock Alert Dashboard\nRoute: {r.get('name')}\nDestination: {route_destination(r)}\nThis confirms your Twilio/WhatsApp setup is working."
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
    st.subheader("Add or edit a number / route")
    st.write("Add a new phone number, Twilio account, stocks, and schedule. You can also load an existing route from the Routes tab and update it.")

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
        provider = c2.selectbox("Provider", ["twilio_whatsapp", "telegram", "callmebot"], index=["twilio_whatsapp","telegram","callmebot"].index(st.session_state.get("form_provider","twilio_whatsapp")))
        enabled = st.checkbox("Enabled", value=bool(st.session_state.get("form_enabled", True)))
        times_raw = st.text_input("Send times (IST, comma separated)", value=st.session_state.get("form_times", "09:30, 12:00, 15:00"), placeholder="09:30, 12:00, 15:00")

        st.markdown("**Stocks for this number**")
        selected_labels = st.multiselect("Choose from stock master", options=list(master_options.keys()), default=default_labels)
        extra_tickers = st.text_input("Extra tickers (optional)", value=st.session_state.get("form_extra_tickers", ""), placeholder="RELIANCE.NS, HDFCBANK.NS")

        st.markdown("**Destination / account details**")
        phone = st.text_input("Phone number (reference)", value=st.session_state.get("form_phone", ""), placeholder="919659654697")

        tw_sid = tw_token = tw_from = tw_to = tg_token = tg_chat = cb_key = ""
        if provider == "twilio_whatsapp":
            tw_sid = st.text_input("Twilio Account SID", value=st.session_state.get("form_tw_sid", ""))
            tw_token = st.text_input("Twilio Auth Token", value=st.session_state.get("form_tw_token", ""), type="password")
            tw_from = st.text_input("Twilio From (WhatsApp)", value=st.session_state.get("form_tw_from", "whatsapp:+14155238886"))
            tw_to = st.text_input("Twilio To (WhatsApp)", value=st.session_state.get("form_tw_to", "whatsapp:+91XXXXXXXXXX"))
        elif provider == "telegram":
            tg_token = st.text_input("Telegram bot token", value=st.session_state.get("form_tg_token", ""), type="password")
            tg_chat = st.text_input("Telegram chat ID", value=st.session_state.get("form_tg_chat", ""))
        else:
            cb_key = st.text_input("CallMeBot API key", value=st.session_state.get("form_cb_key", ""), type="password")

        b1, b2, b3 = st.columns(3)
        save_btn = b1.form_submit_button("Save route", type="primary", width="stretch")
        new_btn = b2.form_submit_button("Clear / new route", width="stretch")
        save_gh = b3.form_submit_button("Save route + GitHub", width="stretch")

    if new_btn:
        clear_form()
        st.rerun()

    if save_btn or save_gh:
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
            if not (tw_sid.strip() or os.environ.get("TWILIO_ACCOUNT_SID") or st.secrets.get("TWILIO_ACCOUNT_SID", "")):
                errors.append("Twilio SID is required (or set TWILIO_ACCOUNT_SID secret).")
            if not (tw_token.strip() or os.environ.get("TWILIO_AUTH_TOKEN") or st.secrets.get("TWILIO_AUTH_TOKEN", "")):
                errors.append("Twilio Auth Token is required (or set TWILIO_AUTH_TOKEN secret).")
        elif provider == "telegram":
            if not tg_token.strip() or not tg_chat.strip():
                errors.append("Telegram token and chat ID are required.")
        else:
            if not phone.strip() or "X" in phone.upper():
                errors.append("Phone number is required for CallMeBot.")
            if not cb_key.strip():
                errors.append("CallMeBot API key is required.")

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
                "callmebot": {"apikey": cb_key.strip()},
            }
            if editing_idx is not None and 0 <= editing_idx < len(routes):
                routes[editing_idx] = route
                msg = f"Updated route: {route['name']}"
            else:
                routes.append(route)
                msg = f"Added route: {route['name']}"
            config["routes"] = routes
            save_config(config)
            st.session_state["selected_route_index"] = (editing_idx if editing_idx is not None else len(routes)-1)
            if save_gh:
                ok, gh_msg = github_save_config(config)
                if ok:
                    st.success(msg + " | " + gh_msg)
                else:
                    st.warning(msg + " | GitHub save failed: " + gh_msg)
            else:
                st.success(msg)
            clear_form()
            st.rerun()


with tab_stocks:
    st.subheader("Stock master")
    st.write("Add or remove stocks. Removing a stock also removes it from all configured routes.")

    with st.container(border=True):
        a1, a2, a3 = st.columns([1.2, 1.2, 0.8])
        new_name = a1.text_input("Stock name", placeholder="HDFC Bank")
        new_ticker = a2.text_input("Ticker (Yahoo Finance)", placeholder="HDFCBANK.NS")
        if a3.button("Add stock", type="primary", width="stretch"):
            if not new_name.strip() or not new_ticker.strip():
                st.error("Stock name and ticker are required.")
            else:
                ticker = new_ticker.strip().upper()
                exists = any(str(m.get("ticker","")).upper() == ticker for m in stock_master)
                if exists:
                    st.warning("Ticker already exists in stock master.")
                else:
                    stock_master.append({"name": new_name.strip(), "ticker": ticker})
                    config["stock_master"] = stock_master
                    save_config(config)
                    st.success(f"Added {new_name.strip()} ({ticker}).")
                    st.rerun()

    if stock_master:
        st.dataframe(pd.DataFrame(stock_master), width="stretch", hide_index=True)
        st.markdown("**Remove stock**")
        opts = [f"{m['name']} ({m['ticker']})" for m in stock_master]
        remove_label = st.selectbox("Select stock to remove", opts)
        remove_idx = opts.index(remove_label)
        ticker_to_remove = stock_master[remove_idx]["ticker"]
        affected = [r.get("name","Route") for r in routes if ticker_to_remove in (r.get("watchlist") or [])]
        if affected:
            st.warning("This will also remove the stock from routes: " + ", ".join(affected))
        if st.button("Remove selected stock", width="content"):
            stock_master.pop(remove_idx)
            # remove from routes
            for r in routes:
                wl = r.get("watchlist") or []
                names = r.get("watchlist_names") or []
                new_wl, new_names = [], []
                for i, t in enumerate(wl):
                    if t == ticker_to_remove:
                        continue
                    new_wl.append(t)
                    if i < len(names):
                        new_names.append(names[i])
                r["watchlist"] = new_wl
                r["watchlist_names"] = new_names
            config["stock_master"] = stock_master
            config["routes"] = routes
            save_config(config)
            st.success(f"Removed {ticker_to_remove} from master and affected routes.")
            st.rerun()
    else:
        st.info("No stocks in master list.")


with tab_test:
    st.subheader("Test, dry run, and schedule")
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
            if st.button("Save settings", width="stretch"):
                shared["schedule_times"] = parse_times(new_times)
                shared["weekdays_only"] = bool(weekdays_only)
                shared["drop_threshold_pct"] = float(drop_th)
                shared["rise_threshold_pct"] = float(rise_th)
                config["shared"] = shared
                save_config(config)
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
