"""Create .env.prod and .env.owner with fresh random secrets (never overwrites existing files).
Run from the project root:  python deploy/make_env.py [site-address]
  site-address: ":80" (default, plain HTTP on a LAN) or a domain like "mis.company.com" (automatic HTTPS).
"""
import base64
import os
import secrets
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
site = sys.argv[1] if len(sys.argv) > 1 else ":80"
owner_pw, app_pw = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
files = {
    ".env.owner": f"""# Database owner login: only the db, migrate and scheduler containers get this file.
POSTGRES_USER=mis_owner
POSTGRES_PASSWORD={owner_pw}
POSTGRES_DB=mis
OWNER_DATABASE_URL=postgresql://mis_owner:{owner_pw}@db:5432/mis
""",
    ".env.prod": f"""# App settings. Keep this file private; never commit it.
SITE_ADDRESS={site}
DATABASE_URL=postgresql://mis_app:{app_pw}@db:5432/mis
MIS_APP_PASSWORD={app_pw}
TOKEN_SECRET={secrets.token_urlsafe(48)}
TOKEN_TTL_MINUTES=480
PDF_RENDERER_URL=http://pdf:5005
SPEECH_URL=http://speech:5006
OCR_URL=http://ocr:5007
STORAGE_DIR=/data/storage
MAX_UPLOAD_MB=10
ANCHOR_FILE=/data/anchors/audit-anchors.jsonl
# Backups: COPY THIS KEY to a password manager now. Without it no backup can be restored.
BACKUP_KEY={base64.urlsafe_b64encode(os.urandom(32)).decode()}
BACKUP_DIR=/data/backups
BACKUP_KEEP=14
# Second copy of each (encrypted) backup somewhere else: a mounted network share or a cloud-synced folder
BACKUP_OFFSITE_DIR=
# Times (Bangladesh) for daily jobs
KPI_ALERT_TIME=21:00
ANCHOR_TIME=23:30
BACKUP_TIME=02:00
RESTORE_TEST_TIME=04:00
# Email (leave SMTP_HOST empty to only log emails)
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=mis@example.com
IMAP_HOST=
IMAP_USER=
IMAP_PASSWORD=
INTAKE_INBOX=
CLAMD_HOST=
# AI (Claude): off until AI_ENABLED=true and a key from https://platform.claude.com (Console > API keys);
# each company's admin must also turn it on in Setup. Claude Opus 5.6 needs 30-day data retention on the account.
AI_ENABLED=false
ANTHROPIC_API_KEY=
AI_MODEL=claude-opus-5-6
AI_DAILY_LIMIT=200
# WhatsApp Business Cloud API (Meta): leave empty to only log. The template needs a DOCUMENT header and 2 body variables.
WHATSAPP_TOKEN=
WHATSAPP_PHONE_NUMBER_ID=
WHATSAPP_TEMPLATE=
WHATSAPP_LANG=en
WHATSAPP_API_VERSION=v23.0
""",
}
for name, text in files.items():
    path = root / name
    if path.exists():
        print(f"{name} already exists, left unchanged")
        continue
    path.write_text(text, encoding="utf-8")
    print(f"{name} written")
print("Next: copy BACKUP_KEY from .env.prod to a password manager, then:\n"
      "  docker compose -f docker-compose.prod.yml up -d --build")
