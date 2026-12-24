import hmac
import os

import streamlit as st

import core

st.set_page_config(page_title="PteroUPnP", page_icon="🔌", layout="wide")

# ---- optional password
password = os.environ.get("UI_PASSWORD", "")
if password and not st.session_state.get("authed"):
    entered = st.text_input("Password", type="password")
    if entered:
        if hmac.compare_digest(entered, password):
            st.session_state.authed = True
            st.rerun()
        st.error("Wrong password")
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


st.title("🔌 PteroUPnP")

try:
    upnp, local_ip, node, restored, external_ip = connect()
except Exception as e:
    st.error(f"Setup failed: {e}")
    if st.button("Retry"):
        st.cache_resource.clear()
        st.rerun()
    st.stop()

if restored and not st.session_state.get("restored_shown"):
    st.session_state.restored_shown = True
    st.toast(f"Restored on router: {', '.join(restored)}")

# ---- refresh / state
def refresh(panel: bool = False) -> None:
    if panel:
        load_allocs.clear()
    st.session_state.pop("live", None)
    st.rerun()


top = st.columns([6, 1])
top[0].caption(
    f"Node **{node['name']}** ({node['fqdn']}) · local `{local_ip}` · external `{external_ip}`"
)
if top[1].button("🔄 Refresh", use_container_width=True):
    refresh(panel=True)

try:
    allocs = load_allocs(node["id"])
except Exception as e:
    st.error(f"Panel API error: {e}")
    st.stop()

approved = core.approved()

# Router state is only queried when needed (first load, refresh, after an action)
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


# ---- summary
counts = {s: sum(status(a) == s for a in allocs) for s in ("forwarded", "pending", "missing")}
orphans = {k: v for k, v in approved.items() if k not in {(a["port"], a["proto"]) for a in allocs}}
m = st.columns(4)
m[0].metric("✅ Forwarded", counts["forwarded"])
m[1].metric("⬜ Not forwarded", counts["pending"])
m[2].metric("⚠️ Missing on router", counts["missing"])
m[3].metric("🗑️ Stale", len(orphans))

# ---- filters
f = st.columns([3, 2])
query = f[0].text_input("Search", placeholder="server name or port", label_visibility="collapsed")
choice = f[1].segmented_control(
    "Filter",
    ["All", "Forwarded", "Not forwarded"],
    default="All",
    label_visibility="collapsed",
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


shown = [a for a in allocs if visible(a)]
gen = st.session_state.setdefault("gen", 0)  # bumped to reset checkboxes


def skey(a: dict) -> str:
    return f"sel{gen}_{a['port']}_{a['proto']}"


def label_of(a: dict) -> str:
    return f"{a['ip']}:{a['port']} ({a['server']})"


def apply(action: str, items: list[dict]) -> None:
    ok = fail = 0
    for a in items:
        if action == "forward":
            if status(a) == "forwarded":
                continue
            done = core.forward(upnp, local_ip, a["port"], a["proto"], label_of(a))
        else:
            if status(a) in ("pending",):
                continue
            done = core.unforward(upnp, a["port"], a["proto"])
        ok += done
        fail += not done
    st.session_state.gen = gen + 1
    st.session_state.flash_msg = (f"{action.title()}: {ok} done" + (f", {fail} failed" if fail else ""), fail)
    refresh()


if "flash_msg" in st.session_state:
    msg, failed = st.session_state.pop("flash_msg")
    (st.warning if failed else st.success)(msg)

# ---- bulk actions
selected = [a for a in shown if st.session_state.get(skey(a))]
b = st.columns(4)
if b[0].button(f"Forward selected ({len(selected)})", disabled=not selected, use_container_width=True):
    apply("forward", selected)
if b[1].button(f"Remove selected ({len(selected)})", disabled=not selected, use_container_width=True):
    apply("remove", selected)
if b[2].button("Forward all shown", type="primary", disabled=not shown, use_container_width=True):
    apply("forward", shown)
if b[3].button("Remove all shown", disabled=not shown, use_container_width=True):
    apply("remove", shown)

# ---- grouped by server
servers: dict[str, list[dict]] = {}
for a in shown:
    servers.setdefault(a["server"], []).append(a)

if not servers:
    st.info("No allocations match.")

BADGE = {"forwarded": "✅ Forwarded", "pending": "⬜ Not forwarded", "missing": "⚠️ Missing on router"}

for server, items in servers.items():
    n_fw = sum(status(a) == "forwarded" for a in items)
    with st.expander(f"**{server}** — {n_fw}/{len(items)} forwarded", expanded=True):
        h = st.columns([0.5, 1, 1, 2, 3, 1.5])
        for col, t in zip(h, ["", "Port", "Proto", "Status", "Address", ""]):
            col.caption(t)
        for a in items:
            s = status(a)
            c = st.columns([0.5, 1, 1, 2, 3, 1.5])
            c[0].checkbox("select", key=skey(a), label_visibility="collapsed")
            c[1].write(a["port"])
            c[2].write(a["proto"])
            c[3].write(BADGE[s])
            if s == "forwarded":
                c[4].code(f"{external_ip}:{a['port']}", language=None)
                if c[5].button("Remove", key=f"rm{gen}{a['port']}{a['proto']}", use_container_width=True):
                    apply("remove", [a])
            else:
                c[4].write("–")
                if c[5].button(
                    "Forward", key=f"fw{gen}{a['port']}{a['proto']}", type="primary", use_container_width=True
                ):
                    apply("forward", [a])

# ---- stale
if orphans:
    st.divider()
    st.subheader("Stale mappings (no longer in panel)")
    for (port, proto), label in orphans.items():
        c = st.columns([4, 1, 1])
        c[0].write(label)
        c[1].write(f"{proto} {port}")
        if c[2].button("Remove", key=f"orph{port}{proto}"):
            core.unforward(upnp, port, proto)
            refresh()
