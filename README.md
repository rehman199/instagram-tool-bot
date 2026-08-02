# Instagram Reel → WhatsApp Tool Extractor

Share a tech-tool reel from Instagram into Gmail; get the tool's name, link, and
description on WhatsApp. Nothing is exposed to the public internet — n8n only
makes outbound calls.

```
Instagram share → Gmail (label: ReelBot)
  → n8n (polls Gmail API)
    → helper container /process  (yt-dlp → ffmpeg → faster-whisper → tesseract)
    → OpenRouter free model (structured extraction, multi-tool)
    → helper container /resolve   (GitHub search for tools with no link)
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
| `helper/main.py` | FastAPI service: download, transcribe, OCR, link lookup |
| `helper/Dockerfile` | Helper image, bundles ffmpeg + tesseract |
| `docker-compose.yml` | Both containers: `helper` and `n8n` |
| `n8n_workflow/reel-tool-extractor.json` | Importable n8n workflow |
| `shared/processed_urls.json` | Dedupe store (mounted into n8n at `/data/shared`) |
| `models/` | Cached Whisper weights (gitignored) |

## Setup

### 1. Helper service

Nothing to install on the host — the helper is a container defined by
`helper/Dockerfile`, carrying its own ffmpeg, tesseract, and Python
dependencies. `docker compose up -d` starts it alongside n8n, and n8n reaches
it over the compose network as `http://helper:8899`.

Port 8899 is published on loopback only, for debugging:

```bash
curl -s http://127.0.0.1:8899/health
```

Whisper weights (~460MB) download on the first transcription and are cached in
`./models`, so rebuilds do not re-download them.

### 2. Instagram cookies (only if downloads start failing)

Anonymous downloading was verified working against real public reels, so no
cookies are needed for now. If Instagram starts refusing (`empty media
response`), export cookies from a logged-in browser to a Netscape-format
`cookies.txt`, mount it into the helper container, and set
`IG_COOKIES_FILE` to the mounted path in `docker-compose.yml`.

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

Create an app, add the WhatsApp product, register the sending number, and verify
your own number as a recipient. No webhook or callback URL is needed; this
workflow only sends.

**Permanent token.** The token shown on *WhatsApp → Step 1. Try it out* expires
in 24 hours, after which sending silently stops. Generate a System User token
instead, at business.facebook.com/settings → Users → System Users:

1. Add a system user with the **Admin** role.
2. **Assign assets** — assign *both* the app **and** the WhatsApp Account, each
   with full control. Assigning only the app produces `(#131005) Access denied`
   on send while still allowing reads, which is a confusing failure to debug.
3. Generate a token with expiration **Never** and both
   `whatsapp_business_messaging` and `whatsapp_business_management`.

Permissions are fixed when the token is generated; changing them means
generating a new token.

## The 24-hour customer service window

**This is the main operational constraint, and it fails silently.**

WhatsApp only allows free-form business messages within 24 hours of *you*
messaging the business number. Outside that window the API still returns HTTP
200 with a `wamid`, and the message is never delivered — n8n shows success while
nothing arrives on the phone.

Meta's only supported way around this is a message template, which is free
*inside* the window but **charged per message outside** it, so it does not
provide a free escape.

To keep this working at zero cost, keep the window open: send any message to the
sending number from your phone. The simplest habit is to **reply to each result
you receive** — every message you send resets the window for another 24 hours,
so regular use sustains itself. After a quiet stretch of more than a day, send
one message before expecting delivery.

If silent drops become annoying, switching delivery to email or a push service
such as ntfy removes the window entirely and stays free.

## Daily use

Instagram reel → Share → Gmail → send to yourself with `reel` in the subject.
Result arrives on WhatsApp within a poll interval plus ~30–90s of processing,
provided the customer service window is open.
