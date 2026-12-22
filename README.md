# MIS Platform

Research and planning for an MIS Department Intelligence & Automation Platform.
Standalone project: no code or data dependency on any other project.

Current stage: research (see `research/`). No application code yet.

## Phase 1 (MVP), in progress

Work package 1, foundations, is done: multi-company isolation with Postgres row-level security, login, two-factor authentication (TOTP) for admin and approver, five roles, branches, and a tamper-evident audit log.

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
```

### Next work packages (DEVELOPMENT_ROADMAP.md §3.5)
2. Submission portal, email-in, expected-file manifest, reminders, status board
3. Parsing, per-source mapping templates, validation, reject and resubmit
4. Excel/PDF reports, approval state machine, email distribution
5. Upload hardening, backups, pilot onboarding
