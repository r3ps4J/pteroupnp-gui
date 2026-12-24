# PteroUPnP

A small [Streamlit](https://streamlit.io/) web UI that lists the port allocations of your [Pterodactyl Panel](https://pterodactyl.io/) node and lets you **manually forward them on your router via UPnP** and remove them again. Approved ports are stored in a SQLite database so they survive restarts.

## How It Works

1. On startup the app detects the local IP and discovers the UPnP gateway (router)
2. It queries the panel API to find which node matches this machine's IP
3. It lists all assigned allocations of that node (with server name, port, protocol, alias)
4. You click **Forward** to create a permanent UPnP mapping, or **Remove** to delete it
5. Approved ports are saved in SQLite; on startup any approved mapping missing on the router (e.g. after a router reboot) is re-created

Mappings whose allocation no longer exists in the panel show up under "Stale mappings" so you can remove them.

### Allocation Filtering

- Only **assigned** allocations (those linked to a server) are listed
- Allocations with aliases `ignore` or `local` are skipped
- Allocations on `127.0.0.1` are skipped
- The first word of an alias sets the protocol: `tcp`, `udp`, or both if unspecified

## Setup

### Requirements

- A UPnP-enabled router
- A Pterodactyl Application API key
- The node's FQDN must resolve to its local or external IP (can also be set directly to an IP address)

### Environment Variables

| Variable      | Description                                         | Default                  |
|---------------|-----------------------------------------------------|--------------------------|
| `PANEL_URL`   | URL of your panel                                   | `http://localhost`       |
| `API_KEY`     | Application API key                                 | (none)                   |
| `UI_PASSWORD` | Optional password protecting the UI                 | (none, no login)         |
| `DB_PATH`     | SQLite database location                            | `data/pteroupnp.db`      |

### Docker (Recommended)

```bash
cp docker-compose.example.yml docker-compose.yml
```

Edit `docker-compose.yml` to set `PANEL_URL` and `API_KEY` (and optionally `UI_PASSWORD`), then:

```bash
docker compose up -d --build
```

Open `http://<host>:8501`. The database is stored in `./data`.

> **Note:** `network_mode: host` is required so the container can reach the UPnP gateway.

Images are published to the GitHub Container Registry as `ghcr.io/<owner>/<repo>` by GitHub Actions. To use one instead of building locally, replace `build: .` in the compose file with `image: ghcr.io/<owner>/<repo>:latest`.

### Manual

```bash
pip install -r requirements.txt
PANEL_URL=http://your-panel.com API_KEY=your_key streamlit run app.py
```

## License

[MIT](LICENSE)
