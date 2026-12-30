# Deploying MIS Platform (pilot or production)

One Docker Compose file runs everything: database, schema setup, API, PDF renderer, scheduled jobs and the
web server with HTTPS. Works on a Linux VPS (recommended), a Windows or Linux office PC with Docker, or a
private cloud VM. Tested locally on 2026-12-22 with Docker Desktop.

## What runs

| Container | Job | Reachable from outside |
|---|---|---|
| `web` (Caddy) | serves the app, sends `/api` to the API, gets HTTPS certificates | **yes** (80/443) |
| `api` | FastAPI, 2 workers, non-owner database role (row-level security always on) | no |
| `migrate` | applies the schema and grants at every start, then exits | no |
| `scheduler` | reminders, email-in, KPI alerts, morning summary, audit anchors, nightly encrypted backup, monthly restore test | no |
| `pdf` | WeasyPrint, read-only, fetches nothing | no |
| `db` | PostgreSQL 18 | no |

## First install

1. Install Docker (Linux: Docker Engine + compose plugin; Windows: Docker Desktop).
2. Get the code: `git clone https://github.com/chyon23/MIS-Platform.git` and `cd MIS-Platform`.
3. Create secrets (never overwrites existing files):
   - LAN, plain HTTP: `python deploy/make_env.py`
   - Internet with a domain pointing to this server: `python deploy/make_env.py mis.company.com`
4. **Copy `BACKUP_KEY` from `.env.prod` to a password manager now.** Fill in SMTP (and IMAP for email-in) in `.env.prod`.
5. Start: `docker compose -f docker-compose.prod.yml up -d --build`
6. Create the first company and admin:
   `docker compose -f docker-compose.prod.yml run --rm migrate python -m app.bootstrap create-tenant "Company" admin@company.com`
7. Open the site, sign in, set up two-step sign-in, then follow OPERATIONS.md section 4 (onboarding).

Ports in use? Set `HTTP_PORT` / `HTTPS_PORT` in the shell before `up` (e.g. `HTTP_PORT=8080`).

## HTTPS choices (`SITE_ADDRESS` in `.env.prod`)

- `mis.company.com`: Caddy gets and renews a free certificate automatically (ports 80 and 443 must reach the server).
- `:80`: plain HTTP. Only on a trusted office LAN, never over the internet (passwords would travel unencrypted).
- LAN with HTTPS: set `SITE_ADDRESS=https://mis.office.lan` and add `tls internal` inside the site block of
  `frontend/Caddyfile`; install Caddy's root certificate on office PCs.

## Everyday operations

| Task | Command (from the project folder) |
|---|---|
| Status | `docker compose -f docker-compose.prod.yml ps` |
| Logs of scheduled jobs | `docker compose -f docker-compose.prod.yml logs -f scheduler` |
| Update to a new version | `git pull` then `docker compose -f docker-compose.prod.yml up -d --build` (schema updates apply automatically) |
| Backup now | `docker compose -f docker-compose.prod.yml exec scheduler python -m app.backup create` |
| Restore test now | `docker compose -f docker-compose.prod.yml exec scheduler python -m app.backup restore-test` |
| Copy backups off the server | `docker compose -f docker-compose.prod.yml cp scheduler:/data/backups ./offsite-backups` then move them elsewhere |

Backups live in the `backups` volume on the same machine: that protects against mistakes, not against losing
the machine. Copy them off-site regularly (and keep the key separately).

## A dedicated server or database for one customer

Some customers (often garments groups or banks) want their data on its own machine or inside their own office.
The same package does that: install one copy per customer, each with its own `.env.prod`, database, storage,
backups and backup key. Nothing is shared with other customers.

1. On the customer's machine (or a VM only for them): follow **First install** above, then create only their company.
2. Prefer one small VM per customer. Two copies on one machine each need their own folder (Docker names the
   project after the folder, so databases and volumes stay apart), but both want ports 80/443: that needs a shared
   front proxy, which this package does not set up.
3. Inside the customer's office without internet: `SITE_ADDRESS=:80` on the office network, SMTP to their mail
   server, AI and WhatsApp left off. Branches without a stable connection can email files (email-in) or use the
   Tally agent, which keeps files in its outbox until the server is reachable.
4. Updates: `git pull` and `up -d --build` in each folder; the schema updates itself.

## Power BI or Excel (data feed)

1. Setup > Data feed: create a key, tick the reports it may read, copy the key (shown once).
2. Power BI Desktop: Get Data > Web > Advanced. URL, for example
   `https://<your server>/api/feed/kpis.csv?date_from=2026-12-01&date_to=2026-12-31`
   (KPIs, up to 92 days) or `.../api/feed/rows.csv?report_type=daily_sales&date_from=...&date_to=...` (rows, up to 366 days).
   Add an HTTP request header `X-Api-Key` with the key. Choose Anonymous access (the key is the credential).
   Excel: Data > Get Data > From Web, the same URL and header.
3. Empty `value` with `status` missing or not_accepted means no accepted file that day: treat it as unknown, not 0.
- A key can only read. Revoke it in Setup when a report or person no longer needs it; every read is in the audit log.

## Turning on AI (Claude)

1. Get an API key: Claude Console (https://platform.claude.com) > API keys. On a server always use a key
   (on your own PC, `ant auth login` also works for trying it out).
2. In `.env.prod`: `AI_ENABLED=true` and `ANTHROPIC_API_KEY=...`, then `docker compose -f docker-compose.prod.yml up -d`.
3. Each company's admin turns it on in Setup > AI features ("On: column names, KPI names and totals only").
- Model: `claude-sonnet-5-6` by default, cheaper than Opus and enough for memos and messages. Set `AI_MODEL` to
  change it: `claude-opus-5-6` for hard handwriting (needs 30-day data retention on the Anthropic account),
  `claude-haiku-5-5` for the lowest cost. Measure accuracy on real memos before switching down.
- What is sent: column headers, field and KPI names, branch codes/names and computed totals. Never file rows,
  people's names or IDs. Every call is in the audit log with its token count; `AI_DAILY_LIMIT` caps calls per company per day and `AI_MONTHLY_LIMIT` (default 3000) per calendar month; Setup shows the use so far.
- What AI does: suggests column mappings (a person saves them), drafts report summaries (every number is checked
  against the report; a draft with an unknown number is replaced by standard text), and turns a question into
  "which KPI, branch and date" (the figure itself is computed from accepted files).

## Turning on WhatsApp

1. Meta Business account > WhatsApp Business Platform: get the phone number ID and a permanent access token.
2. Create a message template and get it approved: header type **Document**, body with two variables, for example
   `{{1}} is ready. {{2}}` (1 = report name and date, 2 = the one-line headline). Note its name and language.
3. In `.env.prod`: `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_TEMPLATE`, `WHATSAPP_LANG`
   (check `WHATSAPP_API_VERSION` against Meta's current Graph API version). Restart.
4. Add numbers in international form (`+8801712345678`) to a report's recipient list, next to emails.
- Meta charges per template message; check their price for Bangladesh first. Until configured, sending only logs.
- If email goes but WhatsApp fails, the report is still marked sent and the error is shown and audited (no double email).

## Notes

- Requirements (Estimate, not measured): 4 CPU, 8 GB RAM, 30 GB disk for a pilot with everything on.
  Rough RAM per part: Whisper voice 2-3 GB, ClamAV 2 GB, Postgres + API + site 1 GB, OCR 0.5 GB.
  Without voice, 2 CPU and 4 GB is enough. On a Linux VPS the containers share the server's RAM directly;
  on Windows/Mac, Docker Desktop gets only part of it (raise `memory=` in `.wslconfig`).
  Check real use with `docker stats` after the first week.
- The API never gets the database owner password; only `db`, `migrate` and `scheduler` read `.env.owner`.
- Never load the demo companies on a server: their logins and password are public in this repo. `app.seed_companies` refuses any database that is not on localhost.
