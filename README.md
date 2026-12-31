# MIS Platform

An MIS layer for Bangladeshi businesses: branches send their daily files (web, email, Tally connector), the platform checks them, builds approved reports, KPIs and alerts, per ready business model (retail, distributor, garments, restaurant).
Standalone project: no code or data dependency on any other project.

Current stage: MVP built and tested with demo companies; next is pilots with real customers. Research is in `research/`.

**Try it on a new computer:** needs Git, Docker Desktop, Python 3.13 and Node.js (LTS). Follow "Run locally" below; to see demo data, run `seed_companies` and sign in as `mis@shapla-demo.local` / `demo-pass-123`.

## Phase 1 (MVP), in progress

- **WP1 foundations (done):** multi-company isolation with Postgres row-level security, login, two-factor authentication (TOTP) for admin and approver, five roles, branches, tamper-evident audit log.
- **WP2 submission portal (done):** report types with daily cut-off, web upload (xlsx/xls/csv, macro and zip-bomb checks, raw file stored unchanged by sha256), submitters limited to their own branch, status board (on time / late / **missing** / pending, "4/5 submitted"), once-a-day reminders, email-in through a per-branch secret address. Web UI (React + TypeScript + Vite) in Bangla and English: login with two-step sign-in, upload page for branch staff, status board for MIS staff.

### Run locally (Windows, PowerShell)
```powershell
Copy-Item .env.example .env        # then change every value
docker compose up -d               # Postgres on port 5433, PDF renderer on 127.0.0.1:5005
python -m venv .venv; .venv\Scripts\python -m pip install -r backend\requirements.txt
cd backend
..\.venv\Scripts\python -m app.bootstrap init
..\.venv\Scripts\python -m app.bootstrap create-tenant "Company Name" admin@example.com
..\.venv\Scripts\python -m app.seed_companies   # optional demo companies (logins printed at the end)
..\.venv\Scripts\python -m uvicorn app.main:app --reload   # API docs: http://127.0.0.1:8000/docs
..\.venv\Scripts\python -m unittest -v                     # tests use a throwaway database, mis_test
..\.venv\Scripts\python -m app.jobs remind                  # schedule every 15 min (Task Scheduler / cron)
..\.venv\Scripts\python -m app.email_in poll                # schedule every few minutes when IMAP is set
# second terminal:
cd ..\frontend; npm install; npm run dev                    # UI: http://localhost:5180
```

- **WP3 mapping and validation (done):** each report type lists its standard fields (type, required, min/max, block or warn) and key fields. Each branch gets a saved, versioned column mapping (sheet, header row, columns), set up on screen from a preview of its real file, with the data sheet and header row guessed and columns suggested. Every upload is parsed (xlsx/xls/csv, Bengali digits, "1,200", "(300)", DD/MM/YYYY, total rows skipped) and validated (required, type, range, duplicates). Bad files are rejected with Excel row numbers, the branch is emailed in Bangla and English, and the board shows "fix and resubmit". A changed layout goes back to MIS, not to the branch. Accepted rows are stored with their source row number.

- **Master data (done):** products (SKUs) and monthly branch targets uploaded from Excel/CSV with a downloadable template. A file is saved only when it has no errors; rows are added or updated, never deleted, and columns left out of a file keep their values. Report fields can require a known SKU (`"lookup": "sku"`), and report types can carry a qty × price = amount rule (a warning by default, since discounts are common). Master data tab in the UI.

- **WP4 reports and approval (done):** daily sales flash per branch: today, month to date, days reported, monthly target, pro-rata MTD target, achievement %. Decimal arithmetic; a branch without an accepted file shows MISSING or NOT ACCEPTED, never 0. Excel and PDF output, each with the sources (file, sha256, mapping version) behind every figure. PDFs are rendered by WeasyPrint in its own container (`pdf` in docker-compose), which shapes Bangla correctly and is not allowed to fetch any URL; leave `PDF_RENDERER_URL` empty for Excel only. Maker-checker approval: the maker can never approve, approval names the exact file hash, regenerating supersedes a pending version. Only approved reports can be emailed, only to the report type's recipient list; a later correction is sent as REVISED. Reports tab for MIS and approvers.

- **WP5 hardening (done):** login throttling (per email and per address), one-time authenticator codes, stricter macro checks (VBA, Excel 4.0 macro sheets, ActiveX), optional ClamAV scan of every upload (fails closed), security headers, file-level refusals answered to email senders, daily audit-log anchors kept outside the database, encrypted backups (database + raw files) with an automatic restore test. See [OPERATIONS.md](OPERATIONS.md) for schedules, backup rules and the onboarding checklist.

- **Setup screens (done):** Setup tab for admins and MIS officers: report types (name, cut-off, fields, SKU check, unique key, qty × price check), branches (rename, email-in address), and for admins users (add with a generated temporary password, change role or branch, deactivate, new password, reset two-step sign-in). Admins cannot change their own role or access.

- **Stock position report (done):** per branch: SKUs, stock value (SKU master prices), low stock (at or below the master's reorder level), out of stock, negative stock flagged as a data problem, SKUs not in the master, and value change since the branch's previous accepted closing (up to 7 days back). Same approval and distribution workflow; Excel (Stock, Alerts, Sources sheets) and PDF. The Reports tab picks the layout from the report's fields.

## Phase 2, in progress

- **Reconciliation (done):** compare two report types per branch for a date (for example branch sales vs one bank-deposit export from head office). Rule-based matching: exact, within tolerance (Tk and/or %), several records summing to one total; differences and one-sided items become exceptions with links to the source rows. Every exception needs a written explanation; the run is submitted and signed off (or returned with a reason) by a second person; signed-off runs never change. Nothing is written back to any source. Reconciliation tab in the UI.
- **Expected branches per report type:** choose which branches must send each report (e.g. only head office sends the bank export); boards, reminders and reports follow it.

- **KPIs and alerts (done):** versioned KPI dictionary (sum, row count, average, MTD target achievement over a report type's accepted rows), values per branch and company total, thresholds per branch or total (warning or critical) with email lists. A daily job (`python -m app.jobs kpi-alerts`) or "Check alerts now" records each breach once and emails it once. A branch without an accepted file has no value and never triggers an alert. KPI tab for every role except branch submitters.
- **Branch ranking and morning summary (done):** the dashboard ranks branches by on-time files over the chosen period (on time, late, missing, sent back); a branch counts from the day it was added or its first file. Each morning (`SUMMARY_TIME`, default 08:00) the scheduler emails yesterday's summary (files in and missing, KPI alerts, least punctual branches) to the addresses an admin sets in Setup, once per day; empty list = nothing sent.
- **Company data export and deletion (done):** an admin downloads everything the company holds as one zip (Setup): every record as CSV and every stored file, without password, two-step or key secrets. When a company leaves, the operator exports it and deletes it on the server (`python -m app.bootstrap export-tenant` / `delete-tenant`, see OPERATIONS.md): every row and file of that company in one transaction, confirmed by typing the company name, with a receipt (id, time, row counts) in the anchor file.
- **POS sales lines (done):** an optional retail report type for stores with a POS: one row per bill line. The same item twice on a bill is accepted; only a repeated bill + line number is a duplicate. Returns are negative lines; a return keyed with a positive amount is flagged. KPIs: POS net sales, bills (distinct bill numbers), average bill, returned amount.
- **Month close (done):** Setup sets "closed up to" a past date. Files for those dates are then taken only from an admin or MIS officer (recorded in the audit log as a closed-period override); branches, agents and email-in get "ask MIS to send this file".
- **Selling-day calendar (done):** weekly days off (e.g. Friday) and dated holidays (Eid, Victory Day) set in Setup. Target pacing (MTD target, month-end at this pace, need per day, days left) counts selling days only. With none set, every day counts, as before.
- **Party dues ageing (done, distributor):** an optional "Party dues (unpaid invoices)" report, one row per open invoice. The Dues tab buckets each depot's latest accepted file of the last 7 days into 0-30 / 31-60 / 61-90 / 90+ days, per party and per DSR (overdue = older than 30 days). Older files are listed as stale, not mixed in.
- **Order memo without AI (done, distributor):** a typed or spoken order ("মেমো ৪৫, রহিম স্টোর, Bath soap 100 g দুই কেস") is read by fixed rules: product names from the product list, numbers in digits or Bangla words (দুই, আড়াইশো, সাড়ে তিন), rate from the list when not said. No AI cost; when something is not understood and the company allows AI, the AI reads it instead. Whisper is given the product names so it writes them as the list does. The sender still checks every quantity.
- **Message reports never count money twice (done):** confirms for one branch, report and day run one at a time, so two DSRs confirming together both keep their rows. A report with key fields (DSR, memo line) replaces the same key. A report without them (collections, bank deposits, a store's closing) shows the day's earlier rows in the draft, below a line, to fix or remove, and the whole day is sent as one; a send built on an older version of the day (a double tap, an outbox retry, someone else sent meanwhile) is refused with "read again". On WhatsApp, "হ্যাঁ" adds the new rows to the day and "বদলাও" sends them instead of the earlier ones.
- **Field operations, all by fixed rules (done, distributor; Shops & stock tab and the morning email):**
  - *DSRs not reported:* DSRs seen in the last 14 days or with a target this month who sent nothing today; after the DSR sales cut-off each branch is emailed the names once a day.
  - *Beat plan vs visits:* Masters takes the beat plan (branch, DSR, weekday, shop). On the phone the DSR checks in at a shop (time, and location only if the phone allows; nothing is tracked in between; kept as long as files, then deleted). Per DSR: planned, visited, ordered, not visited, visited without an order.
  - *Cash in hand:* cash collections (collections now carry a DSR) minus the new "DSR cash deposits" report, oldest money first, with how many days the oldest money is held.
  - *Exceptions:* a DSR's sales under 70% of the same weekday's average over 4 weeks; returns twice their usual share; shops whose dues grew in 30 days while orders fell by a third.
  - *Scheme claim:* Masters takes schemes (SKU, buy X get Y free, dates, claim rate). The memo's new "Free qty" is checked against what the offer allows; the claim (never more than allowed) downloads as Excel with the memo lines behind it.
  - *Expiry and returns:* the new "Stock by batch and expiry" report flags batches within 60 days of expiry; the new "Damage and expiry returns" report (a photo as evidence when sent as a message) adds up into the return-to-company list, as Excel.
  - Applying the distributor model again adds the new optional fields and reports to a company that already has it; existing fields are never changed.
- **Same as last time (done):** pick a shop and its latest memo opens as a draft with the same products and rates; change the quantities, write the new memo number, send.
- **My day (done):** a DSR picks their name and sees today's memos, this month's sales and the overdue invoices to collect (from the party dues report).
- **Credit limit warning (done):** Masters takes a parties file (branch, party, credit limit). While a sender checks an order memo draft, and in the WhatsApp reply, a shop whose dues plus this order pass its limit, or that has dues older than 60 days, is flagged. It warns; delivering is the depot's decision.
- **DSR targets and what to offer next (done):** Masters takes monthly DSR targets; My day shows the achievement, and the amount per remaining selling day (holiday calendar). It also lists the DSR's shops with the branch's most widely bought products they have never ordered.
- **Shops & stock tab (done):** regular shops (3+ order days in 90) that have not ordered for twice their usual gap (at least 10 days), and products whose closing stock lasts 7 days or less at the last 14 days' order rate, with a reorder quantity for 14 days. Both also appear in the morning summary email.
- **Phone app and offline (done):** the portal installs on a phone's home screen (PWA). With no network, a message, photo or recording is kept on the phone and opened again later; a report already confirmed is sent by itself when the network is back. The phone must have been signed in while online (sign-in is per session).
- **Reports by WhatsApp (built, needs a Meta account):** a branch user whose WhatsApp number is set in Setup sends text, a memo photo or a voice note to the company number; the system replies with what it read and saves it only after "হ্যাঁ". The webhook checks Meta's signature (WHATSAPP_APP_SECRET); other numbers get one short answer. Tested with a fake Meta only.

- **Statistical signals (done, from Phase 3, no AI):** each branch's KPI value (sum, count, average) is compared with its own last 8 weeks, using the same weekday when there are at least 4 of them, else recent days (at least 7). Modified z-score from median and MAD, flagged beyond 3.5, so one odd day in the history does not distort it. Shown as "unusually high/low" with the usual value; a signal to check, never an automatic action.
- **Deployment package (done, from Phase 3):** `docker-compose.prod.yml` runs the database, schema setup, API, PDF renderer, a built-in scheduler (reminders, email-in, KPI alerts, anchors, nightly encrypted backup, monthly restore test) and Caddy with automatic HTTPS. Secrets come from `python deploy/make_env.py`. See [DEPLOY.md](DEPLOY.md).

- **Tally connector (done):** a standard-library agent for the Tally PC ([connectors/tally](connectors/tally/README.md)) reads the day's sales vouchers and closing stock from TallyPrime's XML server and uploads them with a branch-scoped API key; an outbox keeps files through internet or power cuts. In MIS, keys are created and revoked in Setup (shown once, stored hashed, upload-only for one branch and the listed reports). Uploads go through the same checks, reports, KPIs and reconciliation as any file. Verified end to end against a stand-in Tally server; not yet against a real TallyPrime. Each upload carries a manifest (sha256, row count, column total) that MIS checks, and an idempotency key so a retry never counts twice; the agent reports every run, Setup shows each agent's version, last run and error, and admins are emailed when an agent has sent nothing successfully for its silent time (default 26 hours). Agents older than 1.1 keep working without these.
- **Paper layouts: photos read without AI (done):** a company's printed invoice, memo or challan layout is marked once in Setup (drag boxes on a sample photo: single values with their printed labels, the table's rows and columns, where the table ends). Later photos of that form go to our own OCR service (`ocr/`: OpenCV matches and straightens the photo onto the sample, Tesseract reads Bangla and English, cell by cell with grid lines removed), with no AI cost and the photo never leaving the server. The usual checks run and the sender confirms; AI reads the photo only when no layout matches or a check fails, and only if the company allows AI. Measured on the 24 synthetic samples (`D:\MIS-Samples\synthetic\test_run\layout_ocr_2026-12-28.txt`): printed challans 66/100 fields right (clean and tilted ones fully right; blur and shadow hurt the header lines), handwriting-style memos 62/217. So: good for printed forms, not for handwriting; wrong numbers are mostly caught by the amount and total checks, wrong product codes by the product list.
- **General agent (done):** for other ERPs ([connectors/agent](connectors/agent/README.md)): a scheduled export file, a read-only web API (OData/REST, with paging) or a fixed SQL file on read-only views, pinned by sha256 so only the query IT reviewed runs, on a read-only connection with a row cap. Secrets are encrypted with Windows DPAPI. A company key ("All branches") lets one agent next to a central ERP send every branch's rows, split by a `branch` column. One-page docs: [connector pipeline](docs/CONNECTOR_PIPELINE.md), [data agreement template](docs/DATA_CONTRACT_TEMPLATE.md), [integration cheat sheet](docs/INTEGRATION_CHEAT_SHEET.md). Tested with SQLite and a stand-in OData server; not yet against a real ERP or SQL Server.

- **Small improvements:** reconciliation Excel export (who prepared, submitted and signed off; every item with its explanation and source rows), "send a test email to me" for admins to check SMTP, a QR code for two-step sign-in setup, and every page remembers the last chosen report.

- **WhatsApp distribution (done):** approved reports go to WhatsApp numbers in the recipient list through Meta's Cloud API (PDF as a document with an approved template). Dry-run until configured (DEPLOY.md).

## Phase 3: constrained AI (done)

Claude (Anthropic SDK, `claude-sonnet-5-6` by default, `AI_MODEL` to change), off until the server enables it and a company's admin turns it on. Only column names, KPI names and computed totals are sent, never rows; every call audited and capped per company per day (`AI_DAILY_LIMIT`) and per calendar month (`AI_MONTHLY_LIMIT`, default 3000).
- **Mapping suggestions** on the format screen (fills only empty choices; a person saves).
- **Report summary drafts** in Bangla or English; every number must appear in the report's figures (dates checked whole), else standard text is used. Included in the report email, labelled.
- **Ask tab:** a question in Bangla or English becomes "KPI, branch, date"; the figure is computed by code and labelled Verified with its source.
- **Setup guide:** Setup opens as a step-by-step guide while any step is open: business model, branches (Excel import), senders (Excel import, admin), product list and targets, each branch's file format (it lists the branch and report pairs still without one), first accepted file, an approver, recipients and a schedule. Each step shows the normal setup section or a button to the page that does it, and ticks itself off from the same progress check; "All settings" shows the full page.
- **Distributor tools:** target pacing (month-end at this pace, and the amount needed per remaining day) on the flash report and the KPI page; a DSR leaderboard on the dashboard (sales, strike rate, lines per call, and a flag when a DSR's latest day is far from their own usual day); a warning when a memo number was already sent in another file within 90 days, or the same photo or recording was confirmed before; on the confirm screen, red cells failed a check and yellow cells were hard to read or said in words, so the sender looks at those first; a monthly MIS pack (branches, people, reporting discipline) as an approved Excel and PDF report.
- **Report by message or photo:** on the upload page a sender writes the report the way they would say it on the phone, or adds up to 4 photos of a memo. The AI picks the report type and fills its fields; the normal checks run on the draft; values not written as digits are highlighted; the sender corrects and confirms, and only then is it saved as a normal submission (channel `chat`, photos kept as evidence). Needs the company's AI mode "content" (Setup), which also allows the sender's own message or photo to be sent to the AI service. Not yet tested on real handwritten Bangla memos; voice and WhatsApp come later.

## Dashboard, data feed and templates (done)

- **Dashboard tab:** every KPI as a card (latest value and a trend line), and per branch with a table view. A day with no accepted file is a gap in the line, never 0.
- **Data feed for Power BI / Excel / Looker Studio:** read-only CSV (`/api/feed/kpis.csv`, `/api/feed/rows.csv`) with a feed key that reads only the report types it lists. Every read is audited. Setup in DEPLOY.md.
- **Templates:** daily production (line-wise target, produced, rejected; rejected > produced is refused) and daily headcount per department (totals only, no names or IDs; present + absent + leave must equal on roll). Each comes with its KPIs, including the new **ratio** KPI (sum of one field ÷ sum of another, weighted correctly in the total).

## Automatic reports and audit log screen (done)

- **Automatic run** (Reports tab): per report, a time and "today's / yesterday's" date. The scheduler builds the report then (every 5 minutes it checks what is due), emails the approvers, and the run waits for approval like any other; nothing goes out before a person approves. It is skipped when a report for that date already exists; a calculation error is recorded once in the audit log, a PDF renderer outage is retried. Manual: `python -m app.jobs auto-reports`.
- **Audit log tab** (admins): filter by action, person (or `system`) and dates, page back through history, open the details of any entry, download CSV (the export itself is audited), and check the hash chain in one click.
- The app no longer shows the sign-in page when the server is briefly unreachable; it says so and retries.

## Area managers: branch-scoped viewers (done)

An admin can limit a viewer to some branches (Setup > Users). That person then sees only those branches on the status board, KPIs, dashboard, alerts and AI answers, and **totals are computed over their branches only** (achievement uses their branches' targets). Company-wide reports and reconciliations are hidden from them. This is enforced by restrictive row-level security policies in PostgreSQL (`app_branch_scope()`), not by filters in each page, so a page added later is covered too. Scheduled jobs and data feeds run without a user and are unaffected. Only viewers can be scoped; changing the role removes the scope.

## Setting up a new company (done)

- **Getting started** (top of Setup): eight steps from an empty company to the first automatic report (branches, report types, senders, each branch's file format, first accepted file, a second person who can approve, recipients, automatic run). Each ticks itself from the real data.
- **Import from Excel**: many branches (admin or MIS officer) or users (admin) from one file, with a template. All or nothing with row numbers, like master data. Existing branches get the new name; existing users, and other companies' users, are never changed. New users' temporary passwords are shown once, as a CSV to download.

## Demo companies

`python -m app.seed_companies` (from backend/) builds one **fictional** company per business MIS model, with about two months of history, by applying the model and sending every file through the real pipeline (stored, mapped, validated, audited; some late, rejected and re-sent, or missing):

| Company | Model | Domain | What it shows |
|---|---|---|---|
| Shapla Supershop Ltd (Demo) | retail | `shapla-demo.local` | 8 stores sending the daily store closing in 3 layouts (Excel with a title row, Bangla CSV with Bangla digits, POS export), closing stock, head-office bank deposits and the cash-vs-bank reconciliation, an area manager limited to the Dhaka stores |
| Sobuj Distribution Ltd (Demo) | distributor | `sobuj-demo.local` | 4 depots: DSR sales (one depot's strike rate drops for a week), collections, depot stock |
| Nodi Apparels Ltd (Demo) | garments | `nodi-demo.local` | 3 units: line production with QC (a bad quality week at one unit), department headcount |
| Annapurna Dine Ltd (Demo) | restaurant | `annapurna-demo.local` | 5 outlets: daily closing, food cost and wastage (a wastage spike at one outlet) |

Logins: `admin@`, `mis@`, `approver@`, `md@` and the branch users of each domain, password `demo-pass-123` (or `DEMO_PASSWORD`). Admins and approvers set up two-step sign-in on first login. Never run it against a real customer database or on a server: it refuses any database that is not on localhost.

## Business MIS models

One platform for many kinds of business: in Setup a company picks its **MIS model** (more than one for a group), and the report types its branches send, their checks, KPIs, daily reports and reconciliations are added. Four models so far: retail chain / supershop, FMCG distributor, garments factory, restaurant chain. Design, fields and sources: `docs/MIS_MODELS.md`. Every model gets the **daily summary** report (all its KPIs per branch, Excel and PDF, missing never 0); KPIs can also be **per** (e.g. average bill = net sales ÷ bills). Reports are submitted by platform upload or email; WhatsApp intake follows once a Meta Business account exists.

### Phase status

| Phase | Code | Still needs |
|---|---|---|
| 0 Validation | Kit in `phase0/` | Interviews, real sample files, paid pilots or LOIs (founder work) |
| 1 MVP | Done, incl. retention (default 90 days), revised reports with changes, first sign-in password change, off-site backup copy, onboarding guide (`ONBOARDING.md`), Bangla user guide (`docs/USER_GUIDE_BN.md`), DPA and privacy drafts (`docs/legal/`) | A server in Bangladesh; counsel review of the legal drafts; 3 design partners using it for 4 weeks |
| 2 Reconciliation, KPIs, connector | Done (Tally connector, WhatsApp) | Real TallyPrime, Meta account, paying customers |
| 3 Constrained AI, deployment | Done; dedicated server per customer is a deployment mode (DEPLOY.md) | An Anthropic API key; measuring how often AI mapping suggestions are accepted |
| 4 HR and enterprise | Not built on purpose | Person-level attendance only after counsel signs off on Act 63/2026 duties and a customer needs it; SSO/SCIM and SOC 2/ISO only for an enterprise contract |
