# Instagram Reel → WhatsApp Tool Extractor

Share a tech-tool reel from Instagram into Gmail; get the tool's name, link, and
description on WhatsApp. Nothing is exposed to the public internet — n8n only
makes outbound calls.

```
Instagram share → Gmail (label: ReelBot)
  → n8n (polls Gmail API)
    → helper /process  (yt-dlp → ffmpeg → faster-whisper → tesseract)
    → OpenRouter free model (structured extraction, multi-tool)
    → helper /resolve   (GitHub search for tools with no link)
    → WhatsApp Cloud API (send only)
```

## How links are handled

Most tool reels deliberately withhold links ("comment PLUGIN to get them"), so
three tiers are used, and each is labelled in the message so you know how much
to trust it:

| Shown | Meaning |
|---|---|
| `🔗 <url>` | The URL appeared verbatim in the caption/transcript/OCR. Trustworthy. |
| `🔗 <url>  (best guess)` | Not in the reel; found by GitHub repo search on the tool name. |
| `🔍 google.com/search?q=…` | Nothing confident found — a ready-made search link. |

A model-produced URL that does not literally appear in the source text is
discarded, so the bot never invents a link.

## Layout

| Path | What |
|---|---|
| `helper/main.py` | FastAPI service: download, transcribe, OCR |
| `docker-compose.yml` | n8n container |
| `n8n_workflow/reel-tool-extractor.json` | Importable n8n workflow |
| `com.rehmanaziz.reelhelper.plist` | launchd job so the helper survives reboots |
| `shared/processed_urls.json` | Dedupe store (mounted into n8n at `/data/shared`) |

## Setup

### 1. Helper service

Already installed into `helper/venv`. Run it manually:

```bash
cd ~/projects/instagram-tool-bot/helper && ./venv/bin/uvicorn main:app --host 127.0.0.1 --port 8899
```

Install as a permanent background service:

```bash
cp ~/projects/instagram-tool-bot/com.rehmanaziz.reelhelper.plist ~/Library/LaunchAgents/ && launchctl load ~/Library/LaunchAgents/com.rehmanaziz.reelhelper.plist
```

It binds loopback only. Docker Desktop still reaches it from the n8n container
via `host.docker.internal` — verified working, and nothing is exposed to your LAN.

### 2. Instagram cookies (only if downloads start failing)

Anonymous downloading was verified working against a real public reel, so no
cookies are needed for now. If Instagram starts refusing (`empty media
response`), export cookies from a logged-in browser to a Netscape-format
`cookies.txt` and point the helper at it:

```bash
launchctl setenv IG_COOKIES_FILE ~/projects/instagram-tool-bot/cookies.txt
```

Set the same variable in your shell if running uvicorn manually. Without it,
`/process` fails on most reels.

### 3. n8n

The dedupe store is runtime state and is not tracked. Seed it once on a fresh
clone, otherwise the "Read Dedupe Store" node errors:

```bash
echo '[]' > ~/projects/instagram-tool-bot/shared/processed_urls.json
```

Copy `.env.example` to `.env`, generate an encryption key with
`openssl rand -hex 32`, then start n8n:

```bash
cd ~/projects/instagram-tool-bot && docker compose up -d
```

Editor at http://localhost:5678 (bound to localhost only). Import
`n8n_workflow/reel-tool-extractor.json`, then set credentials:

- **Gmail Trigger** — Gmail OAuth2, one-time browser consent
- **OpenRouter** — Header Auth credential, name `Authorization`, value `Bearer sk-or-...`
- **Send WhatsApp** — Header Auth credential, name `Authorization`, value `Bearer <permanent-meta-token>`

Fill `WHATSAPP_PHONE_NUMBER_ID` and `WHATSAPP_RECIPIENT` in `.env`, then
`docker compose up -d` again to apply.

### 4. Gmail filter

Create a Gmail filter matching mail to yourself with subject containing `reel`,
action: apply label `ReelBot`. The workflow polls `label:ReelBot`.

### 5. Meta WhatsApp

Create an app, add the WhatsApp product, register the sending number, verify
your own number as a recipient, and generate a **permanent** System User token —
the default test token expires in 24h and sending silently stops. No webhook or
callback URL is needed; this workflow only sends.

## Daily use

Instagram reel → Share → Gmail → send to yourself with `reel` in the subject.
Result arrives on WhatsApp within a poll interval plus ~30–90s of processing.
