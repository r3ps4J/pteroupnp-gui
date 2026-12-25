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

      /* table cells: same height as buttons so numbers/text/badges/buttons line up */
      .pt-cell { height: 36px; line-height: 36px; margin: 0; white-space: nowrap; overflow: hidden; }
      .pt-right { text-align: right; font-variant-numeric: tabular-nums; }
      .pt-head { height: 28px; line-height: 28px; font-size: 0.72rem; font-weight: 600;
                 letter-spacing: .06em; text-transform: uppercase; color: #a1a1aa; }
      .pt-row { border-top: 1px solid rgba(161,161,170,.18); }
      .pt-rowm { display: none; }
      /* Streamlit gives every markdown container margin-bottom:-1rem to cancel the trailing <p> margin.
         Our cells are <div>s (no <p>), so that negative margin just pulls the content up. Reset it. */
      div[data-testid="stMarkdownContainer"]:has(.pt-cell) { margin-bottom: 0 !important; }
      /* border between rows: a hidden marker in the first cell tags the row's column block */
      div[data-testid="stHorizontalBlock"]:has(.pt-rowm) {
        border-top: 1px solid rgba(161,161,170,.18); padding-top: .35rem;
      }
      .pt-badge { display: inline-block; padding: 0 .6rem; height: 22px; line-height: 22px;
                  border-radius: 999px; font-size: .75rem; font-weight: 500; vertical-align: middle; }
      .pt-green { background: rgba(34,197,94,.15); color: #4ade80; }
      .pt-gray { background: rgba(161,161,170,.15); color: #a1a1aa; }
      .pt-orange { background: rgba(249,115,22,.15); color: #fb923c; }

      /* server overview */
      .pt-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: .5rem .9rem; }
      .pt-stat .l { font-size: .68rem; text-transform: uppercase; letter-spacing: .06em; color: #a1a1aa; }
      .pt-stat .v { font-size: .95rem; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .pt-desc { font-size: .8rem; color: #a1a1aa; margin-top: .4rem; }

      /* search box and filter control share the same height */
      div[data-testid="stTextInput"] input { height: 40px; }
      div[data-testid="stButtonGroup"] button { height: 40px; }

      /* toasts: flat shadcn-like card */
      div[data-testid="stToast"] {
        background: #09090b; color: #fafafa; border: 1px solid #27272a; border-radius: 8px;
        box-shadow: 0 8px 24px rgba(0,0,0,.45); padding: .6rem .9rem; font-size: .875rem; min-width: 0;
      }
      div[data-testid="stToast"] [data-testid="stToastDynamicIcon"] { display: none; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---- optional password (welcome card)
password = os.environ.get("UI_PASSWORD", "")
if password and not st.session_state.get("authed"):
    login_slot = st.empty()  # cleared explicitly on success so the card doesn't linger (fade-out)
    with login_slot.container():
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
    if submitted and hmac.compare_digest(entered, password):
        st.session_state.authed = True
        login_slot.empty()  # no st.rerun(): continue straight into the app
    else:
        if submitted:
            st.toast("Wrong password")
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
    msg, _ = st.session_state.pop("toast")
    st.toast(msg)
if restored and not st.session_state.get("restored_shown"):
    st.session_state.restored_shown = True
    st.toast(f"Restored on router: {', '.join(restored)}")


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
since_map = core.approved_since()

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
        return "Unlimited"
    return f"{v / 1024:g} GB" if v >= 1024 else f"{v} MB"


def stat(label: str, value) -> str:
    return f"<div class='pt-stat'><div class='l'>{label}</div><div class='v'>{value}</div></div>"


def overview(info: dict, n_fw: int, total: int) -> str:
    cpu = info.get("cpu")
    stats = [
        stat("Server ID", info.get("identifier") or "–"),
        stat("State", "Suspended" if info.get("suspended") else "Active"),
        stat("Owner", info.get("owner") or "–"),
        stat("Egg", info.get("egg") or "–"),
        stat("Forwarded", f"{n_fw} / {total}"),
        stat("RAM", fmt_mb(info.get("memory"))),
        stat("CPU", f"{cpu}%" if cpu else "Unlimited"),
        stat("Disk", fmt_mb(info.get("disk"))),
    ]
    if info.get("created"):
        stats.append(stat("Created", info["created"]))
    if info.get("image"):
        stats.append(stat("Image", info["image"].split("/")[-1]))
    html = f"<div class='pt-grid'>{''.join(stats)}</div>"
    if info.get("description"):
        html += f"<div class='pt-desc'>{info['description']}</div>"
    return html


def cell(content: str, cls: str = "") -> str:
    return f"<div class='pt-cell {cls}'>{content}</div>"


# ---- one collapsed card per server; actions only ever affect that server.
# The expander label must stay constant, otherwise Streamlit resets it (collapses) on every rerun.
for server, items in shown.items():
    n_fw = sum(status(a) == "forwarded" for a in items)
    info = items[0].get("info") or {}
    with st.expander(f"**{server}**", expanded=bool(query.strip())):
        top = st.columns([5, 3])
        top[0].markdown(overview(info, n_fw, len(items)), unsafe_allow_html=True)
        with top[1].container(horizontal=True, horizontal_alignment="right"):
            if ui.button("Forward all", key=f"fa_{server}", disabled=n_fw == len(items)):
                apply("forward", items)
            if ui.button("Remove all", variant="destructive", key=f"ra_{server}", disabled=n_fw == 0):
                apply("remove", items)
        widths = [0.9, 0.9, 1.6, 1.1, 1.9, 1.9, 1.4]
        with st.container(border=True):
            hdr = st.columns(widths, gap="small")
            for col, title in zip(hdr, ["Port", "Protocol", "Bind IP", "Primary", "Status", "Forwarded since", "Action"]):
                col.markdown(cell(title, "pt-head"), unsafe_allow_html=True)
            for a in items:
                s = status(a)
                c = st.columns(widths, gap="small", vertical_alignment="center")
                c[0].markdown(
                    cell(f"<span class='pt-rowm'></span><b>{a['port']}</b>", "pt-right"), unsafe_allow_html=True
                )
                c[1].markdown(cell(a["proto"]), unsafe_allow_html=True)
                c[2].markdown(cell(a["ip"]), unsafe_allow_html=True)
                c[3].markdown(cell("★ Primary" if a.get("primary") else ""), unsafe_allow_html=True)
                text, color = BADGE[s]
                c[4].markdown(cell(f"<span class='pt-badge pt-{color}'>{text}</span>"), unsafe_allow_html=True)
                since = since_map.get((a["port"], a["proto"]))
                c[5].markdown(cell(since[:16] if since else "–"), unsafe_allow_html=True)
                with c[6]:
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
