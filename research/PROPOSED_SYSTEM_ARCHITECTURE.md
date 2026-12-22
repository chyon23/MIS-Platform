# Proposed System Architecture — MIS Department Intelligence & Automation Platform

- **Research date:** 2026-12-22
- **Author role:** Automation Technology Research Agent (draft for consolidation by the main agent)
- **Status:** Proposal only. No packages installed, no application code written.

## Scope

Technology choices for a multi-user, multi-company (multi-tenant) web platform that:

1. ingests departmental Excel / CSV / Google Sheets / ERP exports;
2. validates, cleans, de-duplicates and reconciles them;
3. computes KPIs **deterministically** (no LLM in the numbers path);
4. generates Excel/PDF reports on schedules;
5. shows dashboards;
6. routes every report through **human approval** before distribution (email / WhatsApp);
7. offers an AI assistant that answers natural-language questions over **authorised** data only.

Covered: backend, background jobs and scheduling, frontend, database and multi-tenancy, data processing, Excel/PDF, validation, workflow automation (n8n and orchestrators), analytics/BI embedding, AI/NL-to-SQL guardrails, deployment (incl. offline-capable for Bangladesh SMEs).

Evidence labels used below: **[Fact]** = stated in official docs/licence text (cited); **[Vendor claim]** = a vendor's own marketing/performance statement; **[Independent]** = third-party source; **[Rec]** = this agent's recommendation; **[Unverified]** = not re-checked against a primary source in this pass.

## Summary

- **Core stack**: Python 3.11+ / FastAPI, React 18 + TypeScript + Vite + Tailwind, PostgreSQL, Redis, Docker Compose. Mature, well documented, and familiar to the developer, which lowers learning risk. **[Rec]**
- **Multi-tenancy:** one PostgreSQL database, shared schema, `tenant_id` on every business row, enforced by **Postgres Row-Level Security with `FORCE ROW LEVEL SECURITY`** and a non-owner, non-`BYPASSRLS` application role. Schema-/DB-per-tenant only for enterprise customers who demand it. **[Rec]** grounded in [9].
- **Jobs:** start with a **Postgres-backed queue (procrastinate, MIT)** — it supports periodic tasks, retries and async, and needs only PostgreSQL 13+ [10]. Avoids a second stateful system for job durability. Celery is the fallback if scale demands it, but Celery officially **does not support Windows** [12], which matters for on-prem SME installs.
- **Data processing:** **Polars** (+ **fastexcel/calamine** reader) for ingestion and cleaning; **DuckDB** for ad-hoc analytical SQL on files; **SQLAlchemy** for the transactional app model; **Pandera** for dataframe validation; **Pydantic** for API/config validation. **XlsxWriter** for report output; **WeasyPrint** (BSD) for HTML→PDF.
- **Automation:** **custom Python workflows** on the job queue. **Do not embed n8n** in a SaaS where customers configure automations — the Sustainable Use License forbids it [1][2]. Temporal/Prefect/Dagster/Airflow are overkill for the MVP.
- **Analytics:** MVP ships only a submission status board and a simple summary page; customers' own **Power BI/Looker** connect to read-only views (see DEVELOPMENT_ROADMAP.md §3.2). Richer custom React dashboards (charts + grid) come later if demand shows. Offer **Power BI export/connector** rather than Power BI Embedded (capacity cost; per-viewer Pro licences in some modes) [6]. **Superset (Apache-2.0)** [13] is the safest optional self-hosted BI add-on; **Metabase OSS is AGPL** — embedding needs AGPL compliance, the "Powered by Metabase" embedding licence, or a paid plan [4][5].
- **AI:** provider-agnostic LLM gateway; tool-calling agent restricted to **read-only role + allow-listed semantic views + sqlglot AST checks + row limits + RLS** — the LLM never sees credentials, never writes, never computes the official KPI numbers.
- **Deployment:** same Docker Compose bundle runs on (a) a single office PC/mini-server (offline-capable, LAN-only), (b) private cloud VM, (c) multi-tenant SaaS.

---

## 1. Context: standalone project

This platform is a new, independent project with no code or data dependency on any existing system. The stack below is chosen for maturity, documentation, hiring pool in Bangladesh and developer familiarity with Python/FastAPI and React. Attendance data enters like any other source: through file exports or a connector from whatever attendance system (biometric devices, face-recognition systems, HRM software) a customer already uses. **[Rec]**

---

## 2. Backend

### 2.1 Web framework

| Option | Strengths | Weaknesses | Fit |
|---|---|---|---|
| **Python + FastAPI** | Already used by developer; async; Pydantic models give typed request validation and OpenAPI out of the box; same language as the data stack (Polars/Pandas/DuckDB) | Fewer batteries (admin UI, auth, migrations are add-ons: SQLAlchemy + Alembic) | **Recommended** |
| Python + Django (+ DRF) | Built-in admin, auth, ORM, migrations; mature multi-tenant ecosystem; procrastinate has Django integration [10] | Second framework to learn; sync-first ORM; heavier | Good alternative if back-office admin screens dominate |
| Node.js (NestJS/Express) | One language front + back | Data processing ecosystem (Excel, dataframes, validation) far weaker than Python's; would need a Python sidecar anyway | Not recommended |

**[Rec]** FastAPI. The data-heavy core (ingest, clean, reconcile, KPI, Excel/PDF) is Python-native; splitting languages adds cost with no benefit.

### 2.2 Background processing & scheduling

| Option | Broker / store | Scheduling | Status / caveats | Fit |
|---|---|---|---|---|
| **procrastinate** | PostgreSQL 13+ | Periodic tasks built in; retries; sync + async; Django integration [10] | MIT [10] | **MVP pick** — one fewer stateful service; jobs are transactional with app data |
| Celery | Redis / RabbitMQ (feature complete); others experimental [12] | Periodic (interval/crontab) via beat [12] | **No official Windows support** [12]; operationally heavier | Scale-out option later |
| RQ | Redis | Via add-on scheduler | [Unverified] | Simple, but Redis-only durability |
| Dramatiq | Redis / RabbitMQ | Needs external scheduler | [Unverified] | Good, but no advantage over procrastinate here |
| Arq | Redis | Cron built in | **"In maintenance only mode"** per README [11] | Avoid for new project |
| APScheduler | In-process / DB job store | Cron/interval | [Unverified] Not a distributed queue; risk of double-firing with multiple API replicas | Only for single-node prototype |

**[Rec]** procrastinate for both jobs and schedules (per-tenant report schedules stored in a `report_schedules` table; a single periodic "dispatcher" task enqueues due jobs). Keep job handlers idempotent (keyed by `tenant_id + schedule_id + period`) so retries never double-send a report. Redis is used for caching/rate-limits.

---

## 3. Frontend

| Concern | Recommendation | Justification |
|---|---|---|
| Framework | **React 18 + TypeScript + Vite + Tailwind** | Already in use; mainstream; strong hiring pool in Bangladesh [Unverified — see BANGLADESH_MARKET_ANALYSIS.md] |
| Server state | TanStack Query [Unverified] | Caching, retries, background refetch for dashboards |
| Data grid | **AG Grid Community (MIT)** for MVP [25] | Free for production. **Caveat [Fact]:** row grouping, pivoting, **Excel export**, aggregation, clipboard, set filters are **Enterprise-only** [25]. Do Excel export server-side (XlsxWriter) instead. Alternative: TanStack Table (headless) [Unverified]. |
| Charts | Apache ECharts or Recharts [Unverified licences — both believed permissive; confirm before adoption] | KPI cards, trend lines, bar/stacked charts cover ~all MIS reports |
| Forms / validation | React Hook Form + Zod [Unverified] | Mirror server-side Pydantic schemas |
| i18n | Bangla + English from day one | Bangladesh SME target |

**[Rec]** Avoid buying AG Grid Enterprise in the MVP; grouping/pivot is done in SQL/Polars on the server and rendered as flat tables.

---

## 4. Database & multi-tenancy

### 4.1 PostgreSQL vs SQLite

| | PostgreSQL | SQLite |
|---|---|---|
| Concurrency (many users, workers) | Full MVCC, many writers | Single writer |
| Row-Level Security | **Yes** [9] | No |
| Job queue in-DB (procrastinate) | Yes [10] | No |
| Ops footprint | One container (already used) | Zero |
| Verdict | **Use for MVP and beyond** | Only for unit tests / throwaway spikes |

**[Rec]** PostgreSQL from day one. The developer already runs it in Docker; SQLite would force a migration exactly when tenancy and security matter. DuckDB (in-process) covers the "lightweight local analytics" need SQLite might otherwise fill.

### 4.2 Multi-tenancy models

| Model | Isolation | Cost / ops | Migrations | Cross-tenant analytics (platform-level) | Fit |
|---|---|---|---|---|---|
| **Shared schema + `tenant_id` + RLS** | Logical, DB-enforced | Lowest | One migration run | Easy | **Default** |
| Schema-per-tenant | Stronger namespace separation | Medium; catalog bloat at hundreds of tenants | N runs | Harder | Mid-size customers wanting separation |
| Database-per-tenant (or dedicated install) | Strongest; separate backups/keys | Highest | N runs | Hardest | Enterprise / regulated / on-prem |

**RLS facts that drive the design [Fact, 9]:**
- Superusers and roles with `BYPASSRLS` **always bypass** RLS.
- Table owners normally bypass RLS unless `ALTER TABLE … FORCE ROW LEVEL SECURITY`.
- With RLS enabled and no policy, access is **default-deny**.

**[Rec] Implementation rules:**
1. Migrations run as `mis_owner`; the API and workers connect as `mis_app` (not owner, no `BYPASSRLS`). Set `FORCE ROW LEVEL SECURITY` anyway.
2. Every request/job opens a transaction and runs `SET LOCAL app.tenant_id = '<uuid>'` (transaction-scoped, safe with connection pooling); policies use `tenant_id = current_setting('app.tenant_id')::uuid`.
3. A separate `mis_ai_ro` role (read-only, RLS-subject, `SELECT` only on allow-listed views) for the AI assistant (§9).
4. Automated test: for every tenant-scoped table, assert a query with tenant A's context returns zero rows of tenant B.
5. Keep the code path identical for "dedicated DB" deployments, so an enterprise customer is just a different connection string.

### 4.3 Core data model (logical)

`tenants`, `users`, `memberships(role)`, `data_sources`, `uploads` (raw file, hash, uploader), `import_runs`, `validation_issues`, `staging_*` (raw rows, typed loosely), `canonical_*` (sales, inventory, attendance, expenses, collections…), `kpi_definitions` (versioned, deterministic SQL/Polars expression), `kpi_values`, `report_templates`, `report_schedules`, `report_runs`, `approvals`, `distributions`, `audit_log` (append-only).

Raw uploads are immutable; every number in a report traces back to `import_run → upload → row`.

---

## 5. Data processing

### 5.1 Engines — when each fits

| Tool | Use it for | Don't use it for | Licence |
|---|---|---|---|
| **Polars** | Ingest/clean/normalise branch files; column mapping; dedupe; joins for reconciliation. Default Excel engine is **calamine**, "dramatically faster" than openpyxl/xlsx2csv per Polars docs [15] (**[Vendor claim]** — no independent benchmark checked) | Writing formatted Excel | MIT [Unverified] |
| **Pandas** | Interop with libraries that only speak pandas; analyst familiarity. `read_excel` supports a `calamine` engine; docs (pandas 3.1.2) say the default for xlsx will move from openpyxl to calamine in a future version [16] | New core pipeline code (Polars is the primary) | BSD [Unverified] |
| **DuckDB** | SQL over files/dataframes in-process; reconciliation queries; offline analytics. Excel extension reads **and writes `.xlsx`**, but **not `.xls`**, infers types mostly as DOUBLE/VARCHAR from the first data row, row cap 1,048,576 by default [17] | Transactional multi-user app state | MIT [Unverified] |
| **SQLAlchemy (+ Alembic)** | App model, migrations, tenant-scoped sessions | Heavy dataframe transforms | MIT [Unverified] |

**[Rec]** Polars for pipelines, DuckDB for ad-hoc/reconciliation SQL, PostgreSQL as the system of record, SQLAlchemy for the app. Pandas only at library boundaries.

### 5.2 Excel / Sheets I/O

| Need | Library | Notes |
|---|---|---|
| Fast read of .xlsx/.xls/.xlsb | **fastexcel** (Rust, calamine + Arrow; MIT) → Polars/pandas/Arrow [14] | Read-only [14] |
| Read cell styles / merged headers / formulas in messy templates | openpyxl | Slow fallback [15]; needed for "header on row 4, merged cells" branch files |
| Write formatted report workbooks | **XlsxWriter** [Unverified] | Write-only; formats, charts, conditional formatting |
| Google Sheets | Google Sheets API via service account / OAuth per tenant [Unverified scope details] | Treat as just another source adapter; CSV export as fallback |
| `.xls` (legacy) | calamine via fastexcel/pandas [14][16] | DuckDB cannot read `.xls` [17] |

### 5.3 Validation

| Layer | Tool | Role |
|---|---|---|
| API payloads, config, mapping definitions | **Pydantic** | Typed request/response, tenant config |
| Dataframe content (types, ranges, uniqueness, referential checks) | **Pandera** (MIT; pandas, Polars, Ibis, PySpark backends; `lazy=True` collects *all* failures into one report) [19] | Produces the "validation issues" list shown to the MIS user before data is accepted |
| Data quality suites / docs | Great Expectations [Unverified] | Heavier; consider for enterprise tier only |

**[Rec]** Pydantic + Pandera. Lazy validation [19] maps exactly onto the UX need: "show every problem in this branch file at once, not the first error."

### 5.4 PDF generation

| Option | How | Pros | Cons |
|---|---|---|---|
| **WeasyPrint** (BSD) [20] | HTML/CSS → PDF, own layout engine, no browser | Same Jinja/HTML templates as web; pagination-aware CSS; small | Needs Pango; on Windows needs MSYS2 for library use [21] → run it in the Linux container |
| ReportLab | Programmatic canvas | Fine control | Separate templating model [Unverified licence split open-source vs commercial] |
| Playwright (headless Chromium) | Render the actual dashboard page to PDF | Pixel-identical to UI, JS charts render | Heavy (browser in container), slower [Unverified] |

**[Rec]** WeasyPrint inside the Docker worker image for tabular/branded reports; charts pre-rendered server-side as SVG. Add Playwright later only if "PDF of the live dashboard" is demanded.

---

## 6. Workflow automation

### 6.1 n8n licence — decisive facts

- **[Fact]** n8n is under the **Sustainable Use License**: use/modify "only for your own internal business purposes or for non-commercial or personal use"; distribution only "free of charge for non-commercial purposes"; `.ee` files require an Enterprise licence [1].
- **[Fact, n8n FAQ]** Allowed: running pre-built workflows invisibly as a backend engine where users neither access the n8n UI nor configure workflows; consulting/building workflows for clients on your own instance; installing on a client's server (without hosting) [2].
- **[Fact, n8n FAQ]** Not allowed: hosting n8n as a service where clients build workflows; embedded workflow builders even with a custom UI ("who controls the workflow logic" is the test); automation-as-a-service; white-labelling [2].
- **[Fact, n8n FAQ]** Shipping n8n bundled in a paid, customer-hosted product "may sit in gray territory"; n8n advises contacting license@n8n.io [2]. n8n documents an **OEM deployment** path under an OEM agreement [3].

**Implication [Rec]:** a product whose selling point is "MIS teams configure their own report automations" **cannot** embed community n8n. It would need a commercial OEM agreement [3] (price not published; [Unverified]). Using n8n *internally* (e.g., the vendor's own ops) is fine.

### 6.2 Options compared

| Option | Licence | Infra | Fits MIS use case? |
|---|---|---|---|
| **Custom Python workflows on procrastinate** | MIT [10] | None extra | **Yes** — MIS flows are a small, fixed set of step types (ingest → validate → transform → KPI → render → approve → distribute). A declarative per-tenant config (YAML/JSON stored in DB) drives them. |
| n8n (embedded) | SUL [1] | Node service | Only with OEM licence [3]; otherwise licence breach for customer-configured flows [2] |
| Temporal | MIT [22] | Separate server cluster + DB [Unverified details] | Durable long-running workflows; overkill for MVP; consider if approval waits span days at large scale |
| Prefect | Apache-2.0 [23] | Server + DB | Data-pipeline orchestration; useful later for enterprise ETL |
| Dagster | Apache-2.0 [24] | Webserver + daemon + DB | Asset-centric data platform; overkill |
| Airflow | Apache-2.0 [Unverified] | Scheduler + webserver + DB + workers | Heaviest; batch ETL for data teams, not end-user MIS |

**[Rec]** Custom workflows. Model the **approval step as data** (a `report_runs.status` state machine: `generated → pending_approval → approved/rejected → distributed`), not as a long-running workflow process — that removes the main reason to adopt Temporal.

---

## 7. Analytics / dashboards

| Option | Licence / cost | Multi-tenant embedding | Verdict |
|---|---|---|---|
| **Custom React dashboards** | Own code | Native — same RLS path as the rest of the app | **MVP** |
| Power BI Embedded | Requires capacity (A, EM, P or F SKU) for production [6]. "App owns data" (embed for customers): **no end-user licence** required [6]. "User owns data": SKUs below F64 need **Pro/PPU per viewer** [6]. A SKUs billed hourly, can pause [6]. F8 ≙ A1 [6]. | Via service principal + embed tokens | Later, enterprise-only add-on |
| Apache Superset | Apache-2.0 [13]; has an embedded SDK directory [13] | RLS/guest tokens [Unverified details] | Best free self-hosted BI add-on |
| Metabase OSS | **AGPL** [4] | Embedding requires AGPL compliance, *or* the Embedding licence (keep "Powered by Metabase"), *or* commercial licence [4] | Paid tiers: Starter $100/mo, Pro $575/mo, Enterprise from $20,000/yr; SDK embedding, white-label, row/column permissions and tenant isolation for embeds are **Pro/Enterprise only** [5] |

**Power BI Embedded price:** Microsoft's Azure pricing page did not render prices at fetch time [7]. A third-party source reports A1 ≈ **$1.008/hour (East US) ≈ $736/month** if never paused, and F8 ≈ $1,051/month pay-as-you-go [8] — **[Independent, not verified against Microsoft]**. Either way it is a fixed monthly cost far above an SME subscription price in Bangladesh.

**[Rec]** Custom dashboards (KPI cards, trends, target vs actual, branch comparison, exception lists) in the MVP. Provide **"Export to Excel/CSV" and a read-only Postgres view or OData-style endpoint** so customers who already own Power BI can connect it themselves — no Embedded capacity cost for us. Revisit Superset embedding for an "advanced analytics" tier.

---

## 8. Integration adapters (data sources)

| Source | MVP method | Later |
|---|---|---|
| Excel / CSV upload | Web upload + email-in (dedicated mailbox per tenant) | Watched SFTP / shared folder agent |
| Google Sheets | Sheets API (read) per tenant credential | Change polling |
| ERP / accounting exports (Tally, SAP B1, Odoo, etc.) | **File exports first** (CSV/Excel) | Native API connectors per ERP, prioritised by customer demand |
| Attendance systems (biometric devices, face-recognition, HRM) | CSV/Excel export | Vendor API connector where available |
| Distribution: email | SMTP (tenant-configurable) | — |
| Distribution: WhatsApp | WhatsApp Business Platform (Cloud API) via approved templates [Unverified — see MARKET/BANGLADESH docs for pricing/policy] | — |

Column mapping is saved per `(tenant, source, template-version)` so a branch's "Sales Amt" / "Total Sale (BDT)" header variants map once and auto-apply afterwards; unknown headers stop the import with a review prompt (human-in-the-loop) rather than guessing.

---

## 9. AI assistant architecture (NL questions over authorised data)

### 9.1 Principles [Rec]

1. **Official numbers are deterministic.** KPIs and reports are computed by versioned SQL/Polars definitions. The LLM may *explain* or *query*, never *produce* a figure that goes into an approved report.
2. **Least privilege.** The assistant runs as `mis_ai_ro`: `SELECT` only, only on allow-listed semantic views (e.g., `v_sales_daily`, `v_attendance_summary`), RLS-subject with the *caller's* `tenant_id` and role scope (e.g., an HR user cannot see `v_expenses`).
3. **No credentials, no free-form DDL/DML, no raw PII by default** (salary/NID columns excluded from AI views unless the role permits).
4. **Provider-agnostic.** A thin gateway interface (`complete(messages, tools)`) with adapters for hosted APIs (e.g., Anthropic Claude, OpenAI, Google) and a local model server for offline installs. Tenants choose; enterprise/on-prem can disable external LLMs entirely.

### 9.2 Tool-calling design

Tools exposed to the model (preferred order):

1. `get_kpi(kpi_id, period, filters)` — returns precomputed values (safest; covers most questions).
2. `list_views()` / `describe_view(name)` — schema of allow-listed views only.
3. `run_sql(query)` — guarded NL-to-SQL (below).
4. `explain_report(report_run_id)` — reads report metadata and validation notes.

### 9.3 NL-to-SQL guardrail pipeline

```
LLM SQL text
 → sqlglot parse (dialect=postgres)          # ParseError → reject [18]
 → exactly one statement, root is SELECT     # no INSERT/UPDATE/DELETE/DDL/COPY/SET
 → walk AST: every exp.Table ∈ allow-list    # find_all(exp.Table) [18]
 → deny functions list (pg_sleep, pg_read_file, dblink, lo_*, set_config, …)
 → inject/clamp LIMIT (e.g., 1,000 rows)
 → execute as mis_ai_ro, in READ ONLY transaction,
   SET LOCAL app.tenant_id / app.role, statement_timeout (e.g., 5 s)
 → RLS filters rows [9]; results → LLM for summarisation + table shown to user
 → audit_log: question, SQL, row count, user, tenant
```

**[Fact]** sqlglot describes itself as "a transpiler, not a validator" — a query that parses may still fail at execution [18]. Therefore AST checks are a **filter, not the security boundary**; the boundary is the DB role + RLS + read-only transaction + timeouts. **[Rec]** Defence in depth: both.

Retrieval (RAG) over report PDFs/notes can use the pgvector Postgres extension and must carry the same `tenant_id` RLS policy.

---

## 10. Security & deployment (architecture-level; see SECURITY_AND_GOVERNANCE.md)

| Deployment mode | Target | Shape |
|---|---|---|
| **Single-office / offline-capable** | Bangladesh SMEs with unreliable internet or data-residency concerns | One Docker Compose bundle on a Windows/Linux mini-PC; LAN access via HTTPS (local CA or self-signed); nightly encrypted backup to USB/NAS and optional cloud; email/WhatsApp queued and sent when connectivity returns; AI either disabled or a local model |
| **Private cloud / dedicated VM** | Mid-size, groups of companies | Same bundle on a VPS/cloud VM; managed Postgres optional; per-customer DB |
| **Multi-tenant SaaS** | SMEs wanting zero IT | Shared Postgres + RLS; reverse proxy with TLS; object storage for uploads |

Common controls: TLS everywhere; Argon2/bcrypt passwords + optional TOTP; tenant-scoped RBAC (Owner, MIS Admin, Analyst, Approver, Viewer, Department Submitter); signed, expiring download links; upload size/type limits and macro-stripping (never execute `.xlsm` macros); antivirus scan hook on uploads; append-only `audit_log`; secrets in env/secret store (`.env` convention, never committed).

Note: Celery's lack of Windows support [12] and WeasyPrint's Windows library requirements [21] are both neutralised by **always running workers in Linux containers**, even on Windows hosts (Docker Desktop/WSL2).

---

## 11. Diagrams

### 11.1 Component architecture

```mermaid
flowchart LR
  subgraph Clients
    W[React + TS SPA<br/>dashboards, uploads, approvals]
    E[Email-in mailbox]
    GS[Google Sheets]
    ERP[ERP / Accounting exports]
    CAM[Attendance system<br/>exports]
  end

  subgraph Edge
    RP[Reverse proxy<br/>TLS, rate limit]
  end

  subgraph App["FastAPI application"]
    AUTH[Auth + tenant RBAC]
    ING[Ingestion API<br/>uploads, mappings]
    REP[Reports & approvals API]
    DASH[Dashboard/KPI API]
    AI[AI assistant API<br/>tool-calling]
  end

  subgraph Workers["Python workers (procrastinate)"]
    J1[Parse: fastexcel/Polars]
    J2[Validate: Pandera]
    J3[Reconcile: Polars/DuckDB]
    J4[KPI engine<br/>versioned definitions]
    J5[Render: XlsxWriter / WeasyPrint]
    J6[Distribute: SMTP / WhatsApp]
    SCH[Schedule dispatcher]
  end

  subgraph Data
    PG[(PostgreSQL<br/>RLS, jobs, audit)]
    OBJ[(Object storage / volume<br/>raw files, reports)]
    RD[(Redis<br/>cache, rate limits)]
  end

  LLM[[LLM gateway<br/>hosted or local]]

  W --> RP --> AUTH
  AUTH --> ING & REP & DASH & AI
  E & GS & ERP & CAM --> ING
  ING --> PG & OBJ
  SCH --> PG
  PG <--> J1 & J2 & J3 & J4 & J5 & J6
  J1 & J5 --> OBJ
  REP --> PG
  DASH --> PG
  AI --> LLM
  AI -->|mis_ai_ro, read-only, RLS| PG
  App --> RD
```

### 11.2 Data flow (ingest → approved distribution)

```mermaid
flowchart TD
  A[Branch/department file arrives<br/>upload, email-in, Sheets, ERP export] --> B[Store raw file immutably<br/>hash + uploader + tenant]
  B --> C[Detect template & apply saved column mapping]
  C -->|unknown headers| C2[Human maps columns once] --> C
  C --> D[Parse to staging rows]
  D --> E[Pandera lazy validation<br/>types, ranges, required, duplicates]
  E -->|issues| E2[Issue list to submitter / MIS<br/>fix & re-upload or override with reason]
  E2 --> D
  E -->|pass| F[Load canonical tables]
  F --> G[Reconcile across systems<br/>e.g. POS vs accounting vs bank]
  G -->|mismatches| G2[Exception queue for MIS review]
  G --> H[Deterministic KPI computation<br/>versioned definitions]
  H --> I[Render Excel + PDF report]
  I --> J{Approver review}
  J -->|reject + comment| H
  J -->|approve| K[Distribute: email / WhatsApp<br/>signed links]
  K --> L[Delivery status + follow-up reminders]
  H --> M[Dashboards]
  M --> N[AI assistant answers via<br/>allow-listed views + RLS]
  B & E2 & G2 & J & K & N --> Z[(Append-only audit log)]
```

---

## 12. Recommended stack (MVP vs later)

| Layer | MVP | Later / tier-dependent |
|---|---|---|
| Language/API | Python 3.11+, FastAPI, Pydantic, SQLAlchemy + Alembic | — |
| Jobs & schedules | procrastinate (Postgres) | Celery + Redis/RabbitMQ if throughput demands |
| Database | PostgreSQL, shared schema + `tenant_id` + forced RLS | Schema- or DB-per-tenant for enterprise; read replica for analytics |
| Cache | Redis (existing) | — |
| Ingestion | fastexcel/calamine → Polars; openpyxl fallback; CSV; Google Sheets API | ERP API connectors; SFTP/folder agent |
| Analytics SQL | DuckDB in workers | — |
| Validation | Pandera + Pydantic | Great Expectations for enterprise DQ docs |
| Report output | XlsxWriter, WeasyPrint (in Linux container) | Playwright dashboard snapshots |
| Frontend | React 18 + TS + Vite + Tailwind, TanStack Query, AG Grid Community, ECharts/Recharts | AG Grid Enterprise only if customers demand in-grid pivoting |
| Dashboards | Custom | Superset embed (Apache-2.0); customer-owned Power BI via read-only views |
| Automation | Custom declarative workflows + approval state machine | Temporal/Prefect only if multi-day, high-volume orchestration appears |
| AI | LLM gateway (hosted provider), `get_kpi` tool + guarded `run_sql` | Local model for offline tier; pgvector RAG over reports |
| Distribution | SMTP email | WhatsApp Business Platform; SMS |
| Deploy | Docker Compose (single host, LAN or VM) | Kubernetes only for large SaaS scale |
| Observability | Structured logs, job dashboard, audit log | OpenTelemetry, Prometheus/Grafana |

---

## 13. What NOT to include in the MVP

- **Embedded n8n** or any customer-facing workflow builder (licence [1][2]; also scope creep).
- **Power BI Embedded / Metabase paid embedding** — fixed monthly cost or AGPL obligations [4][5][6] before revenue exists.
- **Temporal / Airflow / Dagster / Prefect** — extra servers for problems the approval state machine already solves.
- **Kubernetes**, microservices, event streaming (Kafka).
- **Native ERP API connectors** beyond one pilot customer's system — start with file exports.
- **LLM-generated numbers in reports**, autonomous agents that send messages or write data.
- **AI write tools** of any kind; AI access to salary/NID/bank fields.
- **AG Grid Enterprise**, in-browser pivoting.
- **Mobile apps** (responsive web suffices); **WhatsApp** can follow email once template approval is sorted.
- **Schema-/DB-per-tenant automation** — keep the code path compatible, don't build provisioning tooling yet.
- **Macro (`.xlsm`) execution**, formula evaluation of uploaded workbooks.

---

## 14. Technology comparison matrix (scored for this project)

Scale: ● strong, ◐ adequate, ○ weak. "Dev complexity" ● = easiest.

| Decision | Option | Cost | Scalability | Maintainability | Security | Dev complexity | Pick |
|---|---|---|---|---|---|---|---|
| API | FastAPI | ● | ● | ● | ◐ (auth DIY) | ● (known) | ✅ |
| | Django | ● | ● | ● | ● | ◐ | |
| | Node/Nest | ● | ● | ◐ | ◐ | ○ (2 languages) | |
| Jobs | procrastinate | ● | ◐ | ● | ● (one store) | ● | ✅ |
| | Celery | ● | ● | ◐ | ◐ | ◐ (no Windows [12]) | later |
| | Arq | ● | ◐ | ○ (maintenance only [11]) | ◐ | ● | ✗ |
| DB | PostgreSQL | ● | ● | ● | ● (RLS [9]) | ● | ✅ |
| | SQLite | ● | ○ | ● | ○ | ● | tests only |
| Tenancy | Shared + RLS | ● | ● | ● | ◐→● (with FORCE + non-owner role) | ● | ✅ |
| | Schema-per-tenant | ◐ | ◐ | ○ | ● | ◐ | enterprise |
| | DB-per-tenant | ○ | ◐ | ○ | ● | ○ | enterprise/on-prem |
| Dataframes | Polars | ● | ● | ● | n/a | ◐ (newer API) | ✅ |
| | Pandas | ● | ◐ | ● | n/a | ● | boundary |
| | DuckDB | ● | ● (single node) | ● | n/a | ● | ✅ (SQL) |
| PDF | WeasyPrint | ● | ◐ | ● | ● | ● (in Linux) | ✅ |
| | Playwright | ● | ○ | ◐ | ◐ | ◐ | later |
| Automation | Custom | ● | ◐ | ● | ● | ◐ | ✅ |
| | n8n embedded | ○ (OEM licence) | ● | ◐ | ◐ | ● | ✗ [1][2] |
| | Temporal | ◐ | ● | ◐ | ● | ○ | later |
| BI | Custom React | ● | ● | ◐ | ● (same RLS) | ◐ | ✅ |
| | Superset | ● | ● | ◐ | ◐ | ○ (separate stack) | option |
| | Metabase | ◐/○ | ● | ● | ● (paid RLS [5]) | ● | ✗ for MVP |
| | Power BI Embedded | ○ [6][8] | ● | ● | ● | ◐ | enterprise add-on |

---

## 15. Open questions / unverified items

- Power BI Embedded **list prices** could not be read from Microsoft's pricing page [7]; figures in §7 are third-party [8].
- n8n **OEM licence pricing/terms** are not public [3].
- Licences and current status of Dramatiq, RQ, APScheduler, Airflow, XlsxWriter, ReportLab, Playwright, Great Expectations, TanStack Query/Table, ECharts, Recharts, React Hook Form, Zod, Polars, DuckDB, SQLAlchemy, pandas were **not re-verified** in this pass (widely known as permissive, but confirm before adoption).
- Superset's embedded-SDK RLS/guest-token behaviour not verified beyond the SDK directory's existence [13].
- Polars' calamine speed statement is a **vendor claim** [15]; no independent benchmark was reviewed. Benchmark on real branch files before committing.
- WhatsApp Business Platform pricing/template policy and Google Sheets API quotas — defer to MARKET and BANGLADESH docs.
- PostgreSQL docs "current" version shown as 19 at access time [9]; any PostgreSQL ≥ 13 satisfies procrastinate [10].

---

## Sources (all accessed 2026-12-22)

1. n8n — Sustainable Use License (LICENSE.md). https://github.com/n8n-io/n8n/blob/master/LICENSE.md
2. n8n Docs — Community license FAQ. https://docs.n8n.io/n8n-community-license/community-license/license-faq.md
3. n8n Docs — Deploy as an OEM integration (listed in docs sitemap; page content not fetched). https://docs.n8n.io/deploy/host-n8n/deploy-as-an-oem-integration.md
4. Metabase — License. https://www.metabase.com/license
5. Metabase — Pricing. https://www.metabase.com/pricing/
6. Microsoft Learn — Capacity and SKUs in Power BI embedded analytics (updated 2026-11-20). https://learn.microsoft.com/power-bi/developer/embedded/embedded-capacity
7. Microsoft Azure — Power BI Embedded pricing (prices not rendered at fetch time). https://azure.microsoft.com/en-us/pricing/details/power-bi-embedded/
8. ThoughtSpot — Power BI Embedded pricing (third-party). https://www.thoughtspot.com/data-trends/embedded-analytics/power-bi-embedded-pricing
9. PostgreSQL Documentation — Row Security Policies. https://www.postgresql.org/docs/current/ddl-rowsecurity.html
10. Procrastinate documentation. https://procrastinate.readthedocs.io/en/stable/
11. arq — GitHub README. https://github.com/python-arq/arq
12. Celery — Introduction to Celery. https://docs.celeryq.dev/en/stable/getting-started/introduction.html
13. Apache Superset — GitHub. https://github.com/apache/superset
14. fastexcel — GitHub. https://github.com/ToucanToco/fastexcel
15. Polars — `polars.read_excel` API reference. https://docs.pola.rs/api/python/stable/reference/api/polars.read_excel.html
16. pandas — `pandas.read_excel` API reference (v3.1.2). https://pandas.pydata.org/docs/reference/api/pandas.read_excel.html
17. DuckDB — Excel extension (docs v2.0). https://duckdb.org/docs/2.0/core_extensions/excel.html
18. SQLGlot — GitHub. https://github.com/tobymao/sqlglot
19. Pandera documentation. https://pandera.readthedocs.io/en/stable/
20. WeasyPrint documentation. https://doc.courtbouillon.org/weasyprint/stable/
21. WeasyPrint — First steps / installation. https://doc.courtbouillon.org/weasyprint/stable/first_steps.html
22. Temporal — GitHub. https://github.com/temporalio/temporal
23. Prefect — GitHub. https://github.com/PrefectHQ/prefect
24. Dagster — GitHub. https://github.com/dagster-io/dagster
25. AG Grid — License & pricing. https://www.ag-grid.com/license-pricing/
