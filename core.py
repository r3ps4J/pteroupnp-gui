import os
import socket
import sqlite3
import threading

import miniupnpc
import requests

PANEL_URL = os.environ.get("PANEL_URL", "http://localhost").rstrip("/")
API_KEY = os.environ.get("API_KEY", "")
DB_PATH = os.environ.get("DB_PATH", "data/pteroupnp.db")
IGNORE_ALIAS = {"ignore", "local"}
IGNORE_IP = {"127.0.0.1"}
DESC_PREFIX = "[ptero-upnp]"

_lock = threading.Lock()


# ---------------------------------------------------------------- Panel API
def api_get_all(path: str, params: dict | None = None) -> list[dict]:
    """Fetch every page of a paginated Pterodactyl application API endpoint."""
    items: list[dict] = []
    page = 1
    while True:
        r = requests.get(
            f"{PANEL_URL}/api/application/{path}",
            headers={"Accept": "application/json", "Authorization": f"Bearer {API_KEY}"},
            params={**(params or {}), "per_page": 100, "page": page},
            timeout=15,
        )
        r.raise_for_status()
        body = r.json()
        items += [e["attributes"] for e in body["data"]]
        pg = body.get("meta", {}).get("pagination", {})
        if page >= pg.get("total_pages", 1):
            return items
        page += 1


def get_local_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]


def get_upnp() -> miniupnpc.UPnP:
    upnp = miniupnpc.UPnP()
    upnp.discoverdelay = 200
    if not upnp.discover():
        raise RuntimeError("No UPnP devices found on the network")
    upnp.selectigd()
    return upnp


def find_current_node(upnp: miniupnpc.UPnP, local_ip: str) -> dict:
    known = {local_ip, upnp.externalipaddress()}
    nodes = api_get_all("nodes")
    for node in nodes:
        try:
            if socket.gethostbyname(node["fqdn"]) in known:
                return node
        except OSError:
            continue
    raise RuntimeError(
        f"No Pterodactyl node FQDN resolves to this machine ({known}). "
        f"Nodes: {[n['fqdn'] for n in nodes]}"
    )


def load_allocations(node_id: int) -> list[dict]:
    """Assigned, non-ignored allocations of the node, one entry per (port, protocol)."""
    servers = api_get_all("servers", {"include": "allocations,egg,user"})
    # allocation id -> server name
    owner = {}
    for s in servers:
        limits = s.get("limits") or {}
        rel = s.get("relationships") or {}
        info = {
            "identifier": s.get("identifier"),
            "description": s.get("description") or "",
            "suspended": bool(s.get("suspended")),
            "memory": limits.get("memory"),
            "cpu": limits.get("cpu"),
            "disk": limits.get("disk"),
            "image": (s.get("container") or {}).get("image"),
            "egg": ((rel.get("egg") or {}).get("attributes") or {}).get("name"),
            "created": (s.get("created_at") or "")[:10],
            "owner": (((rel.get("user") or {}).get("attributes")) or {}).get("username"),
            "primary_alloc": s.get("allocation"),
        }
        for a in (rel.get("allocations") or {}).get("data") or []:
            owner[a["attributes"]["id"]] = (s["name"], info)

    rows = []
    for a in api_get_all(f"nodes/{node_id}/allocations"):
        alias = a.get("alias") or a.get("ip_alias") or ""  # ip_alias: Pelican naming
        assigned = a.get("assigned", a.get("server_id") is not None)
        if not assigned or a["ip"] in IGNORE_IP or alias in IGNORE_ALIAS:
            continue
        name, info = owner.get(a["id"], ("?", {}))
        first = alias.split()[0].upper() if alias else ""
        for proto in [first] if first in ("TCP", "UDP") else ["TCP", "UDP"]:
            rows.append(
                {
                    "server": name,
                    "info": info,
                    "ip": a["ip"],
                    "port": a["port"],
                    "proto": proto,
                    "alias": alias,
                    "primary": info.get("primary_alloc") == a["id"],
                }
            )
    return sorted(rows, key=lambda r: (r["port"], r["proto"]))


# ---------------------------------------------------------------- Database
def db() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS mappings (
               port INTEGER NOT NULL,
               proto TEXT NOT NULL,
               label TEXT NOT NULL,
               created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
               PRIMARY KEY (port, proto)
           )"""
    )
    return conn


def approved() -> dict[tuple[int, str], str]:
    with db() as c:
        return {(r["port"], r["proto"]): r["label"] for r in c.execute("SELECT * FROM mappings")}


def approved_since() -> dict[tuple[int, str], str]:
    """(port, proto) -> UTC timestamp 'YYYY-MM-DD HH:MM:SS' of when it was first approved."""
    with db() as c:
        return {(r["port"], r["proto"]): r["created_at"] for r in c.execute("SELECT * FROM mappings")}


# ---------------------------------------------------------------- Forwarding
def is_forwarded(upnp: miniupnpc.UPnP, port: int, proto: str) -> bool:
    try:
        return upnp.getspecificportmapping(port, proto) is not None
    except Exception:
        return False


def forward(upnp: miniupnpc.UPnP, local_ip: str, port: int, proto: str, label: str) -> bool:
    """Create a permanent (lease 0) mapping and remember it in the database."""
    with _lock:
        ok = bool(upnp.addportmapping(port, proto, local_ip, port, f"{DESC_PREFIX} {proto} {label}", ""))
        if ok:
            with db() as c:
                c.execute(
                    "INSERT INTO mappings (port, proto, label) VALUES (?, ?, ?) "
                    "ON CONFLICT(port, proto) DO UPDATE SET label = excluded.label",
                    (port, proto, label),
                )
        return ok


def unforward(upnp: miniupnpc.UPnP, port: int, proto: str) -> bool:
    with _lock:
        try:
            upnp.deleteportmapping(port, proto)
            ok = True
        except Exception:
            ok = not is_forwarded(upnp, port, proto)  # already gone counts as success
        if ok:
            with db() as c:
                c.execute("DELETE FROM mappings WHERE port=? AND proto=?", (port, proto))
        return ok


def restore(upnp: miniupnpc.UPnP, local_ip: str) -> list[str]:
    """Re-apply approved mappings missing on the router (e.g. after a router reboot)."""
    restored = []
    for (port, proto), label in approved().items():
        if not is_forwarded(upnp, port, proto):
            if forward(upnp, local_ip, port, proto, label):
                restored.append(f"{proto} {port}")
    return restored
