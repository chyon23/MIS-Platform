# Executive Summary: MIS Department Intelligence & Automation Platform

- **Research date:** 2026-12-22
- **Status:** Research and technical proposal complete. **No application code written. Implementation waits for approval.**
- **Scope:** What MIS teams do, which work can be automated, the competitive landscape, the Bangladesh market, product gaps, AI and system architecture, security, feasibility and roadmap.
- **Labels:** Fact / Vendor claim / Independent finding / Assumption / Estimate / Recommendation. Every number below comes from a cited source in the linked documents, or is labelled Estimate.

## 1. Bottom line

**Recommendation: build, but narrowly, and only after customer validation.** The individual features (dashboards, scheduled emails, AI chat, workflow automation) are commodity and cheap. What no product we reviewed does end to end is the **"front door" of MIS work**:
- collecting files from many branches or departments, each in its own Excel layout;
- tracking who has not submitted;
- validating the data, and rejecting and requesting resubmission;
- consolidating;
- getting a human to approve the exact report;
- distributing it with an audit trail.

That layer is the wedge. Dashboards should be fed into the customer's existing BI tool, not rebuilt.

**Demand-side evidence is the weakest part of this research.** Willingness to pay, segment ranking, time spent and on-prem vs cloud preference are assumptions. Phase 0 customer interviews are a hard gate before significant build effort.

## 2. Answers to the six questions

### 2.1 Recommended product direction
**Direction B: a mid-sized multi-branch MIS platform**, entered through a submission, validation and approval wedge (BUSINESS_FEASIBILITY.md).
- **Target:** firms of about 100–1,000 staff with 5–100+ reporting units (branches, outlets, depots, factories).
- **Why not A (small business):** willingness to pay is very low, free tools such as Excel, Sheets and Looker Studio are good enough, and local SME software is priced around BDT 2,500–6,000/month (BANGLADESH_MARKET_ANALYSIS.md).
- **Why not C (enterprise):** it needs SSO, certifications, on-prem and long sales cycles from day one, which a solo or small team cannot carry. Incumbents (SAP, Dynamics, Power BI) are entrenched.

### 2.2 Strongest market opportunity
**Multi-branch retail and supershop chains, and distribution businesses in Bangladesh**, with multi-factory RMG groups second.
- **Evidence:** Bangladeshi MIS job postings (for example Shwapno, an ed-tech firm and NGOs) describe Excel-heavy daily, weekly and monthly consolidation. One asks the hire explicitly to "automate reporting".
- **Evidence:** Power Query's combine-files feature needs identical file structures, which branch files rarely have (Fact, Microsoft docs).
- **Evidence:** Spreadsheet field audits find errors in 83–91% of spreadsheets (Independent finding, Panko).
- **Evidence:** Finance teams report about 42% of time spent gathering data (vendor-reported APQC survey).
- **Why retail first:** it is cloud-friendly and the MVP needs no HR or personal data, which avoids the heaviest obligations under the Personal Data Protection Act 2026.
- **RMG:** it has the largest formal sector and real reporting pain, but it brings worker data, on-prem demands and a crowded garment-ERP field.
- **Distributors:** they fit the pattern, but there is **no Bangladesh-specific evidence** yet.

### 2.3 Most valuable automation features (MVP)

| # | Feature | Why it matters |
|---|---|---|
| 1 | Submission portal + email-in, expected-file manifest, cut-off times, "4/5 submitted" status board, reminders; missing branches shown as MISSING, never zero | Chasing files is the daily bottleneck. No reviewed product does this |
| 2 | Saved per-source column mapping (versioned) for xlsx/csv/xls, including Bengali digits | Removes manual copy-paste. Fills the Power Query gap |
| 3 | Validation rules + reject → resubmit loop with row references | Fixes errors at source instead of in the MIS office |
| 4 | Deterministic consolidation and target-vs-actual calculations; fixed Excel/PDF report templates | Numbers are testable. No AI in the calculations |
| 5 | Maker-checker approval bound to the exact report file (hash), then email distribution | Power BI subscriptions lack this governance (Fact, Microsoft docs) |
| 6 | Append-only audit log with lineage from each report figure back to file, sheet and row | Trust and accountability |
| 7 | Read-only views / CSV for the customer's Power BI or Looker | Integrate rather than compete |

**Next after the MVP:** cross-source reconciliation (branch vs POS/ERP vs bank), a KPI dictionary with alerts, one native connector (Tally, Odoo or ERPNext, chosen by demand), and WhatsApp distribution.

**AI comes later and stays constrained:** AI suggests column mappings, drafts report text from pre-computed figures with a code check on every number, and answers questions through a metric picker. **No general "AI business assistant".**

### 2.4 Proposed technical architecture
See PROPOSED_SYSTEM_ARCHITECTURE.md, AI_AGENT_ARCHITECTURE.md and SECURITY_AND_GOVERNANCE.md.

- **Backend:** Python 3.11+, FastAPI, Pydantic, SQLAlchemy and Alembic.
- **Jobs and schedules:** procrastinate, a Postgres-based queue (MIT). Celery only if scale requires it; Celery does not support Windows.
- **Data:** PostgreSQL with a shared schema and `tenant_id`, enforced by row-level security (`FORCE ROW LEVEL SECURITY`), a non-owner app role without `BYPASSRLS`, and cross-tenant tests in CI.
- **Processing:** Polars with fastexcel/calamine, and openpyxl as a fallback. DuckDB for reconciliation SQL. Pandera for validation.
- **Output:** XlsxWriter for Excel and WeasyPrint for PDF, run in Linux containers.
- **Frontend:** React, TypeScript and Vite. Submitter screens in Bangla and English; MIS and management screens in English.
- **Automation:** custom Python workflows, with approval as a state machine: generated → pending → approved or rejected → distributed. **No n8n embedding**: its Sustainable Use License forbids offering it to clients as a service. **No Metabase embedding** without dealing with its AGPL licence or a paid plan.
- **AI (Phase 3):**
  - a provider-agnostic gateway with a read-only role, allow-listed views and sqlglot query checks;
  - row-level security still applies to every AI query;
  - the LLM never produces numbers that appear in a report;
  - outbound actions require human approval;
  - by default only aggregates go to external LLMs.
- **Deployment:** Docker Compose. The MVP runs as multi-tenant SaaS on a Bangladesh-hosted server; on-prem and dedicated-database packaging come in Phase 3.

### 2.5 Realistic MVP scope
One use case end to end: **daily branch sales and stock reporting** for 3–5 design partners (DEVELOPMENT_ROADMAP.md §3).
- **In:** the seven features in §2.3, plus:
  - five roles (admin, MIS officer, approver, branch submitter, viewer), with MFA for admin and approver;
  - master data (branches, SKUs, targets) uploaded from Excel;
  - upload hardening (reject macros, zip-bomb limits, formula-injection neutralisation);
  - encrypted nightly backups with a monthly restore test.
- **Out:** own BI tool, WhatsApp, native connectors, reconciliation, any LLM feature, HR or attendance data, on-prem, and SSO.
- **Effort:** about 15 weeks for one developer (range 12–16), plus about 20% buffer. **Estimate.**

### 2.6 Phased development roadmap

| Phase | Duration (Estimate, solo) | Content | Gate to proceed |
|---|---|---|---|
| 0. Validation | 6–8 weeks | 15–20 interviews, 3–5 design partners, a concierge pilot with scripts on real anonymised files | ≥2 paid pilots or signed letters of intent; hypotheses H1/H2 confirmed |
| 1. MVP | 12–16 weeks | The scope in §2.5 | ≥3 tenants in use on ≥80% of business days for 4 weeks; ≥1 paying |
| 2. Reconciliation & KPIs | 10–14 weeks | Reconciliation engine, KPI alerts, first native connector, WhatsApp | ≥5 paying; onboarding ≤5 person-days |
| 3. Constrained AI & deployment | 10–14 weeks | AI mapping suggestions, report narrative drafts, metric-picker queries, anomaly flags, on-prem package | ≥1 dedicated or on-prem customer |
| 4. HR & enterprise | 4–6 months, demand-driven | Attendance from exports (never biometric templates), field encryption, SSO, compliance readiness | Counsel sign-off on PDPA obligations |

## 3. Key risks and cautions

1. **Demand is unproven.** There is no primary evidence on willingness to pay, segment choice, time spent or Bangla UI need. Pricing bands such as BDT 8,000–40,000/month are hypotheses (BUSINESS_FEASIBILITY.md).
2. **Legal status needs counsel.**
   - Bangladesh's Personal Data Protection Act 2026 (Act No. 63 of 2026) was adopted in April 2026 and is deemed in force from 6 Nov 2025, according to secondary sources.
   - Its localisation rules, penalties and breach-notification timing are not verified from the official text.
   - In-country hosting is a conservative design choice, not a confirmed legal duty.
3. **Onboarding cost could break the economics.** Every customer's file layouts differ. The Phase 0 exit criterion that mappings cover ≥80% of layouts without custom code tests this directly.
4. **Some customers may build in-house.** Large chains (for example, those hiring MIS staff to automate Power BI) may do it themselves. Firms that use WhatsApp may resist a portal (hypothesis H5).
5. **Prices and benchmarks move.** Re-check vendor prices and text-to-SQL leaderboard figures before quoting them externally.

## 4. Consolidation notes
- **Fact-check:** the independent reviewer checked 49 claims: 38 confirmed, 8 partially confirmed, 1 not confirmed, 1 contradicted (corrected) and 1 could not be checked. It made 14 corrective edits (REVIEW_NOTES.md).
- **Contradictions:** they are tabulated in DEVELOPMENT_ROADMAP.md §7 and REVIEW_NOTES.md. Resolved during consolidation: the leftover links to another project were removed (this is a standalone project), attendance is a generic export source in Phase 4, and MVP dashboards are limited to a status board plus BI feed. Data localisation, penalties and pricing posture (SaaS vs licence + annual maintenance) stay open until counsel review and interviews.

## 5. Document map

| File | Contents |
|---|---|
| MIS_DEPARTMENT_ANALYSIS.md | 18 MIS responsibilities; small vs medium vs large companies |
| MIS_WORKFLOW_ANALYSIS.md | Cross-department flows; 6 worked examples with Mermaid |
| AUTOMATION_OPPORTUNITY_MATRIX.md | Task × technique × 8 criteria; 4 automation classes |
| MARKET_AND_COMPETITOR_RESEARCH.md | 25+ products, verified pricing, gaps |
| BANGLADESH_MARKET_ANALYSIS.md | Sectors, local vendors, law, VAT, infrastructure, segments |
| PRODUCT_GAP_ANALYSIS.md | 16 modules with verdicts |
| AI_AGENT_ARCHITECTURE.md | 10 agents (6 are plain code), NL-to-SQL safety, diagrams |
| PROPOSED_SYSTEM_ARCHITECTURE.md | Stack comparison, multi-tenancy, licences, diagrams |
| END_TO_END_AUTOMATION_WORKFLOWS.md | 5 workflows with Mermaid flowcharts |
| SECURITY_AND_GOVERNANCE.md | RBAC/RLS, audit, encryption, threat model, BD law |
| BUSINESS_FEASIBILITY.md | Segments, pricing hypotheses, A/B/C comparison, validation plan |
| DEVELOPMENT_ROADMAP.md | Phases 0–4, MVP in/out, contradictions table |
| REVIEW_NOTES.md | Independent fact-check log |
| SOURCES_AND_REFERENCES.md | Index of all 206 cited URLs |
