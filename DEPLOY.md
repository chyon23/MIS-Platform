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
| `scheduler` | reminders, email-in, KPI alerts, audit anchors, nightly encrypted backup, monthly restore test | no |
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

## Notes

- Requirements: 2 CPU, 4 GB RAM, 20 GB disk is enough for a pilot (Estimate). Add about 2 GB RAM for ClamAV.
- The API never gets the database owner password; only `db`, `migrate` and `scheduler` read `.env.owner`.
- Demo data (for a trial install only, never with real customers):
  `docker compose -f docker-compose.prod.yml run --rm migrate python -m app.seed_demo`
