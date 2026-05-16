#!/usr/bin/env python3
"""
Task Monitor — lightweight system monitoring dashboard
Single file, zero deps (stdlib only). Run: python3 task-monitor.py
Opens a dark-themed web UI at http://127.0.0.1:9191
"""
import json, os, socket, subprocess, sys, time, signal
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from pathlib import Path
from threading import Thread, Lock
from urllib.parse import urlparse

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 9191
CONFIG_PATH = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).parent / "monitor-config.json"
_cache = {"data": None, "ts": 0, "lock": Lock()}
CACHE_TTL = 8


# ----- Config -----
DEFAULT_CONFIG = {
    "process_filters": ["python", "node", "nginx", "java", "gunicorn", "uvicorn"],
    "friendly_names": {
        "agentmemory": "\U0001f9e0 AgentMemory",
        "task-monitor": "\u26a1 Task Monitor",
        "python": "\U0001f40d Python",
        "node": "\U0001f331 Node.js",
        "nginx": "\U0001f310 Nginx",
        "java": "\u2615 Java",
    },
    "services": {
        "web":       {"port": 80,   "open_url": "http://localhost"},
        "web-ssl":   {"port": 443,  "open_url": "https://localhost"},
        "api":       {"port": 8000,  "actions": ["open"]},
        "database":  {"port": 5432},
        "redis":     {"port": 6379},
    },
}

def load_config():
    try:
        if CONFIG_PATH.exists():
            return json.loads(CONFIG_PATH.read_text())
    except: pass
    return DEFAULT_CONFIG.copy()

config = load_config()
PROCESS_FILTERS = config.get("process_filters", DEFAULT_CONFIG["process_filters"])
FRIENDLY_NAMES = {**DEFAULT_CONFIG["friendly_names"], **config.get("friendly_names", {})}
SERVICE_DEFS = {**DEFAULT_CONFIG["services"], **config.get("services", {})}


# ----- Data Collector -----

def friendly_name(cmd):
    cl = cmd.lower()
    for key, label in FRIENDLY_NAMES.items():
        if key in cl:
            return label
    # Detect by process type
    for f in PROCESS_FILTERS:
        if f in cl:
            stem = Path(cmd.split("/")[-1]).stem if "/" in cmd else cmd.split()[0]
            return f"\u2699\ufe0f {stem}"
    return None

def collect_processes():
    procs = []
    try:
        r = subprocess.run(["ps", "-eo", "pid,ppid,%cpu,%mem,command"],
                           capture_output=True, text=True, timeout=5)
        for line in r.stdout.splitlines():
            if "COMMAND" in line or not line.strip():
                continue
            parts = line.split(None, 5)
            if len(parts) < 5:
                continue
            cmd = parts[4] if len(parts) == 5 else parts[4] + " " + parts[5]
            name = friendly_name(cmd[:120])
            if name:
                procs.append({
                    "pid": parts[0], "ppid": parts[1],
                    "cpu": parts[2], "mem": parts[3],
                    "cmd": cmd[:120], "name": name
                })
    except: pass
    return procs

def collect_ports(pid_to_name):
    ports = []
    try:
        r = subprocess.run(["lsof", "-i", "-P", "-n"],
                           capture_output=True, text=True, timeout=5)
        seen = set()
        for line in r.stdout.splitlines():
            pl = line.split()
            if len(pl) >= 9 and any("LISTEN" in x for x in pl):
                addr = pl[8]
                if ":" not in addr:
                    continue
                host, port = addr.rsplit(":", 1)
                if not port.isdigit() or int(port) >= 50000 or port in seen:
                    continue
                seen.add(port)
                pname = pid_to_name.get(pl[1], "?")
                ports.append({"host": host, "port": port, "pid": pl[1], "name": pname})
        ports.sort(key=lambda x: int(x["port"]))
    except: pass
    return ports

def collect_services():
    svcs = {}
    for name, svc in SERVICE_DEFS.items():
        port = svc.get("port", 0)
        try:
            s = socket.create_connection(("127.0.0.1", port), timeout=1.5)
            s.close()
            svcs[name] = "running"
        except:
            svcs[name] = "down"
    return svcs

def collect_system_info():
    info = {}
    try:
        # Uptime
        with open("/proc/uptime") as f:
            uptime_secs = float(f.read().split()[0])
            info["uptime"] = uptime_secs
    except:
        try:
            r = subprocess.run(["sysctl", "-n", "kern.boottime"],
                            capture_output=True, text=True, timeout=3)
            if r.stdout:
                # Parse: { sec = 1234567, usec = 0 }
                import re
                m = re.search(r"sec = (\d+)", r.stdout)
                if m:
                    boot = int(m.group(1))
                    info["uptime"] = time.time() - boot
        except: pass
    # CPU cores
    try:
        info["cpu_cores"] = os.cpu_count()
    except:
        info["cpu_cores"] = "?"
    # Memory
    try:
        r = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=3)
        total_mem = 0
        for line in r.stdout.splitlines():
            s = line.strip()
            if "pages" in s.lower() and ":" in s:
                try:
                    val = int(s.split(":")[1].strip().rstrip("."))
                    total_mem += val
                except: pass
        info["mem_pages"] = total_mem
        page_size = 16384  # Apple Silicon
        info["mem_total_gb"] = round(total_mem * page_size / (1024**3), 1)
    except:
        pass
    return info

def _collect():
    procs = collect_processes()
    pid_to_name = {p["pid"]: p["name"] for p in procs}
    return {
        "processes": procs,
        "ports": collect_ports(pid_to_name),
        "services": collect_services(),
        "system": collect_system_info(),
        "time": time.time(),
    }


# ----- Cache Worker -----

def _cache_worker():
    while True:
        with _cache["lock"]:
            _cache["data"] = _collect()
            _cache["ts"] = time.time()
        time.sleep(CACHE_TTL)


# ----- HTTP Server -----

class AsyncServer(ThreadingMixIn, HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/":
            self._send_html()
        elif p == "/api/data":
            with _cache["lock"]:
                d = _cache["data"]
            self._send_json(d or _collect())
        else:
            self.send_error(404)

    def do_POST(self):
        p = urlparse(self.path).path
        try:
            b = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        except:
            b = {}
        ok = b.get("confirm", False)

        if p.startswith("/api/kill/"):
            pid = p.split("/")[-1]
            if not pid.isdigit():
                return self._json({"ok": False, "error": "bad pid"}, 400)
            if not ok:
                return self._json({"ok": False, "need_confirm": True, "msg": f"Kill PID {pid}?"})
            try:
                os.kill(int(pid), signal.SIGTERM)
                Thread(target=lambda: (
                    time.sleep(1),
                    os.kill(int(pid), signal.SIGKILL)
                    if os.kill(int(pid), 0) is None else None
                ), daemon=True).start()
                return self._json({"ok": True, "msg": f"PID {pid} terminated"})
            except PermissionError:
                return self._json({"ok": False, "error": "Permission denied (try sudo)"}, 500)
            except ProcessLookupError:
                return self._json({"ok": True, "msg": "Already gone"})
            except Exception as e:
                return self._json({"ok": False, "error": str(e)}, 500)

        elif p.startswith("/api/service/"):
            parts = p.split("/")
            if len(parts) < 5:
                return self._json({"ok": False}, 400)
            svc, act = parts[3], parts[4]
            if not ok:
                return self._json({"ok": False, "need_confirm": True, "msg": f"{act} {svc}?"})
            sfx = SERVICE_DEFS.get(svc, {})

            if act == "open":
                url = sfx.get("open_url", f"http://localhost:{sfx.get('port', 80)}")
                try:
                    subprocess.Popen(["open", url],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return self._json({"ok": True, "msg": f"Opened {url}"})
                except FileNotFoundError:
                    return self._json({"ok": True, "msg": f"Open {url} in your browser"})
            elif act == "restart":
                script = sfx.get("restart_cmd")
                if not script:
                    return self._json({"ok": False, "error": "No restart command configured"}, 400)
                subprocess.Popen(script, shell=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return self._json({"ok": True, "msg": f"{svc} restart triggered"})
            else:
                return self._json({"ok": False, "error": f"Unknown action: {act}"}, 400)

        return self._json({"ok": False}, 404)

    def _send_html(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html;charset=utf-8")
        self.end_headers()
        self.wfile.write(HTML_PAGE.encode())

    def _send_json(self, d, code=200):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(d, ensure_ascii=False).encode())

    def _json(self, d, code=200):
        self._send_json(d, code)

    def log_message(self, *a):
        pass


# ----- HTML Page -----

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en" data-bs-theme="dark">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Task Monitor</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
:root{--bg:#0f0f1a;--card:#1a1a2e;--border:#2a2a3e;--text:#e1e7ef;--muted:#6c7a8a;--accent:#667eea;--danger:#ef4444;--success:#22c55e}
body{background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,sans-serif;min-height:100vh}
.navbar{background:#12121e;border-bottom:1px solid var(--border);padding:12px 24px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px}
.navbar h1{font-size:1.1rem;font-weight:600}
.ts{color:var(--muted);font-size:0.75rem}
.container{padding:16px;max-width:1400px;margin:0 auto}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:768px){.grid{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--border);border-radius:12px;overflow:hidden}
.card-hdr{padding:12px 14px;border-bottom:1px solid var(--border);display:flex;justify-content:space-between;align-items:center;font-weight:600;font-size:0.9rem}
.card-body{padding:0}
.item{padding:10px 14px;border-bottom:1px solid var(--border);font-size:0.85rem;transition:background .15s}
.item:hover{background:rgba(102,126,234,0.06)}
.item:last-child{border-bottom:0}
.item-row{display:flex;justify-content:space-between;align-items:center;gap:8px}
.tag{background:#2d2d4a;color:#a78bfa;border-radius:4px;padding:1px 8px;font-size:0.7rem;white-space:nowrap}
.ts-sm{color:var(--muted);font-size:0.7rem}
.empty{padding:20px;text-align:center;color:var(--muted);font-size:0.85rem}
.row2{display:flex;gap:10px;margin-top:4px;flex-wrap:wrap;align-items:center}
.loading{text-align:center;padding:30px;color:var(--muted)}
.spinner{display:inline-block;width:20px;height:20px;border:2px solid var(--border);border-top-color:var(--accent);border-radius:50%;animation:spin .8s linear infinite;margin-right:8px;vertical-align:middle}
@keyframes spin{to{transform:rotate(360deg)}}
.act-btn{display:none;padding:2px 8px;border:1px solid var(--border);border-radius:4px;background:transparent;color:var(--muted);font-size:0.7rem;cursor:pointer}
.item:hover .act-btn{display:inline-block}
.act-btn:hover{background:var(--accent);color:#fff;border-color:var(--accent)}
.act-btn.danger:hover{background:var(--danger);border-color:var(--danger)}
.toast{position:fixed;bottom:20px;right:20px;background:#1a1a2e;border:1px solid var(--border);border-radius:8px;padding:10px 16px;font-size:0.85rem;z-index:999;display:none;max-width:350px;box-shadow:0 4px 20px rgba(0,0,0,.4)}
.toast.show{display:block;animation:fadeIn .2s}
.toast .close{float:right;cursor:pointer;color:var(--muted);margin-left:8px}
.toast.error{border-left:3px solid var(--danger)}
.toast.success{border-left:3px solid var(--success)}
.toast.confirm{border-left:3px solid var(--accent)}
.toast .btn-row{display:flex;gap:8px;margin-top:8px}
.toast .btn-row button{padding:4px 12px;border-radius:4px;border:1px solid var(--border);cursor:pointer;font-size:0.8rem}
.btn-yes{background:var(--accent);color:#fff;border-color:var(--accent)!important}
.btn-no{background:transparent;color:var(--muted)}
.pid{color:var(--muted);font-size:0.75rem;white-space:nowrap}
.ppid{color:rgba(108,122,138,0.5);font-size:0.65rem}
.sys-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px;padding:10px 14px}
.sys-item{text-align:center}
.sys-item .val{font-size:1.1rem;font-weight:600;color:var(--accent)}
.sys-item .label{font-size:0.7rem;color:var(--muted);margin-top:2px}
@keyframes fadeIn{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:translateY(0)}}
</style></head>
<body>
<div id="toast"><span id="toast-msg"></span><span class="close" onclick="hideToast()">&#10005;</span><div id="toast-actions"></div></div>
<nav class="navbar"><h1>&#9889; Task Monitor</h1><span class="ts" id="ts"></span></nav>
<div class="container"><div class="grid">

<div id="sys-card" class="card" style="grid-column:span 2"><div class="card-hdr"><span>&#128421; System</span></div><div class="card-body"><div class="sys-grid" id="sys-info"><div class="loading"><div class="spinner"></div></div></div></div></div>

<div class="card"><div class="card-hdr"><span>&#9881; Processes</span><span class="tag" id="proc-count">0</span></div><div class="card-body" id="proc-list"><div class="loading"><div class="spinner"></div>loading...</div></div></div>

<div class="card"><div class="card-hdr"><span>&#128268; Listening Ports</span><span class="tag" id="port-count">0</span></div><div class="card-body" id="port-list"><div class="loading"><div class="spinner"></div>loading...</div></div></div>

<div class="card" style="grid-column:span 2"><div class="card-hdr"><span>&#128268; Services</span></div><div class="card-body" id="services-list"><div class="loading"><div class="spinner"></div>loading...</div></div></div>

</div></div>
<script>
const API="/api/data";
async function fetchData(){try{
const r=await fetch(API);if(!r.ok)throw"HTTP "+r.status;const d=await r.json();render(d)
}catch(e){document.querySelectorAll('.card-body').forEach(el=>el.innerHTML='<div class="empty">&#10060; Connection error</div>')}}
function dot(s){const m={running:"#22c55e",ok:"#22c55e",error:"#ef4444",down:"#6b7280",scheduled:"#3b82f6"};const c=m[s]||"#6b7280";return'<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:'+c+';margin-right:5px"></span>'}
function st(m,t,a){const e=document.getElementById('toast');document.getElementById('toast-msg').textContent=m;document.getElementById('toast-actions').innerHTML=a||'';e.className='toast '+(t||'')+' show';if(t!=='confirm')setTimeout(()=>e.classList.remove('show'),4000)}
function ht(){document.getElementById('toast').classList.remove('show')}
async function api(u,b){return fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})}).then(r=>r.json())}
function kp(p){st('Kill PID '+p+'?','confirm','<button class="btn-yes" onclick="dk('+p+')">Yes</button><button class="btn-no" onclick="ht()">Cancel</button>')}
async function dk(p){const r=await api('/api/kill/'+p,{confirm:true});st(r.msg||r.error||'OK',r.ok?'success':'error');ht();setTimeout(fetchData,1000)}
function sa(s,a){const l={open:'Open',restart:'Restart'};st((l[a]||a)+' '+s+'?','confirm','<button class="btn-yes" onclick="ds(\\''+s+'\\',\\''+a+'\\')">Yes</button><button class="btn-no" onclick="ht()">Cancel</button>')}
async function ds(s,a){const r=await api('/api/service/'+s+'/'+a,{confirm:true});st(r.msg||r.error||'OK',r.ok?'success':'error');ht()}
function render(d){
const now=new Date();document.getElementById('ts').textContent='Updated: '+now.toLocaleString();
// System info
const sy=d.system||{};
const upt=sy.uptime?Math.floor(sy.uptime/86400)+'d '+Math.floor((sy.uptime%86400)/3600)+'h '+Math.floor((sy.uptime%3600)/60)+'m':'?';
document.getElementById('sys-info').innerHTML=
'<div class="sys-item"><div class="val">'+(sy.cpu_cores||'?')+'</div><div class="label">CPU Cores</div></div>'+
'<div class="sys-item"><div class="val">'+(sy.mem_total_gb||'?')+' GB</div><div class="label">Memory</div></div>'+
'<div class="sys-item"><div class="val">'+upt+'</div><div class="label">Uptime</div></div>'+
'<div class="sys-item"><div class="val">'+now.toLocaleDateString()+'</div><div class="label">Date</div></div>';
// Processes
const pe=document.getElementById('proc-list');const p=d.processes||[];document.getElementById('proc-count').textContent=p.length;
pe.innerHTML=p.length?p.map(x=>'<div class="item"><div class="item-row"><span><strong>'+(x.name||'?')+'</strong> <span class="ts-sm">'+(x.cmd||'').slice(0,60)+'</span></span><span><span class="ppid">&#8593;'+(x.ppid||'?')+'</span> <span class="pid">PID '+x.pid+'</span> <button class="act-btn danger" onclick="kp('+x.pid+')">kill</button></span></div><div class="row2"><span class="ts-sm">CPU '+x.cpu+'% MEM '+x.mem+'%</span></div></div>').join(''):'<div class="empty">No matching processes</div>';
// Ports
const poe=document.getElementById('port-list');const po=d.ports||[];document.getElementById('port-count').textContent=po.length;
poe.innerHTML=po.length?po.map(x=>'<div class="item item-row"><span><span class="tag" style="background:#1a3a2e;color:#22c55e">'+x.port+'</span> <strong>'+(x.name||'?')+'</strong> <span class="ts-sm">'+x.host+'</span></span><span class="pid">PID '+x.pid+' <button class="act-btn danger" onclick="kp('+x.pid+')">kill</button></span></div>').join(''):'<div class="empty">No listening ports</div>';
// Services
const se=document.getElementById('services-list');const sv=d.services||{};
const acts=['open','restart'];
se.innerHTML=Object.keys(sv).length?Object.entries(sv).map(([k,v])=>'<div class="item item-row"><span>'+dot(v)+' <strong>'+k+'</strong> <span class="ts-sm">'+v+'</span></span><span>'+acts.filter(a=>a==='open'||a==='restart').map(a=>'<button class="act-btn" onclick="sa(\\''+k+'\\',\\''+a+'\\')">'+a+'</button>').join('')+'</span></div>').join(''):'<div class="empty">No services configured. Edit <code>monitor-config.json</code> to add them.</div>';
}
fetchData();setInterval(fetchData,5000);
</script></body></html>"""


if __name__ == "__main__":
    t = Thread(target=_cache_worker, daemon=True)
    t.start()
    time.sleep(0.5)
    server = AsyncServer(("127.0.0.1", PORT), Handler)
    print(f"[Task Monitor] http://127.0.0.1:{PORT}")
    print(f"[Task Monitor] Config: {CONFIG_PATH}")
    server.serve_forever()
