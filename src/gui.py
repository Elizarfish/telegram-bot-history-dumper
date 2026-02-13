#!/usr/bin/env python3
"""Web GUI for Telegram Bot History Dumper — Flask + SSE"""

import asyncio
import json
import os
import queue
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory

app = Flask(__name__)

OUTPUT_DIR = Path(__file__).parent.parent / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Active dump jobs
jobs: dict[str, "DumpJob"] = {}


class DumpJob:
    """Runs dump_bot() in a separate thread with its own asyncio event loop."""

    def __init__(self, api_id: int, api_hash: str, bot_token: str, skip_media: bool = False):
        self.id = str(uuid.uuid4())[:8]
        self.api_id = api_id
        self.api_hash = api_hash
        self.bot_token = bot_token
        self.skip_media = skip_media
        self.q: queue.Queue = queue.Queue()
        self.started = datetime.now().isoformat()
        self.finished = False
        self.error = None
        self.result = None
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _progress_callback(self, event: str, data: dict):
        self.q.put({"event": event, "data": data, "time": time.time()})
        if event == "done":
            self.finished = True
            self.result = data
        elif event == "error":
            self.finished = True
            self.error = data.get("reason", "unknown error")

    def _run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            from bot_dumper import dump_bot
            loop.run_until_complete(
                dump_bot(
                    self.api_id, self.api_hash, self.bot_token,
                    skip_media=self.skip_media,
                    progress_callback=self._progress_callback,
                )
            )
        except Exception as e:
            self.error = str(e)
            self.finished = True
            self.q.put({"event": "error", "data": {"reason": str(e)}, "time": time.time()})
        finally:
            # Ensure the client gets a terminal event
            if not self.finished:
                self.finished = True
                self.q.put({"event": "interrupted", "data": {}, "time": time.time()})
            loop.close()


# ─── Routes ──────────────────────────────────────────────────────

@app.route("/")
def index():
    return MAIN_HTML


@app.route("/api/dump", methods=["POST"])
def start_dump():
    data = request.get_json(force=True)
    api_id = data.get("api_id")
    api_hash = data.get("api_hash", "").strip()
    bot_token = data.get("bot_token", "").strip()
    skip_media = data.get("skip_media", False)

    if not api_id or not api_hash or not bot_token:
        return jsonify({"ok": False, "error": "All fields are required"}), 400

    try:
        api_id = int(api_id)
    except (ValueError, TypeError):
        return jsonify({"ok": False, "error": "API ID must be a number"}), 400

    job = DumpJob(api_id, api_hash, bot_token, skip_media)
    jobs[job.id] = job
    job.start()
    return jsonify({"ok": True, "job_id": job.id})


@app.route("/api/progress/<job_id>")
def progress_stream(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify({"ok": False, "error": "Job not found"}), 404

    def generate():
        while True:
            try:
                msg = job.q.get(timeout=30)
                yield f"data: {json.dumps(msg, ensure_ascii=False, default=str)}\n\n"
                if msg["event"] in ("done", "error", "interrupted"):
                    break
            except queue.Empty:
                # keepalive
                yield f": keepalive\n\n"
                if job.finished:
                    break

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/api/dumps")
def list_dumps():
    """List previous dumps from output/."""
    result = []
    if OUTPUT_DIR.exists():
        for d in sorted(OUTPUT_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if d.is_dir() and d.name.startswith("bot_"):
                meta_path = d / "data" / "meta.json"
                html_files = list(d.glob("dump_*.html"))
                entry = {
                    "dir": d.name,
                    "bot_name": d.name.replace("bot_", "@"),
                    "html": html_files[0].name if html_files else None,
                    "date": datetime.fromtimestamp(d.stat().st_mtime).strftime("%d.%m.%Y %H:%M"),
                }
                if meta_path.exists():
                    try:
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                        entry["stats"] = meta.get("stats", {})
                        entry["bot_name"] = "@" + meta.get("bot", {}).get("username", d.name)
                    except Exception:
                        pass
                result.append(entry)
    return jsonify(result)


@app.route("/output/<path:filepath>")
def serve_output(filepath):
    """Serve files from output/ (HTML dumps, media)."""
    return send_from_directory(str(OUTPUT_DIR), filepath)


# ─── Inline HTML/CSS/JS ───────────────────────────────────────────

MAIN_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Telegram Bot Dumper</title>
<style>
:root {
    --bg: #0e1621;
    --surface: #17212b;
    --surface2: #1e2c3a;
    --accent: #2b5278;
    --accent-light: #3a7bd5;
    --text: #f5f5f5;
    --text-secondary: #708499;
    --border: #1e2c3a;
    --green: #4fae4e;
    --red: #e53935;
    --orange: #ff9800;
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    height: 100vh;
    overflow: hidden;
}
.layout {
    display: flex;
    height: 100vh;
}
/* ── Sidebar ── */
.sidebar {
    width: 280px;
    min-width: 280px;
    background: var(--surface);
    border-right: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    overflow: hidden;
}
.sidebar-header {
    padding: 16px;
    border-bottom: 1px solid var(--border);
    font-weight: 600;
    font-size: 15px;
    color: var(--accent-light);
}
.sidebar-header small {
    display: block;
    font-weight: 400;
    font-size: 11px;
    color: var(--text-secondary);
    margin-top: 4px;
}
.dump-list {
    flex: 1;
    overflow-y: auto;
    padding: 8px 0;
}
.dump-item {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 16px;
    cursor: pointer;
    border-bottom: 1px solid var(--border);
    transition: background .15s;
}
.dump-item:hover { background: var(--surface2); }
.dump-icon {
    width: 38px;
    height: 38px;
    border-radius: 50%;
    background: var(--accent);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 16px;
    flex-shrink: 0;
}
.dump-info { flex: 1; min-width: 0; }
.dump-name {
    font-size: 14px;
    font-weight: 500;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.dump-meta {
    font-size: 11px;
    color: var(--text-secondary);
}
/* ── Main ── */
.main {
    flex: 1;
    display: flex;
    flex-direction: column;
    overflow: hidden;
}
/* ── Form ── */
.form-panel {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 24px;
    overflow-y: auto;
}
.form-card {
    background: var(--surface);
    border-radius: 16px;
    padding: 32px;
    width: 100%;
    max-width: 480px;
}
.form-card h2 {
    font-size: 20px;
    font-weight: 600;
    margin-bottom: 4px;
}
.form-card .subtitle {
    font-size: 13px;
    color: var(--text-secondary);
    margin-bottom: 24px;
}
.field {
    margin-bottom: 16px;
}
.field label {
    display: block;
    font-size: 12px;
    color: var(--text-secondary);
    margin-bottom: 6px;
    font-weight: 500;
}
.field input[type="text"],
.field input[type="number"],
.field input[type="password"] {
    width: 100%;
    background: var(--surface2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 14px;
    color: var(--text);
    font-size: 14px;
    outline: none;
    transition: border-color .2s;
}
.field input:focus {
    border-color: var(--accent-light);
}
.field input::placeholder {
    color: var(--text-secondary);
}
.checkbox-field {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 20px;
    cursor: pointer;
    font-size: 13px;
    color: var(--text-secondary);
}
.checkbox-field input { cursor: pointer; }
.btn {
    width: 100%;
    padding: 12px;
    border: none;
    border-radius: 10px;
    font-size: 15px;
    font-weight: 600;
    cursor: pointer;
    transition: opacity .2s;
}
.btn:hover { opacity: 0.85; }
.btn-primary {
    background: var(--accent-light);
    color: #fff;
}
.btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
}
/* ── Progress ── */
.progress-panel {
    display: none;
    flex-direction: column;
    height: 100%;
}
.progress-panel.active {
    display: flex;
}
.progress-header {
    padding: 16px 24px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    gap: 12px;
    flex-shrink: 0;
}
.progress-header h3 {
    font-size: 16px;
    font-weight: 600;
}
.progress-header .status {
    font-size: 12px;
    padding: 2px 10px;
    border-radius: 8px;
    font-weight: 600;
}
.status-running { background: var(--accent); color: var(--accent-light); }
.status-done { background: #1b3a1b; color: var(--green); }
.status-error { background: #3a1b1b; color: var(--red); }
.progress-bar-wrap {
    padding: 16px 24px 0;
    flex-shrink: 0;
}
.progress-bar-outer {
    background: var(--surface2);
    border-radius: 6px;
    height: 8px;
    overflow: hidden;
}
.progress-bar-inner {
    height: 100%;
    background: var(--accent-light);
    border-radius: 6px;
    width: 0%;
    transition: width .3s;
}
.progress-text {
    font-size: 12px;
    color: var(--text-secondary);
    margin-top: 6px;
    text-align: right;
}
.log-area {
    flex: 1;
    overflow-y: auto;
    padding: 16px 24px;
    font-family: "SF Mono", "Fira Code", monospace;
    font-size: 13px;
    line-height: 1.6;
}
.log-line { color: var(--text-secondary); }
.log-line.info { color: var(--text); }
.log-line.success { color: var(--green); }
.log-line.error { color: var(--red); }
.log-line.warn { color: var(--orange); }
.progress-actions {
    padding: 16px 24px;
    border-top: 1px solid var(--border);
    flex-shrink: 0;
    display: none;
}
.progress-actions.active { display: flex; gap: 12px; }
.btn-view {
    background: var(--green);
    color: #fff;
    flex: 1;
}
.btn-new {
    background: var(--surface2);
    color: var(--text);
    flex: 1;
}
/* ── Responsive ── */
@media (max-width: 700px) {
    .sidebar { width: 64px; min-width: 64px; }
    .dump-info, .sidebar-header small { display: none; }
    .sidebar-header { font-size: 12px; padding: 10px; text-align: center; }
    .dump-item { justify-content: center; padding: 10px 0; }
    .form-card { padding: 20px; }
}
</style>
</head>
<body>
<div class="layout">
    <div class="sidebar">
        <div class="sidebar-header">
            Bot Dumper
            <small>Previous dumps</small>
        </div>
        <div class="dump-list" id="dump-list">
            <div style="padding:16px;color:var(--text-secondary);font-size:12px;text-align:center">Loading...</div>
        </div>
    </div>
    <div class="main">
        <!-- Form -->
        <div class="form-panel" id="form-panel">
            <div class="form-card">
                <h2>Telegram Bot Dumper</h2>
                <div class="subtitle">Enter bot credentials to dump message history</div>
                <div class="field">
                    <label>API ID</label>
                    <input type="number" id="api-id" placeholder="12345678">
                </div>
                <div class="field">
                    <label>API Hash</label>
                    <input type="text" id="api-hash" placeholder="0123456789abcdef...">
                </div>
                <div class="field">
                    <label>Bot Token</label>
                    <input type="password" id="bot-token" placeholder="123456:AABBccDD...">
                </div>
                <label class="checkbox-field">
                    <input type="checkbox" id="skip-media">
                    Skip media downloads
                </label>
                <button class="btn btn-primary" id="btn-start" onclick="startDump()">
                    Start dump
                </button>
                <div id="form-error" style="color:var(--red);font-size:13px;margin-top:12px;display:none"></div>
            </div>
        </div>
        <!-- Progress -->
        <div class="progress-panel" id="progress-panel">
            <div class="progress-header">
                <h3 id="prog-title">Dump</h3>
                <span class="status status-running" id="prog-status">Running</span>
            </div>
            <div class="progress-bar-wrap">
                <div class="progress-bar-outer">
                    <div class="progress-bar-inner" id="prog-bar"></div>
                </div>
                <div class="progress-text" id="prog-text"></div>
            </div>
            <div class="log-area" id="log-area"></div>
            <div class="progress-actions" id="prog-actions">
                <button class="btn btn-view" id="btn-view" onclick="viewResult()">View dump</button>
                <button class="btn btn-new" onclick="resetForm()">New dump</button>
            </div>
        </div>
    </div>
</div>
<script>
var currentJobId = null;
var resultPath = null;

function esc(s) {
    var d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
}

function startDump() {
    var apiId = document.getElementById('api-id').value.trim();
    var apiHash = document.getElementById('api-hash').value.trim();
    var botToken = document.getElementById('bot-token').value.trim();
    var skipMedia = document.getElementById('skip-media').checked;
    var errEl = document.getElementById('form-error');

    if (!apiId || !apiHash || !botToken) {
        errEl.textContent = 'All fields are required';
        errEl.style.display = 'block';
        return;
    }
    errEl.style.display = 'none';
    document.getElementById('btn-start').disabled = true;

    fetch('/api/dump', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
            api_id: parseInt(apiId),
            api_hash: apiHash,
            bot_token: botToken,
            skip_media: skipMedia
        })
    })
    .then(function(r) { return r.json(); })
    .then(function(data) {
        if (!data.ok) {
            errEl.textContent = data.error || 'Error';
            errEl.style.display = 'block';
            document.getElementById('btn-start').disabled = false;
            return;
        }
        currentJobId = data.job_id;
        showProgress();
        listenProgress(data.job_id);
    })
    .catch(function(e) {
        errEl.textContent = 'Network error:' + e.message;
        errEl.style.display = 'block';
        document.getElementById('btn-start').disabled = false;
    });
}

function showProgress() {
    document.getElementById('form-panel').style.display = 'none';
    document.getElementById('progress-panel').classList.add('active');
    document.getElementById('prog-title').textContent = 'Dump #' + currentJobId;
    document.getElementById('prog-status').textContent = 'Running';
    document.getElementById('prog-status').className = 'status status-running';
    document.getElementById('prog-bar').style.width = '0%';
    document.getElementById('prog-text').textContent = '';
    document.getElementById('log-area').innerHTML = '';
    document.getElementById('prog-actions').classList.remove('active');
    resultPath = null;
    addLog('Connecting to Telegram...', 'info');
}

function listenProgress(jobId) {
    var es = new EventSource('/api/progress/' + jobId);
    es.onmessage = function(e) {
        var msg = JSON.parse(e.data);
        handleEvent(msg);
        if (msg.event === 'done' || msg.event === 'error' || msg.event === 'interrupted') {
            es.close();
        }
    };
    es.onerror = function() {
        es.close();
        addLog('SSE connection lost', 'error');
    };
}

function handleEvent(msg) {
    var ev = msg.event;
    var d = msg.data;

    switch (ev) {
        case 'authorized':
            addLog('Authorized: @' + esc(d.bot.username) + ' (ID: ' + d.bot.id + ')', 'success');
            document.getElementById('prog-title').textContent = 'Dump @' + (d.bot.username || d.bot.id);
            break;

        case 'state':
            addLog('State: pts=' + d.pts + ' qts=' + d.qts + ' seq=' + d.seq, 'info');
            break;

        case 'error':
            addLog('Error:' + esc(d.reason || ''), 'error');
            setDone(false);
            break;

        case 'phase':
            var labels = {
                messages: 'Extracting messages...',
                extended_info: 'Fetching extended info (' + (d.users || 0) + ' users)...',
                avatars: 'Downloading avatars...',
                media: 'Downloading media:' + (d.total || 0) + ' files...'
            };
            addLog(labels[d.name] || ('Phase:' + d.name), 'info');
            break;

        case 'page':
            addLog('Page' + d.page + ': ' + d.new_msgs + ' msgs (pts' + d.pts + '/' + d.total_pts + ')', '');
            if (d.total_pts > 0) {
                setProgress(Math.min(100, Math.round(d.pts / d.total_pts * 70)));
            }
            break;

        case 'msg':
            document.getElementById('prog-text').textContent =
                d.count + ' msgs | pts' + d.pts + '/' + d.total_pts;
            if (d.total_pts > 0) {
                setProgress(Math.min(100, Math.round(d.pts / d.total_pts * 70)));
            }
            break;

        case 'media_dl':
            document.getElementById('prog-text').textContent =
                'Media:' + d.current + '/' + d.total + ' (' + d.ok + ' ok, ' + d.errors + ' errors)';
            if (d.total > 0) {
                setProgress(70 + Math.round(d.current / d.total * 25));
            }
            break;

        case 'done':
            addLog('Done!' + d.messages + ' msgs +' + d.service +
                   ' service |' + d.users + ' users,' + d.chats + ' chats', 'success');
            addLog('Media:' + d.media + ' | Avatars:' + d.avatars, 'success');
            if (d.html_path) {
                var parts = d.html_path.replace(/\\/g, '/').split('/');
                var outIdx = parts.indexOf('output');
                if (outIdx >= 0) {
                    resultPath = '/output/' + parts.slice(outIdx + 1).join('/');
                }
            }
            setDone(true);
            setProgress(100);
            loadDumps();
            break;

        case 'interrupted':
            addLog('Dump interrupted', 'warn');
            setDone(false);
            break;
    }
}

function addLog(text, cls) {
    var area = document.getElementById('log-area');
    var div = document.createElement('div');
    div.className = 'log-line' + (cls ? ' ' + cls : '');
    div.textContent = new Date().toLocaleTimeString() + '  ' + text;
    area.appendChild(div);
    area.scrollTop = area.scrollHeight;
}

function setProgress(pct) {
    document.getElementById('prog-bar').style.width = pct + '%';
}

function setDone(success) {
    var st = document.getElementById('prog-status');
    if (success) {
        st.textContent = 'Done';
        st.className = 'status status-done';
    } else {
        st.textContent = 'Error';
        st.className = 'status status-error';
    }
    document.getElementById('prog-actions').classList.add('active');
    if (!resultPath) {
        document.getElementById('btn-view').style.display = 'none';
    } else {
        document.getElementById('btn-view').style.display = '';
    }
}

function viewResult() {
    if (resultPath) window.open(resultPath, '_blank');
}

function resetForm() {
    document.getElementById('progress-panel').classList.remove('active');
    document.getElementById('form-panel').style.display = '';
    document.getElementById('btn-start').disabled = false;
    currentJobId = null;
}

// ── Sidebar: dump list ──

function loadDumps() {
    fetch('/api/dumps')
    .then(function(r) { return r.json(); })
    .then(function(dumps) {
        var list = document.getElementById('dump-list');
        if (!dumps.length) {
            list.innerHTML = '<div style="padding:16px;color:var(--text-secondary);font-size:12px;text-align:center">No dumps yet</div>';
            return;
        }
        list.innerHTML = '';
        dumps.forEach(function(d) {
            var stats = d.stats || {};
            var msgs = String(stats.messages || '?');
            var users = String(stats.users || '?');
            var item = document.createElement('div');
            item.className = 'dump-item';
            if (d.html) {
                item.addEventListener('click', function() {
                    window.open('/output/' + encodeURIComponent(d.dir) + '/' + encodeURIComponent(d.html), '_blank');
                });
            }
            item.innerHTML = '<div class="dump-icon">B</div>' +
                '<div class="dump-info">' +
                '<div class="dump-name">' + esc(d.bot_name) + '</div>' +
                '<div class="dump-meta">' + esc(d.date) + ' &middot; ' + esc(msgs) + ' msgs, ' + esc(users) + ' users</div>' +
                '</div>';
            list.appendChild(item);
        });
    })
    .catch(function() {
        document.getElementById('dump-list').innerHTML =
            '<div style="padding:16px;color:var(--red);font-size:12px;text-align:center">Failed to load</div>';
    });
}

// Load dump list on startup
loadDumps();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    # Add src/ to path so bot_dumper can be imported
    import sys
    sys.path.insert(0, str(Path(__file__).parent))

    print("=" * 50)
    print("  Telegram Bot Dumper — Web GUI")
    print("  http://127.0.0.1:5000")
    print("=" * 50)
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
