# MIS Workflow Analysis — How Information Moves Through an Organisation

- **Research date:** 2026-12-22
- **Author role:** MIS Domain Research Agent
- **Scope:** Information flows between Sales, Finance/Accounts, HR, Inventory, Procurement, Operations, Marketing, Customer Support and Management. Six worked end-to-end examples (sales, attendance, inventory, expenses, collections, operational performance), each with a current-state vs automated-state analysis.
- **Claim labels:** **[Fact]**, **[Vendor claim]**, **[Independent finding]**, **[Recommendation]**, **[Estimate (analyst judgment)]**. Citations appear as [n] and are listed in *Sources*.

## Summary

In most medium-sized organisations the MIS desk is the **hub** where departmental data meets before it reaches management. The examples are composites built from job-ad duties [1][2][3] and tool documentation [4][5][6]. Every example has the same shape: *collect → standardise → validate → consolidate → compare to target/plan → publish → follow up*. The manual cost sits in the first three steps: format variation, missing submissions and lookups. Risk sits in the last two: wrong numbers sent to management, and data leaks. Rule-based automation can handle collection through publishing. People remain essential for exceptions, explanations and approvals. **All step durations below are Estimate (analyst judgment)** for a mid-sized company, not measured data.

---

## 1. Departmental information flows

```mermaid
flowchart LR
  S[Sales / Branches / POS] --> MIS
  F[Finance & Accounts / Bank] --> MIS
  H[HR / Biometric devices] --> MIS
  I[Inventory / Warehouse] --> MIS
  P[Procurement / Suppliers] --> MIS
  O[Operations / Production] --> MIS
  MK[Marketing / Campaign tools] --> MIS
  CS[Customer Support / Ticketing] --> MIS
  MIS[(MIS desk: Excel/Sheets/BI)] --> M[Management / MD / Board]
  M -. targets, questions .-> MIS
  MIS -. exceptions, follow-ups .-> S & F & H & I & P & O
```

| Department | Sends to MIS | Typical source / format | Receives from MIS |
|---|---|---|---|
| Sales | Daily sales, returns, orders | POS/ERP export, branch Excel, WhatsApp photos | Target vs achievement, rankings |
| Finance & Accounts | Expenses, collections, bank balances, budget | Accounting system, bank statements | Budget variance, receivables ageing |
| HR | Punches, leave, headcount, roster | Biometric software (e.g. ZKBio Time [6]), HRIS, Excel | Late/absent lists, OT summary |
| Inventory | Stock, receipts, issues, transfers | ERP inventory module, warehouse sheets | Stock ageing, re-order alerts |
| Procurement | PO status, GRNs, supplier lead time | ERP purchase module, Excel trackers | Overdue POs, supplier scorecard |
| Operations | Output, efficiency, downtime | Production sheets/ERP | Line/plant KPIs |
| Marketing | Campaign spend, leads | Ad platforms, CRM, call/SMS lists [1] | Campaign ROI, lead lists |
| Customer Support | Tickets, resolution time | Helpdesk/CRM, call logs | SLA reports |
| Management | Targets, ad-hoc questions | Email/meetings | Dashboards, decision packs |

---

## 2. Example A — Five branches, daily sales in different Excel formats

**Context:** Five branches each email or WhatsApp a daily sales file. Their column names, date formats and sheet layouts differ. MIS must produce a consolidated flash report with target comparison by 10:00. Daily sales reports for management are a stated duty in Bangladeshi MIS and sales-admin ads [2][3].

### Current (manual) flow
```mermaid
flowchart TD
  A[Branches 1-5 email/WhatsApp Excel files] --> B[MIS downloads attachments]
  B --> C{All 5 received?}
  C -- No --> D[Phone/WhatsApp chase]
  D --> B
  C -- Yes --> E[Open each file, copy-paste into master]
  E --> F[Fix columns, dates, product names via VLOOKUP]
  F --> G[Eyeball duplicates/missing rows]
  G --> H[Totals + pivot by branch/product]
  H --> I[Copy targets from target sheet, compute achievement %]
  I --> J[Update charts/dashboard]
  J --> K[Write email summary, attach file]
  K --> L[Send to management]
  L --> M[Answer follow-up questions by hand]
```

### Step analysis
| # | Step | Who / tool | Time (Estimate) | Failure points | Automation approach |
|---|---|---|---|---|---|
| 1 | Receive files | Branch staff → email/WhatsApp | – | Late, missing, wrong date, wrong template | Upload portal or watched folder/inbox; submission tracker; auto-reminder at cut-off |
| 2 | Download & store | MIS, Outlook/Drive | 10–15 min | Wrong file saved; overwritten | Automatic ingestion with file hash + timestamp |
| 3 | Completeness check | MIS, eyeballing | 5–10 min (+ chasing) | Missed branch | Expected-grid check (branch × date); alert listing missing branches |
| 4 | Standardise formats | MIS, Excel copy-paste/VLOOKUP | 30–60 min | Mis-mapped columns, date swap (DD/MM vs MM/DD) | Per-branch column mapping profile (learned once, AI-suggested, human-approved); Power Query only works directly if schemas match [4] |
| 5 | Validate | MIS | 10–20 min | Negative qty, unknown SKU, duplicates | Rule engine: type, range, referential, duplicate keys → exception queue |
| 6 | Consolidate & total | Excel pivot | 10 min | Pivot not refreshed, range not extended | SQL/dataframe aggregation in pipeline |
| 7 | Compare to target | Excel | 10 min | Stale target sheet | Targets stored as versioned master data |
| 8 | Dashboard | Excel/Power BI | 10–20 min | Stale refresh | Scheduled refresh after pipeline completes (Power BI Pro up to 8/day [5]) |
| 9 | Narrative + send | MIS, Outlook | 15 min | Wrong attachment or recipient | Templated report + AI-drafted summary → **human approve** → role-based send |
| 10 | Follow-ups | MIS | variable | Untracked | Drill-down dashboard; action log |

Manual total ≈ 1.5–3 h/day; automated ≈ 10–20 min of exception review (Estimate (analyst judgment)).

### Automated flow
```mermaid
flowchart TD
  A[Branch upload portal / watched inbox / POS API] --> B[Ingest + archive raw file]
  B --> C[Apply branch mapping profile]
  C --> D[Validation rules]
  D -- pass --> E[(Clean sales table)]
  D -- fail --> X[Exception queue -> MIS reviews/fixes or returns to branch]
  X --> E
  F[Scheduler: cut-off time] --> G{All branches in?}
  G -- No --> R[Auto-reminder to branch + flag in report]
  G -- Yes/partial --> H[Aggregate + target comparison]
  E --> H
  H --> I[Dashboard refresh]
  H --> J[AI-drafted summary of variances]
  J --> K{MIS approves?}
  K -- Yes --> L[Role-based distribution email/WhatsApp/PDF]
  K -- No --> J
  L --> M[Audit log + action tracker]
```

---

## 3. Example B — Daily attendance & monthly OT

| # | Step | Who / tool | Time (Estimate) | Failure points | Automation |
|---|---|---|---|---|---|
| 1 | Export punches from device software | HR/MIS, ZKBio Time or device USB [6] | 10–20 min | Devices offline; missed export | Scheduled pull via device software API (ZKTeco lists an API doc [6], Vendor claim) or an HRIS integration |
| 2 | Map to employee master & roster | Excel VLOOKUP | 20–40 min | New joiners missing; roster changes | Master sync; roster table |
| 3 | Compute late/absent/OT | Excel formulas | 20–30 min | Night-shift crossover, holidays | Shift rule engine with holiday calendar |
| 4 | Missing-punch list | MIS | 10 min | Ignored | Auto list to line managers |
| 5 | Regularisation approvals | Managers | days | Lost emails | Approval workflow (**human**) |
| 6 | Monthly summary for payroll | MIS → Accounts | 1–2 h | Unapproved edits feeding payroll | Locked period + approval before export |

Human-controlled: approvals, disciplinary decisions, handling personal data (biometrics are sensitive). **Recommendation:** never let an AI agent edit attendance records. Let it only flag them.

```mermaid
flowchart LR
  D[Biometric devices] --> P[Scheduled pull] --> R[Shift rules] --> E{Exceptions?}
  E -- yes --> M[Manager approves/regularises] --> L
  E -- no --> L[Locked daily attendance] --> Pay[Monthly payroll export after HR sign-off]
```

## 4. Example C — Inventory & stock

| # | Step | Who / tool | Time (Estimate) | Failure points | Automation |
|---|---|---|---|---|---|
| 1 | Collect warehouse/branch stock sheets | Store keepers → MIS | 20–30 min | Different units/codes | ERP export or upload portal + UoM mapping |
| 2 | Roll forward (opening + in − out) | Excel | 30 min | Unposted transfers → negative stock | Pipeline computation; negative-stock rule |
| 3 | Ageing / slow-moving | Excel | 20 min | Wrong receipt dates | Automated ageing buckets |
| 4 | Re-order alerts | MIS | 15 min | Missed | Threshold alerts to procurement |
| 5 | Physical count reconciliation | Stores + MIS | hours (monthly) | Unexplained variance | Variance report; **human approval of write-offs** |

## 5. Example D — Expenses

| # | Step | Who / tool | Time (Estimate) | Failure points | Automation |
|---|---|---|---|---|---|
| 1 | Collect claims/vouchers | Departments → Accounts | – | Paper, photos | Form/upload with OCR extraction + review |
| 2 | Categorise to cost centre/GL | Accounts/MIS | 30–60 min | Miscoding | Rules + AI suggestion, human confirms |
| 3 | Duplicate check | MIS | 15 min | Same receipt claimed twice | Hash/amount-date-vendor duplicate rule |
| 4 | Budget vs actual | Excel | 30 min | Stale budget | Versioned budget table; variance calc |
| 5 | Approve / report | Finance head | – | – | **Human approval mandatory** |

Evidence: in a vendor-sponsored survey, 41% of CFOs said error identification and correction is their biggest manual challenge [7] (Vendor claim).

## 6. Example E — Collections / receivables

| # | Step | Who / tool | Time (Estimate) | Failure points | Automation |
|---|---|---|---|---|---|
| 1 | Get bank statements + cash/mobile-money receipts | Accounts | 15–30 min | Multiple banks, formats | Statement import per bank profile |
| 2 | Match receipts to invoices | Excel XLOOKUP | 1–2 h | Partial payments, missing references | Rule-based matching (exact/tolerance/many-to-one) + exception queue |
| 3 | Ageing (0–30/31–60/61–90/90+) | Excel | 30 min | Wrong due dates | Automated ageing |
| 4 | Customer follow-up list | MIS → Sales | 15 min | Not acted on | Assigned follow-up tasks; reminder drafts (**human sends**) |
| 5 | Management collection report | MIS | 20 min | – | Scheduled report |

Human-controlled: applying unmatched payments, write-offs, customer communication tone and credit holds.

## 7. Example F — Operational performance (e.g. production line / service delivery)

| # | Step | Who / tool | Time (Estimate) | Failure points | Automation |
|---|---|---|---|---|---|
| 1 | Collect hourly/daily output sheets | Supervisors → MIS | 20–40 min | Handwritten, late | Tablet/form entry with validation |
| 2 | Compute KPIs (efficiency, defects, downtime) | Excel | 30 min | Inconsistent definitions | Central KPI dictionary |
| 3 | Compare to plan | Excel | 15 min | Plan changes not captured | Versioned plan table |
| 4 | Dashboard + alerts | BI | 15 min | Stale | Threshold alerts to line managers |
| 5 | Root-cause discussion | Management | meeting | – | AI-assisted drill-down; **human decides** |

---

## 8. Common patterns and failure points across workflows

| Pattern | Seen in | Main failure | Best automation lever |
|---|---|---|---|
| Heterogeneous file formats | A, C, D, E | Mapping errors | Per-source mapping profiles (AI-suggested, human-approved) |
| Missing submissions | A, B, F | Late or partial reports | Expected-grid completeness + reminders |
| Lookups to master data | All | Unmapped codes | Central master data + validation |
| Reconciliation | C, E | Unexplained variances | Rule matching + exception queue |
| Distribution | All | Wrong recipient / version | Role-based scheduled send after approval |
| Spreadsheet logic | All | Formula/range errors (field audits find errors in most operational spreadsheets [8]) | Move logic into a tested pipeline; keep Excel as I/O |

---

## Sources (all accessed 2026-12-22)

1. The Financial Express (BD), "10 Minute School is looking for an Executive in MIS" — https://thefinancialexpress.com.bd/jobs-and-opportunities/10-minute-school-is-looking-for-an-executive-in-mis
2. bdjobs.com Hot Jobs, ACI Premio Plastics, "Executive, Sales Administration" — https://hotjobs.bdjobs.com/jobs/ACI/aci1414.htm
3. CareerJet Bangladesh "Executive- MIS" (Akij Venture) — https://www.careerjet.com.bd/jobad/bdc0d34830d8daf038b7bf9e69a5ac0725 — *search snippet only*
4. Microsoft Learn, "Combine files overview – Power Query" — https://learn.microsoft.com/en-us/power-query/combine-files-overview
5. Microsoft Learn, "Configure scheduled refresh – Power BI" — https://learn.microsoft.com/en-us/power-bi/connect-data/refresh-scheduled-refresh
6. ZKTeco, "ZKBio Time" product page — https://www.zkteco.com/en/ZKBio_Time/ZKBioTime
7. PR Newswire / DataRails CFO survey (2022-04-14) — https://prnewswire.com/news-releases/datarails-survey-cfos-suffer-the-most-intensive-manual-work-in-the-c-suite-301525683.html
8. R. Panko, "Audits of Operational Spreadsheets" — https://panko.com/ssr/Audits.html
