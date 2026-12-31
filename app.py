import base64
import json
import os
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from stock_alert import DEFAULT_CONFIG, load_config, run_alerts

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"


st.set_page_config(page_title="Stock Market Alert Dashboard", page_icon=":material/monitoring:", layout="wide")


def read_config() -> dict:
    if not CONFIG_PATH.exists():
        return load_config(DEFAULT_CONFIG)
    return load_config(CONFIG_PATH)


def save_config(config: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")


def github_save_config(config: dict) -> tuple[bool, str]:
    """Save config.json to GitHub repo via API (for Streamlit Cloud / no-git-push workflow)."""
    token = os.environ.get("GITHUB_TOKEN") or st.secrets.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPO") or st.secrets.get("GITHUB_REPO", "")  # owner/repo
    branch = os.environ.get("GITHUB_BRANCH") or st.secrets.get("GITHUB_BRANCH", "main")
    path = os.environ.get("GITHUB_CONFIG_PATH") or st.secrets.get("GITHUB_CONFIG_PATH", "config.json")
    if not token or not repo:
        return False, "Missing GITHUB_TOKEN or GITHUB_REPO. Add them in Streamlit secrets."

    api = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}

    # get existing sha (needed for update)
    r = requests.get(api, headers=headers, params={"ref": branch}, timeout=20)
    sha = None
    if r.status_code == 200:
        sha = r.json().get("sha")
    elif r.status_code not in (404,):
        return False, f"GitHub read failed: {r.status_code} {r.text[:200]}"

    content = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    payload = {
        "message": "Update stock alert config from dashboard",
        "content": base64.b64encode(content.encode("utf-8")).decode("utf-8"),
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha

    wr = requests.put(api, headers=headers, json=payload, timeout=20)
    if wr.status_code in (200, 201):
        return True, f"Saved to GitHub ({repo}/{path} on {branch}). GitHub Actions will use latest config."
    return False, f"GitHub save failed: {wr.status_code} {wr.text[:300]}"


def mask(v: str) -> str:
    v = str(v or "")
    if not v:
        return ""
    if len(v) <= 6:
        return "*" * len(v)
    return v[:3] + "*" * (len(v) - 6) + v[-3:]


def normalize_tickers(raw: str) -> list[str]:
    parts = []
    for chunk in raw.replace("\n", ",").replace(";", ",").split(","):
        item = chunk.strip()
        if item:
            parts.append(item)
    out = []
    seen = set()
    for p in parts:
        k = p.upper()
        if k not in seen:
            seen.add(k)
            out.append(p.upper())
    return out


config = read_config()
shared = config.setdefault("shared", {})
routes = config.setdefault("routes", [])
stock_master = config.setdefault("stock_master", [])

st.title("Stock Market Alert Dashboard")
st.caption("Configure Indian share market stocks, map them to phone numbers, and send 9:35 AM alerts (Mon-Fri).")

# Summary
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total routes", len(routes))
c2.metric("Enabled routes", len([r for r in routes if r.get("enabled", True)]))
c3.metric("Master stocks", len(stock_master))
c4.metric("Configured numbers", len({str(r.get('phone','')).strip() or str((r.get('twilio') or {}).get('to_number','')).strip() or str((r.get('telegram') or {}).get('chat_id','')).strip() for r in routes}))
st.divider()

tab1, tab2, tab3 = st.tabs(["Configured routes", "Add / edit route", "Schedule & test"])

with tab1:
    st.subheader("Already configured list (which stocks -> which number)")
    if not routes:
        st.info("No routes configured yet.")
    else:
        rows = []
        for i, r in enumerate(routes, start=1):
            provider = r.get("provider", "")
            if provider == "twilio_whatsapp":
                dest = (r.get("twilio") or {}).get("to_number") or r.get("phone", "")
            elif provider == "telegram":
                dest = "Telegram chat " + str((r.get("telegram") or {}).get("chat_id", ""))
            else:
                dest = r.get("phone", "")
            names = r.get("watchlist_names") or r.get("watchlist") or []
            rows.append({
                "#": i,
                "Route": r.get("name", ""),
                "Provider": provider,
                "Phone/To": dest,
                "Stocks": ", ".join(names),
                "Times (IST)": ", ".join(r.get("schedule_times") or []),
                "Enabled": "Yes" if r.get("enabled", True) else "No",
            })
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

        st.markdown("**One-by-one details**")
        for i, r in enumerate(routes, start=1):
            provider = r.get("provider", "")
            names = r.get("watchlist_names") or []
            tickers = r.get("watchlist") or []
            if provider == "twilio_whatsapp":
                tw = r.get("twilio") or {}
                dest = tw.get("to_number") or r.get("phone", "")
                cred = f"Twilio SID: {mask(tw.get('account_sid',''))} | From: {tw.get('from_number','')}"
            elif provider == "telegram":
                tg = r.get("telegram") or {}
                dest = f"Telegram chat_id: {tg.get('chat_id','')}"
                cred = f"Bot token: {mask(tg.get('bot_token',''))}"
            else:
                cb = r.get("callmebot") or {}
                dest = r.get("phone", "")
                cred = f"CallMeBot key: {mask(cb.get('apikey', r.get('apikey','')))}"
            with st.container(border=True):
                st.markdown(f"**{i}. {r.get('name','Route')}** ({'Enabled' if r.get('enabled', True) else 'Disabled'})")
                st.write(f"Provider: {provider}")
                st.write(f"Send to: {dest}")
                st.write(f"Credentials: {cred}")
                st.write(f"Times (IST): {', '.join(r.get('schedule_times') or []) or '(not set)'}")
                st.write("Stocks:")
                for n, t in zip(names + [""] * max(0, len(tickers)-len(names)), tickers):
                    label = n or t
                    st.write(f"- {label}  (`{t}`)")

        st.markdown("**Manage**")
        names = [r.get("name", f"Route {i+1}") for i, r in enumerate(routes)]
        selected = st.selectbox("Select route", names)
        m1, m2, m3, m4 = st.columns(4)
        idx = names.index(selected)
        if m1.button("Enable / Disable", width="stretch"):
            routes[idx]["enabled"] = not routes[idx].get("enabled", True)
            config["routes"] = routes
            save_config(config)
            st.rerun()
        if m2.button("Delete route", width="stretch"):
            removed = routes.pop(idx)
            config["routes"] = routes
            save_config(config)
            st.success(f"Deleted {removed.get('name')}")
            st.rerun()
        if m3.button("Reload", width="stretch"):
            st.rerun()
        if m4.button("Save to GitHub", width="stretch"):
            save_config(config)
            ok, msg = github_save_config(config)
            if ok:
                st.success(msg)
            else:
                st.error(msg)
                st.caption("Tip: set GITHUB_TOKEN, GITHUB_REPO, GITHUB_BRANCH in Streamlit secrets.")

with tab2:
    st.subheader("Add / update route")
    st.write("Pick stocks and assign them to a phone number. Each route sends only its configured stocks.")

    master_options = {f"{m['name']} ({m['ticker']})": m for m in stock_master}
    default_selection = []

    with st.form("route_form"):
        route_name = st.text_input("Route name", placeholder="Phone 1")
        provider = st.selectbox("Send method (provider)", ["twilio_whatsapp", "telegram", "callmebot"], index=0,
                                help="Twilio WhatsApp = automatic WhatsApp (recommended). Telegram = easiest free automatic option. CallMeBot = needs CallMeBot API key.")
        enabled = st.checkbox("Enabled", value=True)

        st.markdown("**Stocks for this number**")
        selected_labels = st.multiselect("Choose from master stock list", options=list(master_options.keys()), default=default_selection)
        extra_tickers = st.text_input("Extra tickers (optional, comma separated)", placeholder="RELIANCE.NS, HDFCBANK.NS")

        st.markdown("**Schedule times (IST)**")
        schedule_times_raw = st.text_input("Send times (comma separated, HH:MM)", value="09:30, 12:00, 15:00", help="Example: 09:30, 12:00, 15:00")

        st.markdown("**Destination / credentials**")
        phone = st.text_input("Phone number (for reference / CallMeBot)", placeholder="919876543210")

        tw_sid = tw_token = tw_from = tw_to = ""
        tg_token = tg_chat = ""
        cb_key = ""
        if provider == "twilio_whatsapp":
            st.info("Twilio WhatsApp (automatic): create free Twilio account + WhatsApp Sandbox. Use sandbox 'from' number and your joined 'to' number.")
            tw_sid = st.text_input("Twilio Account SID", placeholder="ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx")
            tw_token = st.text_input("Twilio Auth Token", type="password", placeholder="Auth token")
            tw_from = st.text_input("Twilio From (WhatsApp sandbox)", value="whatsapp:+14155238886")
            tw_to = st.text_input("To WhatsApp number", value="whatsapp:+91XXXXXXXXXX", help="Format: whatsapp:+919876543210")
        elif provider == "telegram":
            st.info("Telegram (easy automatic): create bot with @BotFather, get bot token, message bot, get chat_id.")
            tg_token = st.text_input("Telegram bot token", type="password", placeholder="123456:ABC...")
            tg_chat = st.text_input("Telegram chat ID", placeholder="123456789")
        else:
            st.info("CallMeBot: each receiving number must activate and get its own API key.")
            cb_key = st.text_input("CallMeBot API key (for this number)", type="password")

        submitted = st.form_submit_button("Save route", type="primary", width="stretch")

    if submitted:
        watchlist = [master_options[l]["ticker"] for l in selected_labels]
        watchlist_names = [master_options[l]["name"] for l in selected_labels]
        for t in normalize_tickers(extra_tickers):
            if t not in watchlist:
                watchlist.append(t)
                watchlist_names.append(t)

        errors = []
        if not route_name.strip():
            errors.append("Route name is required.")
        if not watchlist:
            errors.append("Select at least one stock.")
        if provider == "twilio_whatsapp":
            if not tw_sid.strip() or not tw_token.strip():
                errors.append("Twilio SID and Auth Token are required.")
            if not tw_to.strip() or "X" in tw_to.upper():
                errors.append("Valid Twilio To WhatsApp number is required (whatsapp:+91...).")
        elif provider == "telegram":
            if not tg_token.strip() or not tg_chat.strip():
                errors.append("Telegram bot token and chat ID are required.")
        else:
            if not phone.strip() or "X" in phone.upper():
                errors.append("Valid phone number is required for CallMeBot.")
            if not cb_key.strip():
                errors.append("CallMeBot API key is required.")

        if errors:
            for e in errors:
                st.error(e)
        else:
            schedule_times = [t.strip() for t in schedule_times_raw.replace(";", ",").split(",") if t.strip()]
            route = {
                "name": route_name.strip(),
                "enabled": bool(enabled),
                "provider": provider,
                "phone": phone.strip(),
                "watchlist": watchlist,
                "watchlist_names": watchlist_names,
                "schedule_times": schedule_times,
                "twilio": {"account_sid": tw_sid.strip(), "auth_token": tw_token.strip(), "from_number": tw_from.strip(), "to_number": tw_to.strip()},
                "telegram": {"bot_token": tg_token.strip(), "chat_id": tg_chat.strip()},
                "callmebot": {"apikey": cb_key.strip()},
            }
            existing_idx = next((i for i, r in enumerate(routes) if str(r.get("name", "")).strip().lower() == route_name.strip().lower()), None)
            if existing_idx is None:
                routes.append(route)
                st.success(f"Added route: {route_name}")
            else:
                routes[existing_idx] = route
                st.success(f"Updated route: {route_name}")
            config["routes"] = routes
            save_config(config)
            st.rerun()

    with st.expander("Stock master (10 stocks)"):
        st.dataframe(pd.DataFrame(stock_master), width="stretch", hide_index=True)
        st.caption("Edit stock_master in config.json to add/change tickers. Current mapping is pre-filled for your 10 stocks.")

with tab3:
    st.subheader("Schedule and test")
    left, right = st.columns([1, 1.2], gap="large")
    with left:
        with st.container(border=True):
            st.markdown("**9:35 AM schedule (Mon-Fri, market days)**")
            task_cmd = (
                'schtasks /Create /SC WEEKLY /D MON,TUE,WED,THU,FRI '
                '/TN "StockWhatsAppAlert" '
                f'/TR "\\"{APP_DIR / "run_alert.bat"}\\"" '
                '/ST 09:35 /F'
            )
            st.code(task_cmd, language="bat")
            st.caption("Runs once daily at 09:35. Script checks weekday; exchange holidays may return last close/N.A.")
        with st.container(border=True):
            st.markdown("**How to get automatic WhatsApp (Twilio sandbox, no CallMeBot)**")
            st.markdown(
                """
1. Create a free Twilio account.
2. In Twilio Console, open **Messaging > Try it out > Send a WhatsApp message** (Sandbox).
3. From your WhatsApp phone, send the shown join code to the Twilio sandbox number.
4. Copy: **Account SID**, **Auth Token**, sandbox **From** (`whatsapp:+14155238886`), and your **To** (`whatsapp:+91<your_number>`).
5. Put these in the route (provider = `twilio_whatsapp`) in this dashboard.

This sends real WhatsApp messages automatically (sandbox requires each receiver to join once).
"""
            )
    with right:
        st.markdown("**Test now**")
        d1, d2 = st.columns(2)
        dry = d1.button("Dry run (preview only)", width="stretch")
        send = d2.button("Send now", type="primary", width="stretch")
        if dry or send:
            with st.spinner("Fetching live prices and building messages..."):
                result = run_alerts(CONFIG_PATH, dry_run=dry, force=True)
            if result.get("message") and not result.get("routes"):
                st.error(result.get("message"))
            else:
                if result.get("ok"):
                    st.success("Done." if not dry else "Preview ready (no messages sent).")
                else:
                    st.warning("Some routes failed. See details below.")
                for rr in result.get("routes", []):
                    with st.expander(f"{rr['name']} -> {rr['phone']} [{rr['provider']}] : {rr['status']}", expanded=True):
                        st.code(rr["message"], language="text")

st.divider()
st.caption("Prices fetched via Yahoo Finance (yfinance). Informational only, not investment advice.")
