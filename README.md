# MIS Platform

Research and planning for an MIS Department Intelligence & Automation Platform.
Standalone project: no code or data dependency on any other project.

Current stage: research (see `research/`). No application code yet.

## Phase 1 (MVP), in progress

- **WP1 foundations (done):** multi-company isolation with Postgres row-level security, login, two-factor authentication (TOTP) for admin and approver, five roles, branches, tamper-evident audit log.
- **WP2 submission portal (backend done, UI next):** report types with daily cut-off, web upload (xlsx/xls/csv, macro and zip-bomb checks, raw file stored unchanged by sha256), submitters limited to their own branch, status board (on time / late / **missing** / pending, "4/5 submitted"), once-a-day reminders, email-in through a per-branch secret address.

### Run locally (Windows, PowerShell)
```powershell
Copy-Item .env.example .env        # then change every value
docker compose up -d               # Postgres on port 5433
python -m venv .venv; .venv\Scripts\python -m pip install -r backend\requirements.txt
cd backend
..\.venv\Scripts\python -m app.bootstrap init
..\.venv\Scripts\python -m app.bootstrap create-tenant "Company Name" admin@example.com
..\.venv\Scripts\python -m uvicorn app.main:app --reload   # API docs: http://127.0.0.1:8000/docs
..\.venv\Scripts\python -m unittest -v                     # tests use a throwaway database, mis_test
..\.venv\Scripts\python -m app.jobs remind                  # schedule every 15 min (Task Scheduler / cron)
..\.venv\Scripts\python -m app.email_in poll                # schedule every few minutes when IMAP is set
```

### Next work packages (DEVELOPMENT_ROADMAP.md §3.5)
2. Submission portal UI (Bangla + English submitter page, status board page)
3. Parsing, per-source mapping templates, validation, reject and resubmit
4. Excel/PDF reports, approval state machine, email distribution
5. Upload hardening, backups, pilot onboarding
