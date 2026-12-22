# Development Roadmap: MIS Department Intelligence & Automation Platform

- **Research date:** 2026-12-22
- **Author role:** Product Strategy Agent
- **Scope:** Phase 0 validation, a tight MVP with an explicit in/out list, and later phases. Each phase has goals, deliverables, exit criteria and rough effort for a solo developer or small team. It also lists contradictions found between the input research files. The roadmap follows the recommended Direction B (a mid-sized multi-branch MIS platform with a submission/approval wedge) from BUSINESS_FEASIBILITY.md.
- **Labels:** **Fact** / **Vendor claim** / **Independent finding** / **Assumption** / **Recommendation** / **Estimate**. **All effort and duration figures are Estimates** for one full-time developer with Python/React experience. They are not measured. A second developer shortens Phases 1–2 by roughly 30–40% (Estimate), not by half.

## Summary

- **Phase 0 (≈6–8 weeks, Estimate):** 15–20 interviews and 3–5 design partners, plus a concierge pilot run with scripts. No product code beyond throwaway spikes on real sample files. **Gate:** ≥2 paid or LOI-backed pilots, and pain confirmed (H1, H2, H4).
- **Phase 1 MVP (≈12–16 weeks, Estimate):** one use case end to end. Branches submit daily sales and stock files → per-source mapping → validation and reject/resubmit → consolidated Excel/PDF report with target vs actual → maker-checker approval → email distribution → audit log. Read-only views let customers' Power BI connect.
- **Phase 2 (≈10–14 weeks):** reconciliation (branch vs POS/ERP export vs bank deposits), KPI dictionary and threshold alerts, first native connector (by demand: Tally, Odoo or ERPNext), WhatsApp distribution.
- **Phase 3 (≈10–14 weeks):** constrained AI (mapping suggestions, narrative drafts from facts bundles, metric-picker NL query in Mode A), statistical anomaly flags, dedicated-DB and on-prem packaging.
- **Phase 4 (as demand appears):** HR/attendance module under PDPA controls, enterprise security (SSO/SCIM, ABAC, WORM, SOC 2/ISO readiness).

---

## 1. Phase overview

```mermaid
gantt
    title Roadmap (Estimate, solo developer, start Jan 2027)
    dateFormat  YYYY-MM-DD
    axisFormat  %b %Y
    section Phase 0 Validation
    Interviews and target list          :p0a, 2027-01-04, 6w
    Concierge pilot (scripts)           :p0b, 2027-01-25, 5w
    Go / no-go decision                 :milestone, m0, 2027-03-01, 0d
    section Phase 1 MVP
    Foundations (tenancy, RBAC, audit)  :p1a, 2027-03-01, 3w
    Submission portal and manifest      :p1b, after p1a, 3w
    Mapping and validation              :p1c, after p1b, 4w
    Reports, approval, email            :p1d, after p1c, 3w
    Hardening and pilot onboarding      :p1e, after p1d, 2w
    MVP live with design partners       :milestone, m1, after p1e, 0d
    section Phase 2
    Reconciliation engine               :p2a, after m1, 6w
    KPI dictionary and alerts           :p2b, after p2a, 3w
    First native connector              :p2c, after p2b, 3w
    WhatsApp distribution               :p2d, after p2c, 2w
    section Phase 3
    AI helpers (mapping, narrative)     :p3a, after p2d, 5w
    NL query Mode A                     :p3b, after p3a, 4w
    Dedicated DB and on-prem package    :p3c, after p3b, 4w
```

Dates are illustrative. Each phase starts only after the previous phase's exit criteria are met, not on a fixed date.

```mermaid
flowchart LR
    P0[Phase 0<br/>Validation] -->|"≥2 paid/LOI pilots,<br/>H1 H2 H4 pass"| P1[Phase 1<br/>MVP]
    P0 -->|kill signals| X[Narrow / pivot / stop]
    P1 -->|"≥3 tenants in weekly use,<br/>≥1 paying"| P2[Phase 2<br/>Reconciliation, KPI,<br/>connector, WhatsApp]
    P2 -->|"≥5 paying, onboarding<br/>≤5 person-days"| P3[Phase 3<br/>Constrained AI,<br/>on-prem]
    P3 -->|enterprise / HR demand| P4[Phase 4<br/>HR module,<br/>enterprise security]
```

---

## 2. Phase 0: Validation

| Item | Detail |
|---|---|
| **Goals** | Confirm or kill the core hypotheses H1–H5 (BUSINESS_FEASIBILITY.md §12). Collect real, anonymised branch files. Find 3–5 design partners. |
| **Deliverables** | Target list of 30–50 firms; interview guide; 15–20 interview notes synthesised into themes; corpus of ≥20 anonymised sample files from ≥3 firms; concierge pilot results (time saved, errors caught) from 2–3 firms; WTP data (Van Westendorp); go/no-go memo; throwaway parsing spike on the real files (Polars/fastexcel) [4]. |
| **Exit criteria** | ≥12 interviews done; H1 and H2 pass; ≥3 design partners commit to weekly use; **≥2 paid pilots or signed LOIs** at a price inside or near the BUSINESS_FEASIBILITY §5 bands; the sample files show that per-source mapping covers ≥80% of layouts without custom code. |
| **Effort (Estimate)** | 6–8 weeks, mostly founder time: ~50% interviews and outreach, ~30% concierge pilot, ~20% spikes. |
| **Do not** | Build UI, sign up for paid tools, or collect HR/NID/biometric data [3]. |

## 3. Phase 1: MVP

### 3.1 Goal
One complete, trustworthy loop for **daily branch sales + stock** at 3–5 design partners. Success means an MIS executive stops copy-pasting branch files and management receives an approved, audited report every day.

### 3.2 Explicit IN / OUT list

| IN (MVP) | OUT (not in MVP) |
|---|---|
| Multi-tenant SaaS on a Bangladesh-hosted VPS; Postgres with `FORCE ROW LEVEL SECURITY`, non-owner app role, CI cross-tenant tests [3][4] | On-prem install, DB-per-tenant automation, Kubernetes |
| Roles: Company admin, MIS officer, Approver, Branch submitter, Viewer; branch scoping; MFA for admin and approver [3] | SSO/SCIM, ABAC engine, full 7-role catalogue, auditor portal |
| Submission portal (web upload) + email-in; source manifest with cut-off; status board ("4/5 submitted"); reminders; **missing shown as MISSING, not zero** [2] | WhatsApp intake or distribution, mobile app, SFTP/folder agent |
| Per-source mapping templates (manual mapping UI, versioned); xlsx/csv/xls parsing; locale/Bengali-digit dates and numbers [2][4] | AI-suggested mappings, OCR of paper/photos |
| Validation rules (required, type, range, referential to branch/SKU master, duplicate key, qty×price) with block/warn; **reject → resubmit loop** to the submitter with row references [1][2] | Statistical anomaly detection, fuzzy matching |
| Masters: branches, SKUs/categories, targets (uploaded via Excel) | Full KPI dictionary, KPI threshold alerts |
| 2–3 fixed report templates (daily sales flash with target vs actual and MTD, stock position) in Excel + PDF; formula-injection neutralisation [3][4] | Custom report builder, AI narrative, pixel-perfect dashboard PDFs |
| Simple in-app summary page + **read-only Postgres views / CSV export for Power BI/Looker** [4] | Own BI/dashboard builder, Power BI Embedded, Superset embedding |
| Maker-checker approval bound to artefact hash; diff vs previous; "Revised" re-issue [2][3] | Multi-level/conditional approval chains |
| Email distribution to approved recipient lists; delivery log | Scheduled WhatsApp/SMS |
| Append-only hash-chained audit log; lineage from report figure to file, sheet and row [2][3] | WORM storage, SIEM, data-subject portal |
| Upload hardening: reject macros, zip-bomb caps, XXE off, ClamAV [3] | — |
| Nightly encrypted backups + off-site copy + monthly restore test [3] | Hot standby, PITR ≤15 min |
| Bangla + English UI for submitter screens; English for MIS/management | Full Bangla NL interface |
| Retention setting for raw files (default 90 days) [3] | Crypto-shredding tenant offboarding (manual process for now) |
| — | **Reconciliation, native ERP connectors, HR/attendance data, any LLM feature, NL query** |

### 3.3 Deliverables
Working product at 3–5 design partners; onboarding playbook (how to set up the manifest, mappings, masters and templates); reusable export templates for the POS/ERP exports the partners actually use; security checklist evidence (RLS tests, restore test log); DPA template and counsel-reviewed privacy notice [3].

### 3.4 Exit criteria
- ≥3 tenants use it on ≥80% of business days for 4 consecutive weeks.
- ≥80% of branch submissions arrive through the product, not WhatsApp, by week 4 (H5).
- MIS daily effort on the flash report drops (target ≥50% vs Phase 0 baseline, **Estimate to verify**).
- ≥1 tenant converts to paid at a list price.
- Onboarding a new tenant takes ≤10 person-days.
- Zero cross-tenant test failures; one successful restore test.

### 3.5 Effort (Estimate, solo)

| Work package | Weeks |
|---|---|
| Foundations: tenancy/RLS, auth + MFA, roles, audit log, CI | 3 |
| Submission portal, email-in, manifest, reminders, status board | 3 |
| Parsing, mapping templates, validation, reject/resubmit | 4 |
| Reports (Excel/PDF), approval state machine, email distribution, views/export | 3 |
| Hardening (upload security, backups), pilot onboarding | 2 |
| **Total** | **≈15 weeks** (range 12–16), plus ~20% buffer for real-file surprises |

## 4. Phase 2: Reconciliation, KPIs, first connector

| Item | Detail |
|---|---|
| **Goals** | Add the second differentiator (operational reconciliation) and reduce onboarding cost. |
| **Deliverables** | Rule-based reconciliation (exact → tolerance → many-to-one), exception queue, preparer/approver sign-off, no write-back [2]. First use case chosen in Phase 0/1 (e.g. branch-submitted sales vs POS/ERP export vs bank deposits; POS vs EFD/VAT for retail [5]). KPI dictionary (versioned) + threshold alerts. **One** native connector chosen by paying demand (Tally, Odoo or ERPNext). WhatsApp Business distribution of approved reports (template approval and per-message cost checked first [6]). |
| **Exit criteria** | ≥5 paying tenants; ≥2 using reconciliation monthly; onboarding ≤5 person-days; support ≤1 person-day/tenant/month. |
| **Effort (Estimate)** | 10–14 weeks solo. |

## 5. Phase 3: Constrained AI, deployment options

| Item | Detail |
|---|---|
| **Goals** | Use AI only where it cuts onboarding or reading time. Open up cautious buyers (RMG). |
| **Deliverables** | LLM mapping *suggestions* for unknown layouts (human approves) [2]; narrative drafts from facts bundles with deterministic number checks [2]; NL query **Mode A only** (metric picker over the KPI catalogue, Verified label) [2]; per-tenant AI setting defaulting to "aggregates only", token budgets, injection handling [3]; T1 anomaly flags; dedicated-DB tier; Docker Compose on-prem package with offline queueing [4]. |
| **Exit criteria** | AI mapping suggestions accepted ≥70% of the time (Estimate target); no unverified numbers in distributed reports; ≥1 dedicated/on-prem customer paying. |
| **Effort (Estimate)** | 10–14 weeks solo. |

## 6. Phase 4: HR/attendance and enterprise (demand-driven)

| Item | Detail |
|---|---|
| **Goals** | Serve RMG attendance/OT and larger customers only when paying demand exists. |
| **Deliverables** | Attendance MIS from device/HRM *exports* (employee code + timestamp only; no biometric templates) [2][3]; field-level encryption for Restricted data; DPIA and consent templates; SSO/SCIM, ABAC, WORM logs, PITR; SOC 2/ISO readiness when an enterprise deal requires it [3]. |
| **Exit criteria** | Counsel sign-off on PDPA Act 63/2026 obligations [3]; enterprise customer under contract. |
| **Effort (Estimate)** | 4–6 months; likely needs a second engineer. |

---

## 7. Contradictions and inconsistencies found between input files

| # | Topic | File A says | File B says | Impact / resolution (Recommendation) |
|---|---|---|---|---|
| 1 | **Standalone project vs leftover links to another codebase** | PROPOSED_SYSTEM_ARCHITECTURE.md §1 says the platform is "new, independent … no code or data dependency on any existing system" | The same file (lines ~40–49) keeps a broken table fragment citing specific commits, `attendance_events`/`employees` tables, an `ERP_DRY_RUN` flag and "admin/hr roles" from a *different* project as a "first real data source", and §Summary justifies the stack as "familiar to the developer" **Resolved (consolidation):** the leftover table was removed; the file now has no external-project dependency |
| 2 | Face-recognition attendance assumed | END_TO_END_AUTOMATION_WORKFLOWS.md Workflow 2 and SECURITY_AND_GOVERNANCE.md §0 assume an existing face-recognition attendance integration | BANGLADESH_MARKET_ANALYSIS.md and the market file treat attendance as generic biometric/HRM exports **Resolved (consolidation):** both files now carry a note that attendance is a generic export source, Phase 4 only |
| 3 | **PDPA dates** | BANGLADESH_MARKET_ANALYSIS.md: Act passed April 2026; one guide says 9 April; "reported" in force 15 April 2026 | SECURITY_AND_GOVERNANCE.md: adopted **10 April 2026**, **deemed in force from 6 Nov 2025** **Resolved (reviewer):** Bangladesh file corrected to adopted 9/10 April 2026, deemed in force 6 Nov 2025 (see REVIEW_NOTES.md). Counsel still to confirm from the official gazette; penalties deferred (~May 2027+) |
| 4 | **Data localisation** | BANGLADESH_MARKET_ANALYSIS.md: "no mandatory blanket localisation", cloud-first (Financial Express on the final PDPO) | SECURITY_AND_GOVERNANCE.md: the 2025 Ordinance reportedly *required* confidential and restricted data in Bangladesh; narrowed in Feb 2026; Act wording unverified | Host in Bangladesh for the MVP; keep HR/restricted data out until verified |
| 5 | PDPA penalties | Tk 25 lakh / 50 lakh (BD file, Security file) | 1–2% / 2–5% of turnover (Security file citing a source on the Ordinance) | Unresolved; not decision-critical for the MVP |
| 6 | **Dashboards in the MVP** | PROPOSED_SYSTEM_ARCHITECTURE.md: "Custom React dashboards … for the MVP" | MARKET_AND_COMPETITOR_RESEARCH.md and AI_AGENT_ARCHITECTURE.md (Dashboard Assistant): feed existing BI; dashboards are commodity **Resolved (consolidation):** architecture file updated to match: status board + simple summary page only; Power BI/Looker via views |
| 7 | Security MVP scope vs a lean MVP | SECURITY_AND_GOVERNANCE.md §16 lists 13 must-haves before the first paying tenant, including field-level envelope encryption for salary/NID, crypto-shredding and the full role catalogue | A lean solo MVP (this file, AUTOMATION_OPPORTUNITY_MATRIX wave 1) | Keep all P0 controls that apply. Excluding Restricted data (HR/payroll/NID) from the MVP makes field encryption and biometric controls not yet applicable |
| 8 | Pricing posture | MARKET_AND_COMPETITOR_RESEARCH.md: per-company or per-branch flat SaaS | BANGLADESH_MARKET_ANALYSIS.md (Assumption): mid/large firms prefer one-time licence + AMC or on-prem | Both offered; interviews (H6) decide the default |
| 9 | Spreadsheet error statistic | MIS_DEPARTMENT_ANALYSIS.md: 83% weighted / 91% "Core 5" (Panko audits page) | MARKET_AND_COMPETITOR_RESEARCH.md: "at least 86%" (Panko arXiv paper) | Different Panko publications; cite as "83–91% in field audits" with both sources |
| 10 | Gartner $12.9M figure | MIS_DEPARTMENT_ANALYSIS.md: secondary only (Gartner page 403) | MARKET_AND_COMPETITOR_RESEARCH.md cites the Gartner page directly | Treat as secondary, dated, enterprise-oriented; do not use for BD sizing |
| 11 | Native connectors | MARKET_AND_COMPETITOR_RESEARCH.md §13: Tally/Odoo/ERPNext connectors as a core opportunity | PROPOSED_SYSTEM_ARCHITECTURE.md §13: no native connectors beyond one pilot in the MVP | Not a true conflict; sequence it: file exports in the MVP, one connector in Phase 2 |
| 12 | Size of the best-fit customer | MIS_DEPARTMENT_ANALYSIS.md: medium companies (100–1,000) are the strongest fit | BANGLADESH_MARKET_ANALYSIS.md ranks "mid-to-large" RMG groups #1 | Start with mid-tier retail/distribution (cloud-friendly, no HR data needed); RMG later |
| 13 | Cross-reference to this file | AI_AGENT_ARCHITECTURE.md defers LLM per-token pricing to BUSINESS_FEASIBILITY.md | BUSINESS_FEASIBILITY.md does not quote token prices (no LLM in the MVP; prices change often) | Check the provider pricing page at Phase 3 start |

---

## Sources

All accessed 2026-12-22.

1. MIS_WORKFLOW_ANALYSIS.md and MIS_DEPARTMENT_ANALYSIS.md (siblings): workflows, failure points.
2. END_TO_END_AUTOMATION_WORKFLOWS.md and AI_AGENT_ARCHITECTURE.md (siblings): workflow designs, T0/T1/T2, approval state machine, Mode A query.
3. SECURITY_AND_GOVERNANCE.md (sibling): MVP must-haves, RLS, maker-checker, upload hardening, PDPA status.
4. PROPOSED_SYSTEM_ARCHITECTURE.md (sibling): stack, deployment modes, what not to build.
5. BANGLADESH_MARKET_ANALYSIS.md (sibling): segments, VAT/EFD, PDPA reporting.
6. MARKET_AND_COMPETITOR_RESEARCH.md (sibling): WhatsApp pricing, competitor features.
7. PRODUCT_GAP_ANALYSIS.md and BUSINESS_FEASIBILITY.md (siblings, this agent): module verdicts, hypotheses, direction.
8. AUTOMATION_OPPORTUNITY_MATRIX.md (sibling): implementation waves.
