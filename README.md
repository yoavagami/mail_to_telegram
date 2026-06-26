# Email Bot — Gmail → Claude → Telegram

Polls Gmail for labeled emails, summarizes them with Claude, sends to Telegram.
No external automation tools needed. Runs anywhere Docker runs.

---

## Prerequisites

- Docker + Docker Compose installed on your server
- Google Cloud project with Gmail API enabled
- Anthropic API key
- Telegram bot token + chat ID

---

## Step 1 — Google Cloud credentials

1. Go to https://console.cloud.google.com
2. Create a new project (e.g. "email-bot")
3. Go to **APIs & Services → Enable APIs**
4. Search for **Gmail API** and enable it
5. Go to **APIs & Services → OAuth consent screen**
   - Choose **External**
   - Fill in app name (e.g. "Email Bot"), your email
   - Save and continue through all steps
   - Add your Gmail address as a **Test user**
6. Go to **APIs & Services → Credentials**
   - Click **Create Credentials → OAuth Client ID**
   - Application type: **Desktop app**
   - Name it anything
   - Click **Create**
7. Download the JSON file → rename it to `credentials.json`
8. Place it in the `config/` folder of this project

---

## Step 2 — Configure environment

Edit `docker-compose.yml` and fill in your values:

```yaml
- ANTHROPIC_API_KEY=sk-ant-YOUR_KEY_HERE
- TELEGRAM_BOT_TOKEN=YOUR_BOT_TOKEN_HERE
- TELEGRAM_CHAT_ID=YOUR_CHAT_ID_HERE        # negative number for groups e.g. -987654321
- GMAIL_LABEL=ToSummarize                   # Gmail label to watch
- POLL_INTERVAL_SEC=3600                    # how often to poll (seconds)
- TARGET_LANGUAGE=Hebrew                    # translation language
```

---

## Step 3 — First run (OAuth setup)

The first time you run it, you need to authorize Gmail access locally
(this generates token.pickle which the container reuses forever after).

Run this **on your local machine** (not the server):

```bash
pip install google-auth-oauthlib google-api-python-client
python app/main.py
```

A browser window will open → log in with your Gmail → allow access.
This creates `data/token.pickle`.

Copy the `data/` folder to your server.

---

## Step 4 — Deploy

On your server (Hetzner, DigitalOcean, Fly.io etc.):

```bash
# Clone or copy the project
git clone YOUR_REPO  # or scp the folder

# Build and start
docker compose up -d

# Watch logs
docker compose logs -f
```

---

## Step 5 — Gmail label setup

In Gmail:
1. Create a label called `ToSummarize`
2. Create a filter: From → `@yourdomain.com` → Apply label → ToSummarize

---

## Folder structure

```
email-bot/
├── app/
│   └── main.py          # main script
├── config/
│   └── credentials.json # from Google Cloud (you provide this)
├── data/
│   ├── token.pickle     # auto-generated on first run
│   └── seen_ids.json    # tracks processed email IDs
├── docker-compose.yml
├── Dockerfile
└── requirements.txt
```

---

## Useful commands

```bash
# Restart the bot
docker compose restart

# Stop
docker compose down

# Rebuild after code changes
docker compose up -d --build

# Reset seen emails (will reprocess all labeled emails)
rm data/seen_ids.json && docker compose restart
```

---

## Cost estimate

| Service       | Cost                          |
|---------------|-------------------------------|
| Hetzner CX22 / DigitalOcean Droplet / Fly.io  | ~€4/month (shared with other things) |
| Claude API    | ~€0.003 per email             |
| Telegram      | Free                          |
| **Total**     | **~€4–5/month**               |
