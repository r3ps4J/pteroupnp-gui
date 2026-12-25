# PteroUPnP

A lightweight Go + SvelteKit web UI for **[Pterodactyl](https://pterodactyl.io/) and [Pelican](https://pelican.dev/)** game server panels. It lists the port allocations of your node and lets you **manually forward them on your router via UPnP**, and remove them again. Approved ports are stored in a SQLite database so they survive restarts.

## How It Works

1. On startup the backend detects the local IP and discovers the UPnP gateway (router)
2. It queries the panel API to find which node matches this machine's IP
3. It re-applies any previously approved mappings that are missing on the router (e.g. after a router reboot)
4. The embedded web UI lists each server and its assigned allocations (port, protocol, bind IP, primary flag, status, forwarded timestamp)
5. You click **Forward** or **Forward all** to create a permanent UPnP mapping, or **Remove** / **Remove all** to delete it

Mappings whose allocation no longer exists in the panel appear under "Stale mappings" so you can remove them.

### Allocation Filtering

- Only **assigned** allocations (those linked to a server) are listed
- Allocations with aliases `ignore` or `local` are skipped
- Allocations on `127.0.0.1` are skipped
- The first word of an alias sets the protocol: `tcp`, `udp`, or both if unspecified

## Panel Compatibility

| Panel       | Status                                                    |
|-------------|-----------------------------------------------------------|
| Pterodactyl | Supported                                                 |
| Pelican     | Expected to work (same application API), but **untested** |

Pelican's application API closely mirrors Pterodactyl's, and the backend accepts both the `alias` and `ip_alias` field names as well as `assigned` or `server_id` presence. If something differs in your Pelican version (server names showing `?`, missing allocations), please open an issue.

## Setup

### Requirements

- A UPnP-enabled router
- A panel **Application API key** (Pterodactyl: Admin → Application API; Pelican: Admin → API Keys). It needs read access to **Nodes**, **Allocations**, and **Servers** (plus optional read access to **Eggs** and **Users** to show each server's egg and owner).
- The node's FQDN must resolve to this machine's local or external IP (it can also be set directly to an IP address)
- This app must run on the same machine (or LAN) as the node, with access to the router

### Environment Variables

| Variable      | Description                               | Default             |
|---------------|-------------------------------------------|---------------------|
| `PANEL_URL`   | URL of your Pterodactyl / Pelican panel   | `http://localhost`  |
| `API_KEY`     | Application API key                       | (none)              |
| `UI_PASSWORD` | Optional password protecting the UI       | (none, no login)    |
| `DB_PATH`     | SQLite database location                  | `data/pteroupnp.db` |
| `PORT`        | HTTP port the web UI and API listen on    | `8180`              |

### Docker (Recommended)

Edit [docker-compose.yml](docker-compose.yml) to set `PANEL_URL` and `API_KEY` (and optionally `UI_PASSWORD`), then:

```bash
docker compose up -d
```

Open `http://<host>:8180`. The database is stored in `./data`.

> **Note:** `network_mode: host` is required so the container can reach the UPnP gateway.

The compose file uses the image `ghcr.io/r3ps4j/pteroupnp-gui:latest`, published to the GitHub Container Registry by GitHub Actions. To build locally instead, replace the `image:` line with `build: .`.

### Manual Build

Requires **Node.js 22+** and **Go 1.24+**:

```bash
cd frontend && npm ci && npm run build && cd ..
go build -o pteroupnp .
PANEL_URL=http://your-panel.com API_KEY=your_key ./pteroupnp
```

### Development

Run the Go backend and the Vite dev server side by side (Vite proxies `/api` to `localhost:8180`):

```bash
PANEL_URL=http://your-panel.com API_KEY=your_key go run .
```

```bash
cd frontend && npm run dev
```

To preview the UI standalone with mock data (without running Go or connecting to a panel/router), set `VITE_MOCK=1` and open `http://localhost:5173`:

```bash
cd frontend && VITE_MOCK=1 npm run dev
```

In PowerShell on Windows:

```powershell
cd frontend
$env:VITE_MOCK = "1"
npm run dev
```

## Security

Anyone who can open the web UI can open and close ports on your router. Set `UI_PASSWORD` and don't expose port 8180 to the internet; keep it on your LAN or behind a VPN/reverse proxy with TLS. The API key is only read from the environment and never sent to the browser.

## Credits

This project is a fork of [StrangeWill/pteroupnp](https://github.com/StrangeWill/pteroupnp) by William Roush, which provided the original automatic UPnP forwarding for Pterodactyl allocations. This fork has been rewritten in Go with a SvelteKit + shadcn-svelte UI and manual approval.

## AI Usage
This was vibe coded. Because I couldn't be bothered to spend a lot of time on setting it up and just needed something simple for my home server.

## Contributing
If you wish to contribute feel free to do so by opening a pull request.

## License

[MIT](LICENSE)
