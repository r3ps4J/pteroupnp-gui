import hmac
import os

import streamlit as st
import streamlit_shadcn_ui as ui

import core

st.set_page_config(page_title="PteroUPnP", page_icon="🔌", layout="centered")

# Container-like max width, compact vertical padding, no Streamlit chrome.
st.markdown(
    """
    <style>
      .block-container { max-width: 960px; padding-top: 1.2rem; padding-bottom: 1rem; }
      header[data-testid="stHeader"], footer, #MainMenu { display: none; }
      div[data-testid="stVerticalBlock"] { gap: 0.6rem; }
      div[data-testid="stExpander"] details summary { padding: 0.5rem 0.75rem; }
      h1, h2, h3 { padding-top: 0 !important; margin-bottom: 0 !important; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---- optional password (welcome card)
password = os.environ.get("UI_PASSWORD", "")
if password and not st.session_state.get("authed"):
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        st.markdown("<div style='height: 18vh'></div>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown("### 🔌 Welcome to PteroUPnP")
            st.caption("Enter the password to manage your port forwards.")
            with st.form("login", border=False):
                entered = st.text_input("Password", type="password", label_visibility="collapsed",
                                        placeholder="Password")
                submitted = st.form_submit_button("Unlock", type="primary", use_container_width=True)
            if submitted:
                if hmac.compare_digest(entered, password):
                    st.session_state.authed = True
                    st.rerun()
                st.toast("Wrong password", icon="🚫")
    st.stop()


@st.cache_resource
def connect():
    """Discover router + node once per process, then restore approved mappings."""
    local_ip = core.get_local_ip()
    upnp = core.get_upnp()
    node = core.find_current_node(upnp, local_ip)
    restored = core.restore(upnp, local_ip)
    return upnp, local_ip, node, restored, upnp.externalipaddress()


@st.cache_data(ttl=60, show_spinner="Loading allocations from panel...")
def load_allocs(node_id: int) -> list[dict]:
    return core.load_allocations(node_id)


try:
    upnp, local_ip, node, restored, external_ip = connect()
except Exception as e:
    st.error(f"Setup failed: {e}")
    if st.button("Retry"):
        st.cache_resource.clear()
        st.rerun()
    st.stop()

# ---- toasts (shown after the rerun that follows an action)
if "toast" in st.session_state:
    msg, icon = st.session_state.pop("toast")
    st.toast(msg, icon=icon)
if restored and not st.session_state.get("restored_shown"):
    st.session_state.restored_shown = True
    st.toast(f"Restored on router: {', '.join(restored)}", icon="♻️")


def refresh(panel: bool = False) -> None:
    if panel:
        load_allocs.clear()
    st.session_state.pop("live", None)
    st.rerun()


# ---- header
h = st.columns([5, 2], vertical_alignment="center")
h[0].markdown("### 🔌 PteroUPnP")
h[0].caption(f"{node['name']} · {local_ip} → {external_ip}")
with h[1].container(horizontal_alignment="right"):
    if ui.button("Refresh", variant="outline", key="refresh"):
        refresh(panel=True)

try:
    allocs = load_allocs(node["id"])
except Exception as e:
    st.error(f"Panel API error: {e}")
    st.stop()

approved = core.approved()

# Router state is only queried on first load, refresh, and after an action.
if "live" not in st.session_state:
    with st.spinner("Checking router..."):
        st.session_state.live = {
            (a["port"], a["proto"]): core.is_forwarded(upnp, a["port"], a["proto"]) for a in allocs
        }
live = st.session_state.live


def status(a: dict) -> str:
    key = (a["port"], a["proto"])
    if live.get(key):
        return "forwarded"
    return "missing" if key in approved else "pending"


def label_of(a: dict) -> str:
    return f"{a['ip']}:{a['port']} ({a['server']})"


def apply(action: str, items: list[dict]) -> None:
    ok = fail = 0
    for a in items:
        s = status(a)
        if action == "forward":
            if s == "forwarded":
                continue
            done = core.forward(upnp, local_ip, a["port"], a["proto"], label_of(a))
        else:
            if s == "pending":
                continue
            done = core.unforward(upnp, a["port"], a["proto"])
        ok += bool(done)
        fail += not done
    verb = "Forwarded" if action == "forward" else "Removed"
    if fail:
        st.session_state.toast = (f"{verb} {ok}, {fail} failed", "⚠️")
    else:
        st.session_state.toast = (f"{verb} {ok} port{'s' if ok != 1 else ''}", "✅")
    refresh()


# ---- summary
counts = {s: sum(status(a) == s for a in allocs) for s in ("forwarded", "pending", "missing")}
orphans = {k: v for k, v in approved.items() if k not in {(a["port"], a["proto"]) for a in allocs}}
m = st.columns(4)
with m[0]:
    ui.metric_card("Forwarded", str(counts["forwarded"]), key="m1")
with m[1]:
    ui.metric_card("Not forwarded", str(counts["pending"]), key="m2")
with m[2]:
    ui.metric_card("Missing on router", str(counts["missing"]), key="m3")
with m[3]:
    ui.metric_card("Stale", str(len(orphans)), key="m4")

# ---- filters
f = st.columns([3, 2], vertical_alignment="center")
query = f[0].text_input("Search", placeholder="Search server or port", label_visibility="collapsed")
choice = f[1].segmented_control(
    "Filter", ["All", "Forwarded", "Not forwarded"], default="All", label_visibility="collapsed"
) or "All"


def visible(a: dict) -> bool:
    q = query.strip().lower()
    if q and q not in a["server"].lower() and q not in str(a["port"]):
        return False
    s = status(a)
    if choice == "Forwarded":
        return s == "forwarded"
    if choice == "Not forwarded":
        return s != "forwarded"
    return True


servers: dict[str, list[dict]] = {}
for a in allocs:
    servers.setdefault(a["server"], []).append(a)

shown = {name: items for name, items in servers.items() if any(visible(a) for a in items)}
if not shown:
    st.info("No servers match.")

BADGE = {"forwarded": ("Forwarded", "green"), "pending": ("Not forwarded", "gray"),
         "missing": ("Missing on router", "orange")}

def fmt_mb(v) -> str:
    if not v:
        return "unlimited"
    return f"{v / 1024:g} GB" if v >= 1024 else f"{v} MB"


def right(text: str) -> str:
    return f"<div style='text-align:right'>{text}</div>"


# ---- one collapsed card per server; actions only ever affect that server.
# The expander label must stay constant, otherwise Streamlit resets it (collapses) on every rerun.
for server, items in shown.items():
    n_fw = sum(status(a) == "forwarded" for a in items)
    info = items[0].get("info") or {}
    with st.expander(f"**{server}**", expanded=bool(query.strip())):
        top = st.columns([5, 4], vertical_alignment="center")
        with top[0]:
            bits = [
                f"`{info['identifier']}`" if info.get("identifier") else None,
                "🚫 Suspended" if info.get("suspended") else None,
                f"RAM {fmt_mb(info.get('memory'))}" if "memory" in info else None,
                f"CPU {info['cpu']}%" if info.get("cpu") else ("CPU unlimited" if "cpu" in info else None),
                f"Disk {fmt_mb(info.get('disk'))}" if "disk" in info else None,
                f"{n_fw}/{len(items)} forwarded",
            ]
            st.caption(" · ".join(b for b in bits if b))
            if info.get("description"):
                st.caption(info["description"])
        with top[1].container(horizontal=True, horizontal_alignment="right"):
            if ui.button("Forward all", key=f"fa_{server}", disabled=n_fw == len(items)):
                apply("forward", items)
            if ui.button("Remove all", variant="destructive", key=f"ra_{server}", disabled=n_fw == 0):
                apply("remove", items)
        widths = [1, 1, 2, 1.4]
        hdr = st.columns(widths)
        hdr[0].markdown(right("**Port**"), unsafe_allow_html=True)
        hdr[1].markdown("**Protocol**")
        hdr[2].markdown("**Status**")
        hdr[3].markdown(right("**Action**"), unsafe_allow_html=True)
        st.divider()
        for a in items:
            s = status(a)
            c = st.columns(widths, vertical_alignment="center")
            c[0].markdown(right(f"<b>{a['port']}</b>"), unsafe_allow_html=True)
            c[1].write(a["proto"])
            text, color = BADGE[s]
            c[2].badge(text, color=color)
            with c[3].container(horizontal_alignment="right"):
                if s == "forwarded":
                    if ui.button("Remove", variant="outline", key=f"rm_{a['port']}_{a['proto']}"):
                        apply("remove", [a])
                else:
                    if ui.button("Forward", key=f"fw_{a['port']}_{a['proto']}"):
                        apply("forward", [a])

# ---- stale
if orphans:
    st.markdown("##### Stale mappings (no longer in panel)")
    for (port, proto), label in orphans.items():
        c = st.columns([4, 1.5, 1.4], vertical_alignment="center")
        c[0].write(label)
        c[1].write(f"{proto} {port}")
        with c[2]:
            if ui.button("Remove", variant="destructive", key=f"orph_{port}_{proto}"):
                core.unforward(upnp, port, proto)
                st.session_state.toast = (f"Removed {proto} {port}", "✅")
                refresh()
