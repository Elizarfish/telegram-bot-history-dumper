# Telegram Bot History Dumper

Extract the complete message history of any Telegram bot you own using the MTProto `updates.getDifference` method. Outputs a self-contained HTML file with a Telegram-style UI for browsing conversations.

## How it works

Bots can't use `messages.getHistory` — Telegram's API forbids it. This tool uses `updates.getDifference(pts=1)` to replay all update events from the beginning, reconstructing every message the bot has ever received or sent.

- **MTProto** (via Telethon) for message extraction + media downloads
- **Bot API** (via aiohttp) for extended user info: bios, birthdays, profile photos, avatars

## Features

- Extracts all messages, service events, forwarded messages, replies, edits
- Downloads media files (photos, videos, voice, documents, stickers) with 60s timeout per file
- Downloads user avatars and profile photo albums
- Fetches extended user info (bio, birthday, premium status, private forwards flag)
- HTML output with Telegram-style dark theme UI
- Lazy rendering — messages are embedded as JSON and rendered on tab click, keeping the DOM light
- Sidebar with chat tabs, message counts, search, last message preview
- Displays `@username` in chat headers and sidebar
- XSS protection: HTML escaping, JS string escaping, attribute escaping, path sanitization, CSP meta tag
- Graceful Ctrl+C handling — saves all collected data on interrupt
- Also supports JSON and plain text output formats
- **Web GUI** — Flask-based interface with real-time progress via SSE

## Screenshots

### HTML dump — overview with statistics and user list

![Overview](docs/screenshot_dump_overview.png)

### HTML dump — chat view with messages, replies, media

![Chat](docs/screenshot_dump_chat.png)

### HTML dump — documents, edited messages, bot commands

![Chat 2](docs/screenshot_dump_chat2.png)

### Web GUI — input form

![Form](docs/screenshot_form.png)

### Web GUI — dump in progress (SSE real-time log)

![Progress](docs/screenshot_progress.png)

### Web GUI — dump completed

![Done](docs/screenshot_done.png)

## Output structure

```
output/bot_<username>/
  dump_<username>.html    — self-contained HTML viewer
  data/
    meta.json             — users, chats, statistics
    chat_<id>.json        — messages per chat (also embedded in HTML)
  media/                  — downloaded media files
  avatars/                — user avatars and profile photos
```

## Requirements

```
pip install telethon aiohttp
```

For the web GUI, also install Flask:

```
pip install flask
```

You need a Telegram API ID/hash from [my.telegram.org](https://my.telegram.org) and your bot token from [@BotFather](https://t.me/BotFather).

## Usage

### CLI

```bash
python3 src/bot_dumper.py \
  --api-id YOUR_API_ID \
  --api-hash YOUR_API_HASH \
  --bot-token "123456:AABBcc..."
```

### Web GUI

```bash
python3 src/gui.py
# Open http://127.0.0.1:5000
```

The web interface provides:
- Input form for bot credentials
- Real-time progress bar and log via Server-Sent Events
- Sidebar with previous dumps — click to open
- "Open dump" button after completion

### CLI Options

| Flag | Description |
|------|-------------|
| `--api-id` | Telegram API ID (required) |
| `--api-hash` | Telegram API hash (required) |
| `--bot-token` | Bot token from BotFather (required) |
| `-f`, `--format` | Output format: `html` (default), `json`, `text` |
| `-o`, `--output` | Custom output filename |
| `--no-media` | Skip media/avatar downloads |

### Examples

```bash
# HTML with media
python3 src/bot_dumper.py --api-id 12345 --api-hash abc123 --bot-token "123:AAA..."

# JSON only, no media downloads
python3 src/bot_dumper.py --api-id 12345 --api-hash abc123 --bot-token "123:AAA..." -f json --no-media

# Plain text
python3 src/bot_dumper.py --api-id 12345 --api-hash abc123 --bot-token "123:AAA..." -f text
```

## How getDifference works

Telegram tracks bot state with a PTS (Points) counter. Each message/event increments PTS by 1. Calling `getDifference(pts=1)` asks for all events since the beginning. The API returns pages of up to 100 messages (`DifferenceSlice`), each with an `intermediate_state.pts` for pagination, until a final `Difference` response signals completion.

## Architecture

```
src/
  bot_dumper.py   — core dumper (CLI + library with progress_callback)
  gui.py          — Flask web GUI (SSE progress, inline HTML/CSS/JS)
docs/
  screenshot_*.png
```

The `dump_bot()` function accepts an optional `progress_callback` parameter. When provided, it receives events (`authorized`, `state`, `phase`, `page`, `msg`, `media_dl`, `done`, `error`) with structured data. The GUI runs `dump_bot()` in a background thread with `asyncio.new_event_loop()`, piping events through a `queue.Queue` to an SSE endpoint.

## Limitations

- Bot API restricts access to some user data based on their privacy settings (avatars, phone numbers)
- Media downloads use MTProto which may trigger FloodWait — the tool handles this automatically
- Very large bots (100k+ messages) will produce large HTML files since messages are embedded as JSON

## License

MIT
