#!/usr/bin/env python3
"""Telegram Bot History Dumper v7 — lazy-load architecture"""

import asyncio, argparse, json, sys, signal, mimetypes, html, re
import aiohttp
from datetime import datetime, timezone
from pathlib import Path

try:
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    from telethon.tl.functions.updates import GetDifferenceRequest, GetStateRequest
    from telethon.tl.types.updates import DifferenceTooLong, DifferenceSlice, Difference, DifferenceEmpty
    from telethon.tl.types import (
        MessageService, MessageMediaPhoto, MessageMediaDocument,
        MessageMediaContact, MessageMediaGeo, MessageMediaVenue,
        MessageMediaWebPage, MessageMediaPoll, MessageMediaDice,
        MessageActionChatCreate, MessageActionChatAddUser,
        MessageActionChatDeleteUser, MessageActionChatEditTitle,
        DocumentAttributeFilename, DocumentAttributeAudio,
        DocumentAttributeVideo, DocumentAttributeSticker,
        DocumentAttributeAnimated,
    )
    from telethon.errors import FloodWaitError
except ImportError:
    print("pip install telethon aiohttp")
    sys.exit(1)

BOT_API = "https://api.telegram.org/bot{token}/{method}"
BOT_FILE = "https://api.telegram.org/file/bot{token}/{path}"

MIME_EXT = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif",
    "image/webp": ".webp", "video/mp4": ".mp4", "video/quicktime": ".mov",
    "audio/ogg": ".ogg", "audio/mpeg": ".mp3", "audio/mp4": ".m4a",
    "application/pdf": ".pdf", "application/zip": ".zip",
    "image/svg+xml": ".svg", "video/webm": ".webm",
}


def esc(text: str) -> str:
    return html.escape(str(text or ""), quote=True)


def esc_js(text: str) -> str:
    s = str(text or "")
    s = s.replace("\\", "\\\\")
    s = s.replace('"', '\\"')
    s = s.replace("'", "\\'")
    s = s.replace("`", "\\`")
    s = s.replace("\n", "\\n")
    s = s.replace("\r", "\\r")
    s = s.replace("</", "<\\/")
    s = s.replace("${", "\\${")
    return s


def esc_attr(text: str) -> str:
    return html.escape(str(text or ""), quote=True)


async def bot_api_call(token: str, method: str, params: dict = None) -> dict | None:
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(
                BOT_API.format(token=token, method=method),
                json=params or {},
                timeout=aiohttp.ClientTimeout(total=15),
            ) as r:
                data = await r.json()
                return data.get("result") if data.get("ok") else None
    except Exception:
        return None


async def bot_api_download(token: str, file_id: str, dest: Path) -> Path | None:
    try:
        info = await bot_api_call(token, "getFile", {"file_id": file_id})
        if not info or not info.get("file_path"):
            return None
        async with aiohttp.ClientSession() as s:
            async with s.get(
                BOT_FILE.format(token=token, path=info["file_path"]),
                timeout=aiohttp.ClientTimeout(total=120),
            ) as r:
                if r.status == 200:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(await r.read())
                    return dest
    except Exception:
        return None


def guess_ext(mime: str, attrs: list = None) -> str:
    for a in (attrs or []):
        if isinstance(a, DocumentAttributeSticker): return ".webp"
        if isinstance(a, DocumentAttributeAnimated): return ".tgs"
        if isinstance(a, DocumentAttributeAudio) and a.voice: return ".ogg"
        if isinstance(a, DocumentAttributeVideo) and getattr(a, "round_message", False): return ".mp4"
    return MIME_EXT.get(mime, mimetypes.guess_extension(mime or "") or ".bin")


def media_subtype(attrs: list) -> str:
    for a in (attrs or []):
        if isinstance(a, DocumentAttributeSticker): return "sticker"
        if isinstance(a, DocumentAttributeAnimated): return "animated_sticker"
        if isinstance(a, DocumentAttributeAudio): return "voice" if a.voice else "audio"
        if isinstance(a, DocumentAttributeVideo): return "video_note" if getattr(a, "round_message", False) else "video"
    return "document"


def sanitize_path(path: str) -> str:
    s = str(path or "")
    s = re.sub(r'["\'\\\x00-\x1f]', '', s)
    if not re.match(r'^[\w./_-]+$', s):
        return ''
    return s


HTML_CSS = """:root{--bg:#0e1621;--surface:#17212b;--surface2:#1e2c3a;--accent:#2b5278;--accent-light:#3a7bd5;--sent-bg:#2b5278;--recv-bg:#182533;--text:#f5f5f5;--text-secondary:#708499;--border:#1e2c3a;--green:#4fae4e;--red:#e53935;--orange:#ff9800;--purple:#7c4dff;--sidebar-w:300px}*{margin:0;padding:0;box-sizing:border-box}body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--text);height:100vh;overflow:hidden}.app{display:flex;height:100vh}.sidebar{width:var(--sidebar-w);min-width:var(--sidebar-w);background:var(--surface);border-right:1px solid var(--border);display:flex;flex-direction:column;height:100vh;overflow:hidden}.sidebar-header{padding:14px 16px;border-bottom:1px solid var(--border);font-size:14px;font-weight:600;flex-shrink:0}.sidebar-header .bot-name{color:var(--accent-light)}.sidebar-header .bot-meta{font-size:11px;color:var(--text-secondary);font-weight:400;margin-top:2px}.sidebar-search{padding:8px 12px;flex-shrink:0}.sidebar-search input{width:100%;background:var(--surface2);border:none;border-radius:8px;padding:8px 12px;color:var(--text);font-size:13px;outline:none}.sidebar-search input::placeholder{color:var(--text-secondary)}.tab-list{flex:1;overflow-y:auto}.tab-item{display:flex;align-items:center;gap:12px;padding:10px 16px;cursor:pointer;border-bottom:1px solid var(--border);transition:background .15s}.tab-item:hover{background:var(--surface2)}.tab-item.active{background:var(--accent)}.tab-avatar{width:42px;height:42px;border-radius:50%;background:var(--accent-light);display:flex;align-items:center;justify-content:center;font-weight:700;font-size:16px;flex-shrink:0;color:#fff}.tab-avatar img{width:42px;height:42px;border-radius:50%;object-fit:cover}.tab-info{flex:1;min-width:0}.tab-name{font-size:14px;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.tab-preview{font-size:12px;color:var(--text-secondary);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.tab-badge{background:var(--accent-light);color:#fff;font-size:11px;padding:1px 7px;border-radius:10px;font-weight:600;flex-shrink:0}.tab-time{font-size:11px;color:var(--text-secondary);flex-shrink:0}.tab-right{display:flex;flex-direction:column;align-items:flex-end;gap:4px;flex-shrink:0}.main{flex:1;display:flex;flex-direction:column;overflow:hidden}.chat-panel{display:none;flex-direction:column;height:100%}.chat-panel.active{display:flex}.chat-top{padding:12px 20px;background:var(--surface);border-bottom:1px solid var(--border);display:flex;align-items:center;gap:12px;flex-shrink:0}.chat-top-avatar{width:38px;height:38px;border-radius:50%;background:var(--green);display:flex;align-items:center;justify-content:center;font-weight:700;font-size:15px;flex-shrink:0}.chat-top-avatar img{width:38px;height:38px;border-radius:50%;object-fit:cover}.chat-top-name{font-size:15px;font-weight:600}.chat-top-meta{font-size:12px;color:var(--text-secondary)}.messages-area{flex:1;overflow-y:auto;padding:16px 20px}.msg-loading{text-align:center;padding:40px;color:var(--text-secondary)}.message{display:flex;margin-bottom:6px}.message.received{justify-content:flex-start}.message.sent{justify-content:flex-end}.bubble{max-width:75%;border-radius:12px;padding:8px 12px;word-wrap:break-word}.received .bubble{background:var(--recv-bg);border-bottom-left-radius:4px}.sent .bubble{background:var(--sent-bg);border-bottom-right-radius:4px}.sender{font-size:12px;font-weight:600;color:var(--accent-light);margin-bottom:2px}.username{font-size:11px;font-weight:400;color:var(--text-secondary)}.text{font-size:14px;line-height:1.45}.time{font-size:11px;color:var(--text-secondary);margin-top:4px;text-align:right}.media-badge{display:inline-block;background:var(--accent);color:var(--text);font-size:11px;padding:2px 8px;border-radius:6px;margin-bottom:4px}.media-detail{font-size:12px;color:var(--text-secondary);margin:2px 0}.media-preview{margin:6px 0}.media-preview img{max-width:100%;max-height:300px;border-radius:8px;cursor:pointer}.media-preview.sticker img{max-width:150px;max-height:150px;background:transparent}.media-preview video{max-width:100%;max-height:300px;border-radius:8px}.media-audio{margin:4px 0}.media-audio audio{width:100%;max-width:300px;height:32px}.audio-label{font-size:11px;color:var(--text-secondary)}.media-file{margin:4px 0}.media-file a{color:var(--accent-light);text-decoration:none;font-size:13px}.media-file a:hover{text-decoration:underline}.file-size{font-size:11px;color:var(--text-secondary)}.reply{font-size:12px;color:var(--accent-light);border-left:2px solid var(--accent-light);padding-left:8px;margin-bottom:4px}.forward{font-size:12px;color:var(--green);border-left:2px solid var(--green);padding-left:8px;margin-bottom:4px}.edited{font-size:11px;color:var(--text-secondary)}.svc-msg{font-size:12px;color:var(--text-secondary);text-align:center;padding:4px 0;border-bottom:1px solid var(--border)}.svc-msg:last-child{border-bottom:none}.svc-time{font-size:11px}.svc-action{color:var(--orange);font-weight:600}.overview-panel{padding:24px;overflow-y:auto;height:100%}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:12px;margin-bottom:24px}.stat-card{background:var(--surface);border-radius:12px;padding:16px;text-align:center}.stat-card .value{font-size:28px;font-weight:700;color:var(--accent-light)}.stat-card .label{font-size:11px;color:var(--text-secondary);margin-top:4px;text-transform:uppercase;letter-spacing:.5px}.section-title{font-size:13px;font-weight:600;color:var(--text-secondary);text-transform:uppercase;letter-spacing:1px;margin:20px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--border)}.user-card{display:flex;align-items:flex-start;gap:12px;background:var(--surface);border-radius:10px;padding:12px 16px;margin-bottom:8px}.user-card .user-avatar{width:40px;height:40px;border-radius:50%;background:var(--accent);display:flex;align-items:center;justify-content:center;font-weight:600;font-size:16px;flex-shrink:0}.user-card .user-avatar-img{width:40px;height:40px;border-radius:50%;object-fit:cover;flex-shrink:0}.user-name{font-size:14px;font-weight:500}.user-meta{font-size:12px;color:var(--text-secondary)}.user-bio{font-size:12px;color:var(--text-secondary);margin-top:4px;font-style:italic}.user-phone{font-size:12px;color:var(--orange);margin-top:2px}.bot-badge{background:var(--accent-light);color:#fff;font-size:10px;padding:1px 6px;border-radius:4px;font-weight:600;vertical-align:middle}.premium-badge{background:var(--purple);color:#fff;font-size:10px;padding:1px 6px;border-radius:4px;font-weight:600;vertical-align:middle}.type-badge{background:var(--surface2);color:var(--text-secondary);font-size:10px;padding:1px 6px;border-radius:4px;font-weight:500;vertical-align:middle}.interrupted{background:var(--surface);border:1px solid var(--orange);border-radius:10px;padding:16px;margin:16px 0;text-align:center;color:var(--orange)}@media(max-width:700px){.sidebar{width:72px;min-width:72px}.tab-info,.tab-right,.sidebar-search,.sidebar-header .bot-meta{display:none}.sidebar-header{padding:10px;text-align:center;font-size:12px}.tab-item{justify-content:center;padding:10px 0}}"""

HTML_JS = r"""
var E=function(s){var d=document.createElement('div');d.textContent=s;return d.innerHTML};
var chatRendered={};
var botUsers={};
var chatData=window.chatData||{};

function switchTab(id){
  document.querySelectorAll('.tab-item').forEach(function(t){t.classList.remove('active')});
  document.querySelectorAll('.chat-panel').forEach(function(p){p.classList.remove('active')});
  var tab=document.querySelector('.tab-item[data-chat="'+id+'"]');
  if(tab)tab.classList.add('active');
  if(id==='overview'){
    document.getElementById('chat-overview').classList.add('active');
    return;
  }
  var panel=document.getElementById('chat-'+id);
  if(!panel)return;
  panel.classList.add('active');
  var area=panel.querySelector('.messages-area');
  if(!area)return;
  if(chatRendered[id]){area.scrollTop=area.scrollHeight;return}
  var msgs=chatData[id];
  if(!msgs){area.innerHTML='<div class="msg-loading">No data</div>';return}
  chatRendered[id]=true;
  area.innerHTML='';
  msgs.forEach(function(m){
    if(m.service){
      area.insertAdjacentHTML('beforeend',
        '<div class="svc-msg"><span class="svc-time">'+E(m.date_fmt)+'</span> '+
        '<span class="svc-action">'+E(m.action)+'</span> '+E(m.details)+'</div>');
      return;
    }
    var isBot=(botUsers[m.sender_id]||{}).is_bot;
    var cls=isBot?'sent':'received';
    var h='';
    if(m.reply_to)h+='<div class="reply">\u21a9 Reply to #'+m.reply_to+'</div>';
    if(m.forward)h+='<div class="forward">\u2197 Forwarded from '+E(m.forward.from_name||'?')+'</div>';
    h+=renderMedia(m);
    var txt=(m.text||'').split('\n').map(E).join('<br>');
    var ed=m.edit_date?' <span class="edited">(edited)</span>':'';
    var uname=m.sender_username?' <span class="username">@'+E(m.sender_username)+'</span>':'';
    area.insertAdjacentHTML('beforeend',
      '<div class="message '+cls+'"><div class="bubble">'+
      '<div class="sender">'+E(m.sender_name)+uname+'</div>'+
      h+'<div class="text">'+(txt||'<em>\u2014</em>')+ed+'</div>'+
      '<div class="time">'+E(m.date_fmt)+' \u00b7 #'+m.id+'</div>'+
      '</div></div>');
  });
  area.scrollTop=area.scrollHeight;
}

function renderMedia(m){
  if(!m.media)return '';
  var mi=m.media_info||{};
  var loc=mi.local_file||'';
  var mt=mi.type||'';
  var p='';
  if(loc&&mt==='photo')p='<div class="media-preview"><img src="'+E(loc)+'" alt="photo" loading="lazy"></div>';
  else if(loc&&mt==='sticker')p='<div class="media-preview sticker"><img src="'+E(loc)+'" alt="sticker" loading="lazy"></div>';
  else if(loc&&(mt==='video'||mt==='video_note'))p='<div class="media-preview"><video controls preload="metadata"><source src="'+E(loc)+'"></video></div>';
  else if(loc&&(mt==='voice'||mt==='audio')){
    var lb=mi.performer&&mi.audio_title?mi.performer+' \u2014 '+mi.audio_title:(mi.audio_title||mi.performer||'Audio');
    var dur=mi.duration?(Math.floor(mi.duration/60)+':'+(mi.duration%60<10?'0':'')+mi.duration%60):'';
    p='<div class="media-audio"><audio controls preload="metadata"><source src="'+E(loc)+'"></audio><div class="audio-label">'+E(lb)+' '+dur+'</div></div>';
  }else if(loc){
    var fn=mi.filename||loc.split('/').pop();
    var sz=Math.round((mi.size||0)/1024);
    p='<div class="media-file"><a href="'+E(loc)+'" target="_blank">\ud83d\udcce '+E(fn)+'</a> <span class="file-size">('+sz+'KB)</span></div>';
  }else{
    p='<span class="media-badge">'+E(m.media)+'</span>';
  }
  if(!loc&&mi.filename)p+='<div class="media-detail">\ud83d\udcce '+E(mi.filename)+' ('+E(mi.mime||'')+', '+Math.round((mi.size||0)/1024)+'KB)</div>';
  if(mi.phone)p+='<div class="media-detail">\ud83d\udcde '+E(mi.first_name||'')+' '+E(mi.last_name||'')+' '+E(mi.phone)+'</div>';
  if(mi.lat)p+='<div class="media-detail">\ud83d\udccd '+E(String(mi.lat))+', '+E(String(mi.long))+'</div>';
  if(mi.url)p+='<div class="media-detail">\ud83d\udd17 '+E(mi.url)+'</div>';
  if(mi.emoji&&mt==='sticker')p+='<div class="media-detail">'+E(mi.emoji)+'</div>';
  if(mt==='poll'){
    p+='<div class="media-detail">\ud83d\udcca '+E(mi.question||'')+'</div>';
    (mi.answers||[]).forEach(function(a){p+='<div class="media-detail">  \u2022 '+E(a)+'</div>'});
  }
  if(mt==='dice')p+='<div class="media-detail">'+E(mi.emoji||'')+' = '+E(String(mi.value||''))+'</div>';
  if(mi.download_error)p+='<div class="media-detail" style="color:var(--red)">\u26a0 Load error: '+E(mi.download_error)+'</div>';
  return p;
}

function filterTabs(){
  var q=document.getElementById('tab-search').value.toLowerCase();
  document.querySelectorAll('.tab-item').forEach(function(t){
    t.style.display=(t.getAttribute('data-name')||'').toLowerCase().includes(q)?'':'none';
  });
}
"""


class ChatDataWriter:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.chat_messages = {}
        self.chat_ids_order = []
        self.chat_meta = {}
        self.msg_count = 0
        self.svc_count = 0
        self.media_count = 0
        self.avatar_count = 0

    def add_message(self, msg_data: dict):
        cid = msg_data["chat_id"]
        if cid not in self.chat_messages:
            self.chat_messages[cid] = []
            self.chat_ids_order.append(cid)
            self.chat_meta[cid] = {
                "name": msg_data["chat_name"],
                "type": msg_data.get("chat_type", "private"),
                "last_text": "",
                "last_time": "",
                "count": 0,
            }
        self.chat_messages[cid].append(msg_data)
        self.msg_count += 1
        self.chat_meta[cid]["count"] += 1
        preview = (msg_data.get("text") or "")[:50]
        if msg_data.get("media") and not preview:
            preview = f'[{msg_data["media"]}]'
        if preview:
            self.chat_meta[cid]["last_text"] = preview
        self.chat_meta[cid]["last_time"] = msg_data.get("date_fmt", "")

    def add_service_message(self, sm: dict):
        cid = sm["chat_id"]
        if cid not in self.chat_messages:
            self.chat_messages[cid] = []
            self.chat_ids_order.append(cid)
            self.chat_meta[cid] = {
                "name": sm.get("chat_name", str(cid)),
                "type": sm.get("chat_type", "group"),
                "last_text": "",
                "last_time": "",
                "count": 0,
            }
        sm_copy = dict(sm)
        sm_copy["service"] = True
        self.chat_messages[cid].append(sm_copy)
        self.svc_count += 1

    def flush_chat_files(self):
        for cid, msgs in self.chat_messages.items():
            out = self.data_dir / f"chat_{cid}.json"
            out.write_text(json.dumps(msgs, ensure_ascii=False, default=str), encoding="utf-8")

    def write_meta(self, users: dict, chats: dict, bot_info: dict, total_pts: int, interrupted: bool = False):
        meta = {
            "bot": bot_info,
            "total_pts": total_pts,
            "interrupted": interrupted,
            "dump_date": datetime.now().isoformat(),
            "stats": {
                "messages": self.msg_count,
                "service": self.svc_count,
                "users": len(users),
                "chats_count": len(self.chat_ids_order),
                "media": self.media_count,
                "avatars": self.avatar_count,
            },
            "users": users,
            "chats": chats,
            "chat_order": self.chat_ids_order,
            "chat_meta": {str(k): v for k, v in self.chat_meta.items()},
        }
        (self.data_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, default=str), encoding="utf-8"
        )

    def write_html(self, html_path: Path, bot_info: dict, users: dict, chats: dict, interrupted: bool = False):
        now = datetime.now().strftime("%d.%m.%Y %H:%M")
        csp = (
            "default-src 'none'; "
            "style-src 'unsafe-inline'; "
            "script-src 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "media-src 'self' data: blob:; "
            "font-src 'self'"
        )

        tabs_data = [{"id": "overview", "name": "Overview", "preview": "Statistics & users", "count": "", "time": "", "avatar": "", "letter": "\U0001f4ca"}]
        for cid in self.chat_ids_order:
            cm = self.chat_meta.get(cid, {})
            cnt = cm.get("count", 0)
            t = cm.get("last_time", "")
            short_time = t.split(" ")[-1][:5] if " " in t else t[:5]
            u = users.get(cid)
            c = chats.get(cid)
            if u:
                name = u.get("first_name", str(cid))
                if u.get("last_name"):
                    name += " " + u["last_name"]
                uname = u.get("username", "")
                avatar = sanitize_path(u.get("avatar_file", ""))
                letter = (u.get("first_name") or "?")[0].upper()
            elif c:
                name = c.get("title", str(cid))
                uname = c.get("username", "")
                avatar = ""
                letter = (c.get("title") or "?")[0].upper()
            else:
                name = str(cid)
                uname = ""
                avatar = ""
                letter = "?"
            tabs_data.append({
                "id": str(cid), "name": name, "username": uname,
                "preview": cm.get("last_text", ""), "count": str(cnt),
                "time": short_time, "avatar": avatar, "letter": letter,
                "chat_type": cm.get("type", "private"),
            })

        tabs_json = json.dumps(tabs_data, ensure_ascii=False).replace("</", "<\\/")

        overview_html = self._build_overview_html(users, chats, interrupted)
        users_json = json.dumps(
            {str(k): {"is_bot": v.get("is_bot", False)} for k, v in users.items()},
            ensure_ascii=False,
        ).replace("</", "<\\/")

        chat_data_chunks = []
        for cid, msgs in self.chat_messages.items():
            chunk_json = json.dumps(msgs, ensure_ascii=False, default=str).replace("</", "<\\/")
            chat_data_chunks.append(f'chatData["{int(cid)}"]={chunk_json};\n')
        chat_data_js = "".join(chat_data_chunks)

        with open(html_path, "w", encoding="utf-8") as f:
            f.write(
                f'<!DOCTYPE html>\n<html lang="en">\n<head>\n'
                f'<meta charset="utf-8">\n'
                f'<meta http-equiv="Content-Security-Policy" content="{csp}">\n'
                f'<meta name="viewport" content="width=device-width,initial-scale=1">\n'
                f'<title>Dump @{esc(bot_info["username"])}</title>\n'
                f'<style>{HTML_CSS}</style>\n'
                f'</head>\n<body>\n<div class="app">\n'
                f'<div class="sidebar">\n'
                f'<div class="sidebar-header">\n'
                f'<div class="bot-name">@{esc(bot_info["username"])}</div>\n'
                f'<div class="bot-meta">{esc(bot_info["name"])} · ID: {bot_info["id"]} · {now}</div>\n'
                f'</div>\n'
                f'<div class="sidebar-search"><input type="text" id="tab-search" placeholder="Search..." oninput="filterTabs()"></div>\n'
                f'<div class="tab-list" id="tab-list"></div>\n'
                f'</div>\n'
                f'<div class="main">\n'
                f'<div class="chat-panel active" id="chat-overview">\n'
                f'<div class="overview-panel" id="overview-content">\n'
                f'<div class="stats" id="stats"></div>\n'
                f'{overview_html}'
                f'</div></div>\n'
                f'</div>\n</div>\n'
                f'<script>window.chatData={{}};</script>\n'
                f'<script>\n{chat_data_js}</script>\n'
                f'<script>\n{HTML_JS}\n'
                f'chatData=window.chatData;\n'
                f'botUsers={users_json};\n'
                f'(function(){{\n'
                f'var tabs={tabs_json};\n'
                f'var stats=document.getElementById("stats");\n'
                f'stats.innerHTML='
                f'"<div class=\\"stat-card\\"><div class=\\"value\\">{self.msg_count}</div><div class=\\"label\\">Messages</div></div>"+'
                f'"<div class=\\"stat-card\\"><div class=\\"value\\">{self.svc_count}</div><div class=\\"label\\">Service</div></div>"+'
                f'"<div class=\\"stat-card\\"><div class=\\"value\\">{len(users)}</div><div class=\\"label\\">Users</div></div>"+'
                f'"<div class=\\"stat-card\\"><div class=\\"value\\">{len(self.chat_ids_order)}</div><div class=\\"label\\">Chats</div></div>"+'
                f'"<div class=\\"stat-card\\"><div class=\\"value\\">{self.media_count}</div><div class=\\"label\\">Files</div></div>"+'
                f'"<div class=\\"stat-card\\"><div class=\\"value\\">{self.avatar_count}</div><div class=\\"label\\">Avatars</div></div>";\n'
                f'var list=document.getElementById("tab-list");\n'
                f'var main=document.querySelector(".main");\n'
                f'tabs.forEach(function(t){{\n'
                f'var d=document.createElement("div");\n'
                f'd.className="tab-item";\n'
                f'd.setAttribute("data-chat",t.id);\n'
                f'd.setAttribute("data-name",t.name);\n'
                f'd.onclick=function(){{switchTab(t.id)}};\n'
                f'var av=t.avatar?\'<div class="tab-avatar"><img src="\'+E(t.avatar)+\'"></div>\':\'<div class="tab-avatar">\'+E(t.letter)+\'</div>\';\n'
                f'var bg=t.count?\'<div class="tab-badge">\'+E(t.count)+\'</div>\':"";\n'
                f'var un=t.username?\' <span class="username">@\'+E(t.username)+\'</span>\':"";\n'
                f'd.innerHTML=av+\'<div class="tab-info"><div class="tab-name">\'+E(t.name)+un+\'</div><div class="tab-preview">\'+E(t.preview)+\'</div></div><div class="tab-right"><div class="tab-time">\'+E(t.time)+\'</div>\'+bg+\'</div>\';\n'
                f'list.appendChild(d);\n'
                f'if(t.id!=="overview"){{\n'
                f'var typeLabel={{private:"Private chat",group:"Group",channel:"Channel"}}[t.chat_type||"private"]||t.chat_type||"";\n'
                f'var topAv=t.avatar?\'<div class="chat-top-avatar"><img src="\'+E(t.avatar)+\'"></div>\':\'<div class="chat-top-avatar">\'+E(t.letter)+\'</div>\';\n'
                f'var unH=t.username?\' <span class="username">@\'+E(t.username)+\'</span>\':"";\n'
                f'var p=document.createElement("div");\n'
                f'p.className="chat-panel";\n'
                f'p.id="chat-"+t.id;\n'
                f'p.innerHTML=\'<div class="chat-top">\'+topAv+\'<div><div class="chat-top-name">\'+E(t.name)+unH+\'</div><div class="chat-top-meta">\'+E(typeLabel)+\' \\u00b7 ID: \'+t.id+\'</div></div></div><div class="messages-area"><div class="msg-loading">Click to load</div></div>\';\n'
                f'main.appendChild(p);\n'
                f'}}\n'
                f'}});\n'
                f'switchTab("overview");\n'
                f'}})();\n'
                f'</script>\n</body>\n</html>'
            )

    def _build_overview_html(self, users: dict, chats: dict, interrupted: bool) -> str:
        parts = []
        if interrupted:
            parts.append('<div class="interrupted">⚠ Dump interrupted. All collected data is shown.</div>')
        if users:
            parts.append('<div class="section-title">Users</div>')
            for u in users.values():
                uname = esc(u.get("first_name", ""))
                if u.get("last_name"):
                    uname += " " + esc(u["last_name"])
                tag = "@" + esc(u["username"]) if u.get("username") else "no username"
                bot_tag = ' <span class="bot-badge">BOT</span>' if u.get("is_bot") else ""
                prem_tag = ' <span class="premium-badge">PREMIUM</span>' if u.get("premium") else ""
                bio = f'<div class="user-bio">{esc(u.get("bio",""))}</div>' if u.get("bio") else ""
                phone = f'<div class="user-phone">📞 {esc(u.get("phone",""))}</div>' if u.get("phone") else ""
                photos = f" · 📷 {u['profile_photos_count']}" if u.get("profile_photos_count") else ""
                bday = ""
                if u.get("birthdate"):
                    bd = u["birthdate"]
                    bday = f' · 🎂 {bd.get("day","")}.{bd.get("month","")}'
                    if bd.get("year"):
                        bday += f'.{bd["year"]}'
                av_file = sanitize_path(u.get("avatar_file", ""))
                if av_file:
                    av_html = f'<img src="{esc_attr(av_file)}" class="user-avatar-img">'
                else:
                    lt = esc((u.get("first_name") or "?")[0].upper())
                    av_html = f'<div class="user-avatar">{lt}</div>'
                parts.append(
                    f'<div class="user-card">{av_html}<div>'
                    f'<div class="user-name">{uname}{bot_tag}{prem_tag}</div>'
                    f'<div class="user-meta">{tag} · ID: {u["id"]}{photos}{bday}</div>'
                    f'{bio}{phone}</div></div>'
                )
        if chats:
            parts.append('<div class="section-title">Chats / Groups</div>')
            for c in chats.values():
                desc = f'<div class="user-bio">{esc(c.get("description",""))}</div>' if c.get("description") else ""
                invite = f'<div class="user-phone">🔗 {esc(c.get("invite_link",""))}</div>' if c.get("invite_link") else ""
                members = f' · {c["participants_count"]} members' if c.get("participants_count") else ""
                lt = esc((c.get("title", "?") or "?")[0].upper())
                cuname = f' <span class="username">@{esc(c["username"])}</span>' if c.get("username") else ""
                parts.append(
                    f'<div class="user-card">'
                    f'<div class="user-avatar" style="background:var(--green)">{lt}</div><div>'
                    f'<div class="user-name">{esc(c.get("title",""))}{cuname} <span class="type-badge">{esc(c.get("type",""))}</span></div>'
                    f'<div class="user-meta">ID: {c["id"]}{members}</div>'
                    f'{desc}{invite}</div></div>'
                )
        return "\n".join(parts)


async def dump_bot(api_id: int, api_hash: str, bot_token: str,
                   skip_media: bool = False, fmt: str = "html", output_name: str = None,
                   progress_callback=None):
    def _progress(event: str, **kwargs):
        if progress_callback:
            progress_callback(event, kwargs)

    client = TelegramClient(StringSession(), api_id, api_hash)
    await client.start(bot_token=bot_token)

    me = await client.get_me()
    bot_info = {"id": me.id, "name": me.first_name or "", "username": me.username or ""}
    print(f"✓ Authorized: @{bot_info['username']} (ID: {bot_info['id']})")
    _progress("authorized", bot=bot_info)

    state = await client(GetStateRequest())
    print(f"✓ State: pts={state.pts}, qts={state.qts}, seq={state.seq}")
    _progress("state", pts=state.pts, qts=state.qts, seq=state.seq)

    if state.pts <= 1:
        print("✗ Bot has no message history")
        _progress("error", reason="no_history")
        await client.disconnect()
        return

    out_base = Path(__file__).parent.parent / "output"
    bot_dir = out_base / f"bot_{bot_info['username'] or bot_info['id']}"
    data_dir = bot_dir / "data"
    media_dir = bot_dir / "media"
    avatars_dir = bot_dir / "avatars"
    bot_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    if not skip_media:
        media_dir.mkdir(parents=True, exist_ok=True)
        avatars_dir.mkdir(parents=True, exist_ok=True)

    target_pts = state.pts
    users = {}
    chats = {}
    writer = ChatDataWriter(data_dir)

    html_path = bot_dir / (output_name or f"dump_{bot_info['username'] or bot_info['id']}.html")

    # Signal handler only in main thread (not from GUI thread)
    if not progress_callback:
        def on_interrupt(sig, frame):
            sys.stdout.write("\n")
            print(f"⚠ Interrupted! Saving data ({writer.msg_count} messages)...")
            writer.flush_chat_files()
            writer.write_meta(users, chats, bot_info, target_pts, interrupted=True)
            writer.write_html(html_path, bot_info, users, chats, interrupted=True)
            print(f"✓ Saved: {html_path}")
            sys.exit(0)
        signal.signal(signal.SIGINT, on_interrupt)
        signal.signal(signal.SIGTERM, on_interrupt)

    json_data = {
        "bot": bot_info, "users": {}, "chats": {},
        "messages": [], "service_messages": [],
        "media_files": [], "avatars": [],
        "dump_date": datetime.now().isoformat(), "total_pts": target_pts,
    }

    def _update_users_chats(diff_obj):
        for u in getattr(diff_obj, "users", []):
            if u.id not in users:
                users[u.id] = {
                    "id": u.id,
                    "first_name": getattr(u, "first_name", "") or "",
                    "last_name": getattr(u, "last_name", "") or "",
                    "username": getattr(u, "username", "") or "",
                    "phone": getattr(u, "phone", "") or "",
                    "is_bot": getattr(u, "bot", False),
                    "lang_code": getattr(u, "lang_code", "") or "",
                    "premium": getattr(u, "premium", False) or False,
                    "avatar_file": None,
                }
        for c in getattr(diff_obj, "chats", []):
            if c.id not in chats:
                chats[c.id] = {
                    "id": c.id,
                    "title": getattr(c, "title", "") or "",
                    "type": type(c).__name__,
                    "username": getattr(c, "username", "") or "",
                    "participants_count": getattr(c, "participants_count", None),
                }

    def _resolve_msg(msg):
        peer = msg.peer_id
        if hasattr(peer, "user_id"):
            return peer.user_id, "private", users.get(peer.user_id, {}).get("first_name", str(peer.user_id))
        elif hasattr(peer, "chat_id"):
            return peer.chat_id, "group", chats.get(peer.chat_id, {}).get("title", str(peer.chat_id))
        elif hasattr(peer, "channel_id"):
            return peer.channel_id, "channel", chats.get(peer.channel_id, {}).get("title", str(peer.channel_id))
        return 0, "unknown", "Unknown"

    def _parse_media(msg):
        if not msg.media:
            return None, {}
        media_type = type(msg.media).__name__.replace("MessageMedia", "")
        media_info = {}

        if isinstance(msg.media, MessageMediaPhoto):
            media_info = {"type": "photo"}
            if msg.media.photo:
                media_info["photo_id"] = msg.media.photo.id

        elif isinstance(msg.media, MessageMediaDocument) and msg.media.document:
            doc = msg.media.document
            subtype = media_subtype(doc.attributes)
            filename = None
            for attr in doc.attributes:
                if isinstance(attr, DocumentAttributeFilename):
                    filename = attr.file_name
                if isinstance(attr, DocumentAttributeAudio):
                    media_info.update(duration=attr.duration, performer=getattr(attr, "performer", "") or "", audio_title=getattr(attr, "title", "") or "")
                if isinstance(attr, DocumentAttributeVideo):
                    media_info.update(duration=attr.duration, w=attr.w, h=attr.h)
                if isinstance(attr, DocumentAttributeSticker):
                    media_info["emoji"] = getattr(attr, "alt", "")
                    ss = getattr(attr, "stickerset", None)
                    if ss and hasattr(ss, "short_name"):
                        media_info["sticker_set"] = ss.short_name
            if not filename:
                filename = f"{subtype}_{msg.id}{guess_ext(doc.mime_type, doc.attributes)}"
            media_info.update(type=subtype, mime=doc.mime_type, size=doc.size, filename=filename)

        elif isinstance(msg.media, MessageMediaContact):
            media_info = {"type": "contact", "phone": msg.media.phone_number, "first_name": msg.media.first_name, "last_name": msg.media.last_name, "vcard": msg.media.vcard}

        elif isinstance(msg.media, (MessageMediaGeo, MessageMediaVenue)):
            geo = getattr(msg.media, "geo", msg.media)
            if hasattr(geo, "lat"):
                media_info = {"type": "geo", "lat": geo.lat, "long": geo.long}
            if isinstance(msg.media, MessageMediaVenue):
                media_info.update(venue_title=msg.media.title, venue_address=msg.media.address)

        elif isinstance(msg.media, MessageMediaWebPage) and hasattr(msg.media.webpage, "url"):
            wp = msg.media.webpage
            media_info = {"type": "webpage", "url": getattr(wp, "url", ""), "title": getattr(wp, "title", ""), "description": getattr(wp, "description", "")}

        elif isinstance(msg.media, MessageMediaPoll):
            q = getattr(msg.media.poll, "question", "")
            if hasattr(q, "text"):
                q = q.text
            ans = []
            for a in getattr(msg.media.poll, "answers", []):
                t = getattr(a, "text", "")
                if hasattr(t, "text"):
                    t = t.text
                ans.append(str(t))
            media_info = {"type": "poll", "question": str(q), "answers": ans}

        elif isinstance(msg.media, MessageMediaDice):
            media_info = {"type": "dice", "emoji": msg.media.emoticon, "value": msg.media.value}

        return media_type, media_info

    media_count = 0
    media_errors = 0
    avatar_count = 0
    msg_processed = 0
    current_pts = 1
    page = 0
    media_download_queue = []

    print(f"✓ Extracting messages: pts 1 → {target_pts}...")
    _progress("phase", name="messages", total_pts=target_pts)
    while current_pts < target_pts:
        page += 1
        try:
            diff = await client(GetDifferenceRequest(
                pts=current_pts,
                date=int(datetime(2015, 1, 1, tzinfo=timezone.utc).timestamp()),
                qts=0,
            ))
        except FloodWaitError as e:
            print(f"\n  ⏳ FloodWait: waiting {e.seconds}s...")
            await asyncio.sleep(e.seconds + 1)
            continue

        if isinstance(diff, DifferenceEmpty):
            break

        _update_users_chats(diff)
        new_msgs = getattr(diff, "new_messages", [])
        new_msgs.sort(key=lambda m: m.id)
        print(f"\n  Page {page} ({type(diff).__name__}): {len(new_msgs)} msgs")
        _progress("page", page=page, new_msgs=len(new_msgs), pts=current_pts, total_pts=target_pts)

        for msg in new_msgs:
            chat_id, chat_type, chat_name = _resolve_msg(msg)

            if isinstance(msg, MessageService):
                action = msg.action
                action_text = type(action).__name__.replace("MessageAction", "")
                details = ""
                if isinstance(action, MessageActionChatCreate):
                    details = f"Chat created: {action.title}"
                elif isinstance(action, MessageActionChatAddUser):
                    names = [users.get(u, {}).get("first_name", str(u)) for u in action.users]
                    details = f"Added: {', '.join(names)}"
                elif isinstance(action, MessageActionChatDeleteUser):
                    details = f"Removed: {users.get(action.user_id, {}).get('first_name', str(action.user_id))}"
                elif isinstance(action, MessageActionChatEditTitle):
                    details = f"New title: {action.title}"
                sm = {
                    "id": msg.id,
                    "date_fmt": msg.date.strftime("%d.%m.%Y %H:%M:%S") if msg.date else "",
                    "chat_id": chat_id, "chat_name": chat_name, "chat_type": chat_type,
                    "action": action_text, "details": details,
                }
                writer.add_service_message(sm)
                json_data["service_messages"].append(sm)
                msg_processed += 1
                continue

            sender_id = getattr(msg, "from_id", None)
            sender_id = sender_id.user_id if sender_id and hasattr(sender_id, "user_id") else chat_id
            sender = users.get(sender_id, {})
            sender_name = sender.get("first_name", str(sender_id))
            if sender.get("last_name"):
                sender_name += f" {sender['last_name']}"

            media_type, media_info = _parse_media(msg)

            if not skip_media and media_info.get("type") not in ("contact", "geo", "webpage", "poll", "dice", None):
                if media_info.get("type") == "photo":
                    fname = f"photo_{msg.id}.jpg"
                elif media_info.get("filename"):
                    p = Path(media_info["filename"])
                    fname = f"{p.stem}_{msg.id}{p.suffix}"
                else:
                    fname = f"{media_info.get('type','file')}_{msg.id}{guess_ext(media_info.get('mime',''), [])}"
                media_info["_msg_id"] = msg.id
                media_download_queue.append((msg.media, media_info, media_dir / fname))

            fwd = None
            if msg.fwd_from:
                fwd = {"from_id": None, "from_name": getattr(msg.fwd_from, "from_name", "") or "", "date": msg.fwd_from.date.isoformat() if msg.fwd_from.date else ""}
                fwd_from = getattr(msg.fwd_from, "from_id", None)
                if fwd_from and hasattr(fwd_from, "user_id"):
                    fwd["from_id"] = fwd_from.user_id
                    fwd["from_name"] = users.get(fwd_from.user_id, {}).get("first_name", str(fwd_from.user_id))

            msg_data = {
                "id": msg.id,
                "date": msg.date.isoformat() if msg.date else "",
                "date_fmt": msg.date.strftime("%d.%m.%Y %H:%M:%S") if msg.date else "",
                "chat_id": chat_id, "chat_name": chat_name, "chat_type": chat_type,
                "sender_id": sender_id, "sender_name": sender_name,
                "sender_username": sender.get("username", ""),
                "text": msg.message or "",
                "media": media_type,
                "media_info": media_info or None,
                "forward": fwd,
                "reply_to": getattr(msg.reply_to, "reply_to_msg_id", None) if msg.reply_to else None,
                "edit_date": msg.edit_date.isoformat() if getattr(msg, "edit_date", None) else None,
                "views": getattr(msg, "views", None),
            }

            writer.add_message(msg_data)
            json_data["messages"].append(msg_data)
            msg_processed += 1
            if msg_processed % 20 == 0:
                _progress("msg", count=msg_processed, pts=current_pts, total_pts=target_pts)
            sys.stdout.write(f"\r  [{msg_processed} msgs] pts {current_pts}/{target_pts}  ")
            sys.stdout.flush()

        if isinstance(diff, Difference):
            current_pts = target_pts
        elif isinstance(diff, DifferenceSlice):
            npts = diff.intermediate_state.pts
            if npts <= current_pts:
                break
            current_pts = npts
        elif isinstance(diff, DifferenceTooLong):
            current_pts = diff.pts
        else:
            break
        await asyncio.sleep(1.0)

    sys.stdout.write(f"\r  [{msg_processed} msgs] pts {target_pts}/{target_pts}  \n")
    sys.stdout.flush()
    _progress("msg", count=msg_processed, pts=target_pts, total_pts=target_pts)

    print("✓ Fetching extended info via Bot API...")
    _progress("phase", name="extended_info", users=len(users), chats=len(chats))
    for uid in list(users.keys()):
        if uid == bot_info["id"] or users[uid]["is_bot"]:
            continue
        info = await bot_api_call(bot_token, "getChat", {"chat_id": uid})
        if info:
            users[uid]["bio"] = info.get("bio", "")
            users[uid]["has_private_forwards"] = info.get("has_private_forwards", False)
            users[uid]["birthdate"] = info.get("birthdate")
            if not skip_media and info.get("photo"):
                fid = info["photo"].get("big_file_id") or info["photo"].get("small_file_id")
                if fid:
                    dl = await bot_api_download(bot_token, fid, avatars_dir / f"user_{uid}.jpg")
                    if dl:
                        users[uid]["avatar_file"] = str(dl.relative_to(bot_dir))
                        print(f"  📷 Avatar: {users[uid]['first_name']} → {dl.name}")
        await asyncio.sleep(0.1)

    for cid in list(chats.keys()):
        api_cid = -cid if chats[cid]["type"] in ("Chat", "ChatForbidden") else int(f"-100{cid}")
        info = await bot_api_call(bot_token, "getChat", {"chat_id": api_cid})
        if info:
            chats[cid]["description"] = info.get("description", "")
            chats[cid]["invite_link"] = info.get("invite_link", "")
        await asyncio.sleep(0.1)

    if not skip_media:
        print("✓ Downloading profile photos...")
        _progress("phase", name="avatars")
        for uid, udata in users.items():
            if udata["is_bot"] or uid == bot_info["id"]:
                continue
            try:
                result = await bot_api_call(bot_token, "getUserProfilePhotos", {"user_id": uid, "limit": 100})
                if result and result.get("total_count", 0) > 0:
                    udata["profile_photos_count"] = result["total_count"]
                    for i, photo_sizes in enumerate(result.get("photos", [])):
                        biggest = max(photo_sizes, key=lambda s: s.get("width", 0) * s.get("height", 0))
                        fid = biggest.get("file_id")
                        if fid:
                            dl = await bot_api_download(bot_token, fid, avatars_dir / f"user_{uid}_photo_{i}.jpg")
                            if dl:
                                avatar_count += 1
                                if i == 0 and not udata.get("avatar_file"):
                                    udata["avatar_file"] = str(dl.relative_to(bot_dir))
                                print(f"  📷 Profile photo #{i}: {udata['first_name']} → {dl.name}")
            except Exception:
                pass
            await asyncio.sleep(0.1)

    writer.avatar_count = avatar_count

    if not skip_media and media_download_queue:
        print(f"✓ Downloading {len(media_download_queue)} media files...")
        _progress("phase", name="media", total=len(media_download_queue))
        for i, (msg_media_obj, mi_ref, dest) in enumerate(media_download_queue):
            try:
                path = await asyncio.wait_for(
                    client.download_media(msg_media_obj, file=str(dest)),
                    timeout=60,
                )
                if path:
                    rel = str(Path(path).relative_to(bot_dir))
                    mi_ref["local_file"] = rel
                    media_count += 1
                    json_data["media_files"].append({"msg_id": mi_ref.get("_msg_id"), "path": rel, "type": mi_ref.get("type", "")})
                await asyncio.sleep(0.3)
            except asyncio.TimeoutError:
                media_errors += 1
            except FloodWaitError as e:
                sys.stdout.write(f"\n  ⏳ FloodWait: waiting {e.seconds}s...\n")
                await asyncio.sleep(e.seconds + 1)
                try:
                    path = await asyncio.wait_for(
                        client.download_media(msg_media_obj, file=str(dest)),
                        timeout=60,
                    )
                    if path:
                        rel = str(Path(path).relative_to(bot_dir))
                        mi_ref["local_file"] = rel
                        media_count += 1
                        json_data["media_files"].append({"msg_id": mi_ref.get("_msg_id"), "path": rel, "type": mi_ref.get("type", "")})
                except Exception:
                    media_errors += 1
            except Exception:
                media_errors += 1
            sys.stdout.write(f"\r  📥 {i+1}/{len(media_download_queue)} ({media_count} ok, {media_errors} err)  ")
            sys.stdout.flush()
            _progress("media_dl", current=i+1, total=len(media_download_queue), ok=media_count, errors=media_errors)
        sys.stdout.write("\n")
        sys.stdout.flush()

    writer.media_count = media_count

    print("✓ Saving data...")
    writer.flush_chat_files()
    writer.write_meta(users, chats, bot_info, target_pts)

    if fmt == "html":
        writer.write_html(html_path, bot_info, users, chats)
        print(f"✓ HTML saved: {html_path}")
        print(f"  Open: file://{html_path.resolve()}")

    json_data["users"] = users
    json_data["chats"] = chats
    json_data["avatars"] = [
        {"user_id": uid, "file": u["avatar_file"]}
        for uid, u in users.items() if u.get("avatar_file")
    ]

    total_msg = len(json_data["messages"])
    total_svc = len(json_data["service_messages"])
    print(f"\n✓ Total: {total_msg} messages + {total_svc} service = {total_msg + total_svc}")
    print(f"  Users: {len(users)}, Chats: {len(chats)}")
    print(f"  Media files: {media_count}, Avatars: {avatar_count}")

    if fmt in ("json", "text"):
        uname = bot_info["username"] or str(bot_info["id"])
        if fmt == "json":
            content = json.dumps(json_data, ensure_ascii=False, indent=2, default=str)
            ext = "json"
        else:
            content = render_text(json_data)
            ext = "txt"
        outpath = bot_dir / (output_name or f"dump_{uname}.{ext}")
        outpath.write_text(content, encoding="utf-8")
        print(f"✓ Saved: {outpath}")

    _progress("done", messages=total_msg, service=total_svc, users=len(users),
              chats=len(chats), media=media_count, avatars=avatar_count,
              html_path=str(html_path) if fmt == "html" else None,
              bot_dir=str(bot_dir))
    await client.disconnect()


def render_text(data: dict) -> str:
    lines = []
    bot = data["bot"]
    lines.append(f"{'=' * 70}")
    lines.append(f"Bot dump: @{bot['username']} ({bot['name']}) | ID: {bot['id']}")
    lines.append(f"Dump date: {data.get('dump_date', '')}")
    lines.append(f"Total: {len(data['messages'])} msgs + {len(data['service_messages'])} service")
    lines.append(f"PTS: {data.get('total_pts', '?')}")
    lines.append(f"{'=' * 70}")
    if data["users"]:
        lines.append("\n👥 USERS:")
        for u in data["users"].values():
            name = u["first_name"] + (f" {u['last_name']}" if u["last_name"] else "")
            tag = f" (@{u['username']})" if u["username"] else ""
            flags = (" [BOT]" if u["is_bot"] else "") + (" [PREMIUM]" if u.get("premium") else "")
            bio = f"\n      Bio: {u['bio']}" if u.get("bio") else ""
            phone = f"\n      Tel: {u['phone']}" if u.get("phone") else ""
            photos = f"\n      Profile photos: {u['profile_photos_count']}" if u.get("profile_photos_count") else ""
            lines.append(f"  • {name}{tag} — ID: {u['id']}{flags}{bio}{phone}{photos}")
    if data["chats"]:
        lines.append("\n💬 CHATS/GROUPS:")
        for c in data["chats"].values():
            desc = f"\n      Description: {c['description']}" if c.get("description") else ""
            invite = f"\n      Invite: {c['invite_link']}" if c.get("invite_link") else ""
            members = f" | Members: {c['participants_count']}" if c.get("participants_count") else ""
            lines.append(f"  • {c['title']} ({c['type']}) — ID: {c['id']}{members}{desc}{invite}")
    grouped = {}
    for msg in data["messages"]:
        grouped.setdefault(msg["chat_id"], []).append(msg)
    for chat_id, msgs in grouped.items():
        lines.append(f"\n{'─' * 70}")
        lines.append(f"CHAT: {msgs[0]['chat_name']} (ID: {chat_id}, {msgs[0].get('chat_type', '')})")
        lines.append(f"Messages: {len(msgs)}")
        lines.append(f"{'─' * 70}")
        for msg in msgs:
            media = f" [{msg['media']}]" if msg["media"] else ""
            reply = f" (↩ #{msg['reply_to']})" if msg["reply_to"] else ""
            fwd = f" (fwd from {msg['forward'].get('from_name','?')})" if msg.get("forward") else ""
            edited = " (edited)" if msg.get("edit_date") else ""
            lines.append(f"[{msg['date_fmt']}] {msg['sender_name']}{reply}{fwd}{media}{edited}")
            if msg["text"]:
                for line in msg["text"].split("\n"):
                    lines.append(f"  {line}")
            if msg.get("media_info"):
                mi = msg["media_info"]
                if mi.get("filename"):
                    lines.append(f"  📎 File: {mi['filename']} ({mi.get('mime','')} {mi.get('size','')}b)")
                if mi.get("phone"):
                    lines.append(f"  📞 Contact: {mi.get('first_name','')} {mi.get('last_name','')} {mi['phone']}")
                if mi.get("lat"):
                    lines.append(f"  📍 Geo: {mi['lat']}, {mi['long']}")
                if mi.get("url"):
                    lines.append(f"  🔗 {mi['url']}")
            lines.append("")
    if data["service_messages"]:
        lines.append(f"\n{'─' * 70}")
        lines.append("⚙️ SERVICE MESSAGES:")
        lines.append(f"{'─' * 70}")
        for sm in data["service_messages"]:
            lines.append(f"[{sm['date_fmt']}] {sm['action']}: {sm['details']}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Telegram Bot History Dumper v7",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  %(prog)s --api-id 12345 --api-hash abc --bot-token 123:AAA...\n"
            "  %(prog)s --api-id 12345 --api-hash abc --bot-token 123:AAA... --no-media\n"
            "  %(prog)s --api-id 12345 --api-hash abc --bot-token 123:AAA... -f json"
        ),
    )
    parser.add_argument("--api-id", type=int, required=True)
    parser.add_argument("--api-hash", required=True)
    parser.add_argument("--bot-token", required=True)
    parser.add_argument("-f", "--format", choices=["text", "html", "json"], default="html")
    parser.add_argument("-o", "--output")
    parser.add_argument("--no-media", action="store_true")
    args = parser.parse_args()

    print("🔑 Connecting to Telegram...")
    asyncio.run(dump_bot(args.api_id, args.api_hash, args.bot_token, args.no_media, args.format, args.output))


if __name__ == "__main__":
    main()
