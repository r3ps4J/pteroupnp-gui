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
    return upnp, local_ip, node, restored


st.title("🔌 PteroUPnP")

try:
    upnp, local_ip, node, restored = connect()
except Exception as e:
    st.error(f"Setup failed: {e}")
    if st.button("Retry"):
        st.cache_resource.clear()
        st.rerun()
    st.stop()

st.caption(
    f"Node **{node['name']}** ({node['fqdn']}) · local IP `{local_ip}` · "
    f"external IP `{upnp.externalipaddress()}`"
)
if restored:
    st.toast(f"Restored on router: {', '.join(restored)}")

if st.button("🔄 Refresh"):
    st.rerun()

try:
    allocs = core.load_allocations(node["id"])
except Exception as e:
    st.error(f"Panel API error: {e}")
    st.stop()

approved = core.approved()
live = {(a["port"], a["proto"]): core.is_forwarded(upnp, a["port"], a["proto"]) for a in allocs}

head = st.columns([2, 1, 1, 2, 2, 2])
for col, title in zip(head, ["Server", "Port", "Proto", "Alias", "Status", "Action"]):
    col.markdown(f"**{title}**")

for a in allocs:
    key = (a["port"], a["proto"])
    label = f"{a['ip']}:{a['port']} ({a['server']})"
    c = st.columns([2, 1, 1, 2, 2, 2])
    c[0].write(a["server"])
    c[1].write(a["port"])
    c[2].write(a["proto"])
    c[3].write(a["alias"] or "–")
    if live[key]:
        c[4].write("✅ Forwarded")
        if c[5].button("Remove", key=f"rm{key}"):
            if core.unforward(upnp, *key):
                st.rerun()
            st.error("Router refused to delete the mapping")
    else:
        c[4].write("⚠️ Approved, missing on router" if key in approved else "⬜ Not forwarded")
        if c[5].button("Forward", key=f"fw{key}", type="primary"):
            if core.forward(upnp, local_ip, a["port"], a["proto"], label):
                st.rerun()
            st.error("Router refused the mapping")

# approved mappings whose allocation no longer exists in the panel
listed = {(a["port"], a["proto"]) for a in allocs}
orphans = {k: v for k, v in approved.items() if k not in listed}
if orphans:
    st.divider()
    st.subheader("Stale mappings (no longer in panel)")
    for (port, proto), label in orphans.items():
        c = st.columns([4, 1, 1])
        c[0].write(label)
        c[1].write(f"{proto} {port}")
        if c[2].button("Remove", key=f"orph{port}{proto}"):
            core.unforward(upnp, port, proto)
            st.rerun()
