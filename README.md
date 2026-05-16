# ⚡ Task Monitor

> **Zero-dependency system monitoring dashboard. Single file. No install. Just `python3 task-monitor.py`.**

[![Python](https://img.shields.io/badge/python-3.8%2B-blue)]()
[![License](https://img.shields.io/badge/license-MIT-green)]()
[![Platform](https://img.shields.io/badge/platform-macOS%20%7C%20Linux-lightgrey)]()

![Task Monitor Dashboard](assets/screenshot.png)

See every process, port, and service on your machine through a beautiful dark-themed web UI. Kill runaway processes, check what's listening on port 8000, restart services — all from your browser.

## Why Task Monitor?

**No dependencies.** Not even pip. Just Python's standard library.

```bash
curl -LO https://raw.githubusercontent.com/wubingle-crypto/task-monitor/main/task-monitor.py
python3 task-monitor.py
# → http://127.0.0.1:9191
```

5 seconds later you're looking at live system data. No npm install, no Docker pull, no database setup.

## Features

| Panel | What it shows | What you can do |
|---|---|---|
| 🖥️ **System** | CPU cores, memory, uptime | At-a-glance health |
| ⚙️ **Processes** | Friendly-named processes with CPU/MEM % | Kill any process (with confirm) |
| 🔌 **Listening Ports** | Port number → process name → PID mapping | Kill the process holding a port |
| 🔌 **Services** | Port-based health checks for any service | Open URL or run restart command |

- **Dark theme** — easy on the eyes, auto-refresh every 5 seconds
- **Single file** — embed it in your tools directory, vendor it, `curl | python3` it
- **Zero deps** — pure Python stdlib + vanilla JS
- **Safe** — all destructive actions require a confirmation toast

## Quick Start

```bash
# Download and run
curl -LO https://raw.githubusercontent.com/wubingle-crypto/task-monitor/main/task-monitor.py
python3 task-monitor.py

# Custom port
python3 task-monitor.py 9090

# Custom config
python3 task-monitor.py 9191 /path/to/config.json
```

Open `http://127.0.0.1:9191`.

## Configuration

Customize which processes and services to track via `monitor-config.json`:

```json
{
  "process_filters": ["python", "node", "nginx", "java", "docker"],
  "friendly_names": {
    "python": "🐍 Python",
    "nginx": "🌐 Nginx",
    "docker": "🐳 Docker"
  },
  "services": {
    "my-api":       { "port": 8000, "open_url": "http://localhost:8000" },
    "postgresql":   { "port": 5432, "restart_cmd": "systemctl restart postgresql" },
    "redis-server": { "port": 6379 }
  }
}
```

### Service Actions

| Field | Description |
|---|---|
| `port` | TCP port to check for health |
| `open_url` | URL to open on "open" action |
| `restart_cmd` | Shell command to restart (macOS/Linux) |

## How It Works

```
┌─────────────┐      ┌──────────────┐      ┌────────────────┐
│ Cache Thread │ ──→ │ Python HTTP  │ ──→ │ Browser (HTML) │
│ (collects    │     │ Server w/    │     │ + JS auto-ref  │
│  every 8s)   │     │ ThreadingMix │     │ (5s interval)  │
└─────────────┘      └──────────────┘      └────────────────┘
```

- Background cache thread prevents slow `ps`/`lsof` calls from blocking the UI
- `ThreadingMixIn` HTTP server — no single-client blocking
- Vanilla JS — no frameworks, no CDN, no build step
- All destructive actions (kill, restart) require confirmation

## Remote Access

SSH tunnel (no open firewall needed):

```bash
ssh -L 9191:127.0.0.1:9191 user@your-server
# Open http://127.0.0.1:9191 locally
```

## Compatibility

| OS | Status |
|---|---|
| macOS | ✅ Fully supported |
| Linux | ✅ Fully supported (ps, lsof) |
| Windows | ❌ Use via WSL |

## When to use this (vs. Grafana / Netdata / Cockpit)

- **Dev machines** — no install, no daemon, no database
- **Quick debugging** — what's listening? what's eating CPU? kill it
- **Embedded / edge** — one 19KB file, embed in your project's `tools/`
- **CI / headless** — SSH tunnel in, check ports, manage services

Those tools are great for production. Task Monitor is for **right now**.

## License

MIT
