# ⚡ Task Monitor

> A lightweight, single-file system monitoring dashboard. Zero dependencies — just Python stdlib.

![screenshot](https://img.shields.io/badge/python-3.8%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)
![size](https://img.shields.io/badge/size-%3E%3C200KB-lightgrey)

Run `python3 task-monitor.py` and open `http://127.0.0.1:9191`. That's it.

## Features

- **Processes** — see running processes with friendly names, CPU/MEM %, kill instantly
- **Listening Ports** — discover what's listening where, with PID-to-name mapping
- **Services** — monitor service health by port, open or restart with one click
- **System Info** — CPU cores, memory, uptime, live
- **Dark Theme** — easy on the eyes, auto-refresh every 5s
- **Single File** — embed it, vendor it, `curl | python3` it — no install, no npm, no build

![dashboard preview](https://via.placeholder.com/800x400/0f0f1a/667eea?text=Task+Monitor+Dashboard)

## Quick Start

```bash
# Download and run (no install needed)
curl -LO https://raw.githubusercontent.com/wubingle-crypto/task-monitor/main/task-monitor.py
python3 task-monitor.py

# Or with custom port
python3 task-monitor.py 9090
```

Open `http://127.0.0.1:9191` in your browser.

## Configuration

Customize which processes and services to track via a JSON config file:

```json
{
  "process_filters": ["python", "node", "nginx", "java", "gunicorn"],
  "friendly_names": {
    "python": "🐍 Python",
    "node": "🌱 Node.js",
    "nginx": "🌐 Nginx"
  },
  "services": {
    "my-api":       { "port": 8000, "open_url": "http://localhost:8000" },
    "postgresql":   { "port": 5432, "restart_cmd": "systemctl restart postgresql" },
    "redis-server": { "port": 6379 }
  }
}
```

```bash
python3 task-monitor.py 9191 /path/to/config.json
```

If no config file is specified, it looks for `monitor-config.json` in the same directory as the script.

### Process Filters

Only processes matching at least one filter in `process_filters` are shown. Filters match against the raw command string (case-insensitive). This keeps the process list focused on what matters.

### Service Actions

Each service can define:

| Field | Description |
|---|---|
| `port` | Port to check for health (TCP connect) |
| `open_url` | URL to open when clicking the "Open" action |
| `restart_cmd` | Shell command to restart the service |
| `actions` | Override which action buttons appear (default: `["open"]`) |

## How It Works

```
┌─────────────┐      ┌──────────────┐      ┌────────────────┐
│ Cache Thread │ ──→ │ Python HTTP  │ ──→ │ Browser (HTML) │
│ (collects    │     │ Server w/    │     │ + JS auto-ref  │
│  every 8s)   │     │ ThreadingMix │     │ (5s interval)  │
└─────────────┘      └──────────────┘      └────────────────┘
```

- Background thread collects system data every 8 seconds (avoids blocking the UI)
- Threaded HTTP server handles concurrent requests
- Pure vanilla JS frontend — no framework, no CDN, no build step
- All destructive actions (kill, restart) require a confirmation toast

## Compatibility

| OS | Status |
|---|---|
| macOS | ✅ Fully supported (tested) |
| Linux | ✅ Fully supported |
| Windows | ❌ Not supported (requires `ps`, `lsof`) |

> For Windows, consider running via WSL.

## Remote Access

SSH tunnel (no open firewall needed):

```bash
ssh -L 9191:127.0.0.1:9191 user@your-server
# Open http://127.0.0.1:9191 locally
```

Or run behind nginx as a reverse proxy.

## Why not Grafana / Netdata / Cockpit / ...

Those are great for production monitoring. Task Monitor is for:

- **Dev machines** — no install, no daemon, no database
- **Quick debugging** — what's listening? what's eating CPU? kill it
- **Embedded / edge** — single file, embed it in your tool's `tools/` directory
- **CI / headless** — SSH tunnel in, check ports, manage services

## License

MIT
