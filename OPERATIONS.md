# Operations and pilot onboarding

How to run MIS Platform safely for a design partner. Commands run from `backend/` with the project venv
(`..\.venv\Scripts\python` on Windows).

## 1. Scheduled jobs

| Job | Command | When | Why |
|---|---|---|---|
| Reminders | `python -m app.jobs remind` | every 15 min | email branches that missed the cut-off (once per day) |
| Automatic reports | `python -m app.jobs auto-reports` | every 5 min | build scheduled reports that are due, email approvers (once per report and day) |
| Email-in | `python -m app.email_in poll` | every 5 min, if IMAP is set | pick up files sent by email |
| KPI alerts | `python -m app.jobs kpi-alerts` | after the day's last cut-off, and again later | email new threshold breaches (each once) |
| Audit anchor | `python -m app.jobs anchor` | daily | write each company's audit-log head outside the database |
| Anchor check | `python -m app.jobs verify-anchors` | weekly | exit code 1 if any audit row was rewritten or removed |
| Backup | `python -m app.backup create` | nightly | encrypted database dump + all raw files; a second copy to `BACKUP_OFFSITE_DIR` if set |
| Retention | `python -m app.jobs purge-files` | daily 03:00 | delete raw uploaded files past each company's retention period (figures, reports and audit stay) |
| Restore test | `python -m app.backup restore-test` | monthly, and after every upgrade | proves the backup can be restored; result appended to `backups/restore-tests.jsonl` |

With the production compose (DEPLOY.md) the `scheduler` container runs all of these itself; the table is for
running without it. On Windows, create each with Task Scheduler ("Start a program": the venv's `python.exe`, arguments as above,
"Start in": the `backend` folder). On Linux use cron. A failed job should alert someone: check exit codes.

## 2. Backups: rules that matter

- Create the key once with `python -m app.backup keygen` and put it in `.env` as `BACKUP_KEY`.
- **Keep a copy of the key off this server** (password manager or sealed paper). Without it, backups cannot be read.
- **Keep copies of `backups/` off this server too** (another machine, cloud storage). Key and backups must not travel together.
- Targets from SECURITY_AND_GOVERNANCE.md: lose at most 24 hours of data (RPO), be back within 8 hours (RTO).
  A nightly backup meets the RPO only if it actually runs: check `restore-tests.jsonl` every month.
- To restore for real: decrypt the newest backup, `pg_restore` the `db.dump` into an empty database, copy
  `storage/` back to `STORAGE_DIR`, run `python -m app.bootstrap init` (re-applies grants), then `verify-anchors`.

## 3. Security settings to check before a pilot

- `.env` holds real secrets: random owner/app passwords, `TOKEN_SECRET` (48+ random characters), `BACKUP_KEY`.
- Serve the app over HTTPS only, behind a reverse proxy (Caddy or nginx). Run uvicorn with `--proxy-headers`
  and `--forwarded-allow-ips` set to the proxy, so login throttling sees real client addresses.
- Database and PDF renderer listen on `127.0.0.1` only; do not expose ports 5433 or 5005.
- Optional ClamAV: add a `clamav/clamav` service to docker-compose (needs about 2 GB RAM for signatures), publish
  3310 on 127.0.0.1, set `CLAMD_HOST=127.0.0.1`. While it is down, uploads are refused (fail closed).
- Admins and approvers must turn on two-step sign-in at first login. Each authenticator code works once.
- 5 failed sign-ins for one email (or 30 from one address) within 15 minutes block further tries for 15 minutes.
- Lost phone: an admin uses "Reset two-step" in the Setup tab; an admin cannot reset, demote or deactivate themself.

## 4. Onboarding a design partner (target: 10 person-days or less)

1. **Before day 1:** NDA and LOI signed (phase0/LOI_TEMPLATE.md); confirm only sales/stock data, no HR or ID data.
2. **Company and admin:** `python -m app.bootstrap create-tenant "Company" admin@company.com`; admin sets up two-step sign-in.
3. **Branches, users, report types (Setup tab):** add branches, one submitter per branch, an MIS officer and an
   approver (never the same person as the MIS officer). Hand each temporary password over in person or by phone.
   Set `INTAKE_INBOX` (e.g. `mis@company.com`) so the Setup tab shows each branch's email-in address.
4. **Report fields and rules (Setup tab):** field types, required, min/max, "must be in SKU list", unique key,
   and the qty × price check.
5. **Master data:** upload SKU list and this month's targets from the Master data tab (templates provided).
6. **Formats:** ask each branch for one real file; set its format once on the mapping screen.
7. **Recipients:** set the report's recipient list (admin, Reports tab).
8. **Parallel run (1–2 weeks):** the old manual report and ours side by side; compare totals daily; log every difference.
9. **Go live:** branches stop sending to WhatsApp; measure minutes saved against the Phase 0 baseline.

Record onboarding hours per step: it is the main input to pricing and the Phase 1 exit criteria.

## 5. When a company leaves: export, then delete

1. `python -m app.bootstrap list-tenants` gives the company id.
2. `python -m app.bootstrap export-tenant <id> <file.zip>` and hand the zip to the customer (or the admin downloads it
   in Setup > Your company's data). It holds every record as CSV and every stored file, without secrets.
3. `python -m app.bootstrap delete-tenant <id>` asks for the exact company name, then removes every row and file of
   that company in one transaction. A receipt (id, time, row counts, no company data) is appended to the anchor file.
4. Backups taken before the deletion still hold the data until they rotate out; tell the customer the date that happens.
On a server run these inside the `migrate` container (`docker compose -f docker-compose.prod.yml run --rm migrate ...`).
