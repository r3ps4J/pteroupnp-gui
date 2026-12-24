# PteroUPnP

A small [Streamlit](https://streamlit.io/) web UI for **[Pterodactyl](https://pterodactyl.io/) and [Pelican](https://pelican.dev/)** game server panels. It lists the port allocations of your node and lets you **manually forward them on your router via UPnP**, and remove them again. Approved ports are stored in a SQLite database so they survive restarts.

## How It Works

1. On startup the app detects the local IP and discovers the UPnP gateway (router)
2. It queries the panel API to find which node matches this machine's IP
3. It lists all assigned allocations of that node (server name, port, protocol, alias)
4. You click **Forward** to create a permanent UPnP mapping, or **Remove** to delete it
5. Approved ports are saved in SQLite; on startup any approved mapping missing on the router (e.g. after a router reboot) is re-created

Mappings whose allocation no longer exists in the panel appear under "Stale mappings" so you can remove them.

### Allocation Filtering

- Only **assigned** allocations (those linked to a server) are listed
- Allocations with aliases `ignore` or `local` are skipped
- Allocations on `127.0.0.1` are skipped
- The first word of an alias sets the protocol: `tcp`, `udp`, or both if unspecified

## Panel Compatibility

| Panel       | Status                                                                 |
|-------------|------------------------------------------------------------------------|
| Pterodactyl | Supported                                                              |
| Pelican     | Expected to work (same application API), but **untested**              |

Pelican's application API closely mirrors Pterodactyl's, and the code accepts both the `alias` and `ip_alias` field names. If something differs in your Pelican version (server names showing `?`, missing allocations), please open an issue.

## Setup

### Requirements

- A UPnP-enabled router
- A panel **Application API key** (Pterodactyl: Admin → Application API; Pelican: Admin → API Keys). It needs read access to nodes, allocations and servers.
- The node's FQDN must resolve to this machine's local or external IP (it can also be set directly to an IP address)
- This app must run on the same machine (or LAN) as the node, with access to the router

### Environment Variables

| Variable      | Description                                    | Default             |
|---------------|------------------------------------------------|---------------------|
| `PANEL_URL`   | URL of your Pterodactyl / Pelican panel        | `http://localhost`  |
| `API_KEY`     | Application API key                            | (none)              |
| `UI_PASSWORD` | Optional password protecting the UI            | (none, no login)    |
| `DB_PATH`     | SQLite database location                       | `data/pteroupnp.db` |

### Docker (Recommended)

Edit [docker-compose.yml](docker-compose.yml) to set `PANEL_URL` and `API_KEY` (and optionally `UI_PASSWORD`), then:

```bash
docker compose up -d
```

Open `http://<host>:8501`. The database is stored in `./data`.

> **Note:** `network_mode: host` is required so the container can reach the UPnP gateway.

The compose file uses the image `ghcr.io/r3ps4j/pteroupnp:latest`, published to the GitHub Container Registry by GitHub Actions. To build locally instead, replace the `image:` line with `build: .`.

### Manual

```bash
pip install -r requirements.txt
PANEL_URL=http://your-panel.com API_KEY=your_key streamlit run app.py
```

## Security

Anyone who can open the web UI can open and close ports on your router. Set `UI_PASSWORD` and don't expose port 8501 to the internet; keep it on your LAN or behind a VPN/reverse proxy with TLS. The API key is only read from the environment and never shown in the UI.

## Credits

This project is a fork of [StrangeWill/pteroupnp](https://github.com/StrangeWill/pteroupnp) by William Roush, which provided the original automatic UPnP forwarding for Pterodactyl allocations. This fork replaces the automatic loop with a Streamlit UI and manual approval.

## AI Usage
This was vibe coded. Because I couldn't be bothered to spend a lot of time on setting it up and just needed something simple for my home server.

## Contributing
If you wish to contribute feel free to do so by opening a pull request.

## License

[MIT](LICENSE)
