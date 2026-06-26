import os
import time
import json
import pickle
import logging
import requests
from datetime import datetime, timezone
from pathlib import Path
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
log = logging.getLogger(__name__)

# ── Config from environment ──────────────────────────────────────────────────
ANTHROPIC_API_KEY   = os.environ["ANTHROPIC_API_KEY"]
TELEGRAM_BOT_TOKEN  = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID    = os.environ["TELEGRAM_CHAT_ID"]
GMAIL_LABEL         = os.environ.get("GMAIL_LABEL", "ToSummarize")
POLL_INTERVAL_SEC   = int(os.environ.get("POLL_INTERVAL_SEC", "3600"))  # 1 hour default
TARGET_LANGUAGE     = os.environ.get("TARGET_LANGUAGE", "Hebrew")

SCOPES              = ["https://www.googleapis.com/auth/gmail.modify"]
TOKEN_PATH          = Path("/data/token.pickle")
SEEN_PATH           = Path("/data/seen_ids.json")
CREDENTIALS_PATH    = Path("/config/credentials.json")

# ── Gmail auth ───────────────────────────────────────────────────────────────
def get_gmail_service():
    creds = None
    if TOKEN_PATH.exists():
        with open(TOKEN_PATH, "rb") as f:
            creds = pickle.load(f)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(CREDENTIALS_PATH), SCOPES
            )
            creds = flow.run_local_server(port=0)
        with open(TOKEN_PATH, "wb") as f:
            pickle.dump(creds, f)
    return build("gmail", "v1", credentials=creds)

# ── Seen IDs (avoid re-processing) ──────────────────────────────────────────
def load_seen_ids():
    if SEEN_PATH.exists():
        return set(json.loads(SEEN_PATH.read_text()))
    return set()

def save_seen_ids(seen):
    SEEN_PATH.write_text(json.dumps(list(seen)))

# ── Fetch emails from label ──────────────────────────────────────────────────
def fetch_new_emails(service, seen_ids):
    try:
        results = service.users().messages().list(
            userId="me",
            labelIds=[get_label_id(service, GMAIL_LABEL)],
            maxResults=10
        ).execute()
    except HttpError as e:
        log.error(f"Gmail API error: {e}")
        return []

    messages = results.get("messages", [])
    new_emails = []

    for msg in messages:
        if msg["id"] in seen_ids:
            continue
        detail = service.users().messages().get(
            userId="me", id=msg["id"], format="full"
        ).execute()
        new_emails.append(parse_email(detail))

    return new_emails

def get_label_id(service, label_name):
    labels = service.users().labels().list(userId="me").execute().get("labels", [])
    for label in labels:
        if label["name"].lower() == label_name.lower():
            return label["id"]
    raise ValueError(f"Label '{label_name}' not found in Gmail")

def parse_email(detail):
    headers = {h["name"]: h["value"] for h in detail["payload"]["headers"]}
    snippet = detail.get("snippet", "")
    return {
        "id":      detail["id"],
        "from":    headers.get("From", "Unknown"),
        "subject": headers.get("Subject", "(no subject)"),
        "date":    headers.get("Date", ""),
        "snippet": snippet
    }

# ── Claude API ───────────────────────────────────────────────────────────────
def summarize_email(email):
    prompt = (
        f"You are a personal email assistant.\n\n"
        f"Analyze the following email and respond in this exact format:\n\n"
        f"📧 *Summary*\n"
        f"• [bullet 1]\n• [bullet 2]\n• [bullet 3]\n\n"
        f"🌐 *Translation ({TARGET_LANGUAGE})*\n"
        f"• [same bullets in {TARGET_LANGUAGE}]\n\n"
        f"⚡ *Action needed:* Yes/No — [what action, if yes]\n"
        f"🔴 *Urgency:* Low / Medium / High\n"
        f"🗓 *Deadline:* [date if mentioned, else None]\n\n"
        f"Be concise. Each bullet max 15 words.\n"
        f"---\n\n"
        f"From: {email['from']}\n"
        f"Subject: {email['subject']}\n"
        f"Date: {email['date']}\n\n"
        f"Email:\n{email['snippet']}"
    )

    response = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key":         ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type":      "application/json"
        },
        json={
            "model":      "claude-sonnet-4-6",
            "max_tokens": 600,
            "messages":   [{"role": "user", "content": prompt}]
        },
        timeout=30
    )
    response.raise_for_status()
    return response.json()["content"][0]["text"]

# ── Telegram ─────────────────────────────────────────────────────────────────
def send_telegram(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    response = requests.post(url, json={
        "chat_id":    TELEGRAM_CHAT_ID,
        "text":       text,
        "parse_mode": "Markdown"
    }, timeout=10)
    response.raise_for_status()

# ── Main loop ────────────────────────────────────────────────────────────────
def run():
    log.info("Starting email bot...")
    service  = get_gmail_service()
    seen_ids = load_seen_ids()

    while True:
        log.info(f"Polling Gmail label: {GMAIL_LABEL}")
        try:
            new_emails = fetch_new_emails(service, seen_ids)
            log.info(f"Found {len(new_emails)} new email(s)")

            for email in new_emails:
                log.info(f"Processing: {email['subject']}")
                try:
                    summary = summarize_email(email)
                    message = (
                        f"📧 *New Email*\n"
                        f"*From:* {email['from']}\n"
                        f"*Subject:* {email['subject']}\n\n"
                        f"{summary}"
                    )
                    send_telegram(message)
                    seen_ids.add(email["id"])
                    save_seen_ids(seen_ids)
                    log.info(f"Sent to Telegram: {email['subject']}")
                    time.sleep(2)  # avoid rate limits between emails
                except Exception as e:
                    log.error(f"Failed to process email {email['id']}: {e}")

        except Exception as e:
            log.error(f"Poll cycle error: {e}")

        log.info(f"Sleeping {POLL_INTERVAL_SEC}s until next poll...")
        time.sleep(POLL_INTERVAL_SEC)

if __name__ == "__main__":
    run()
