# Automation Opportunity Matrix — MIS Tasks

- **Research date:** 2026-12-22
- **Author role:** MIS Domain Research Agent
- **Scope:** For each of the 18 MIS responsibilities (see MIS_DEPARTMENT_ANALYSIS.md), the fitting automation techniques, ratings on eight criteria, and a classification into one of four automation classes.
- **Claim labels:** **All ratings, time-savings and priorities in this file are Recommendation / Estimate (analyst judgment)** unless a citation [n] is attached. Cited capability limits are **Fact** (official documentation). Survey figures are tagged.

## Summary

Collection, consolidation, validation, scheduled reporting and distribution are the highest-value and lowest-risk targets. They are deterministic and repeated daily, and they consume the most time: FP&A staff report spending 42% of their time gathering data and 33% administering processes [1] (Independent finding). Reconciliation, expense categorisation and data extraction from documents can be **mostly automated with human review**. AI agents fit best in an *assistive* role: suggesting column mappings, drafting commentary, answering questions over governed data. They should not post adjustments or send sensitive reports unaided. This follows OWASP's guidance on "Excessive Agency" for LLM systems: least privilege, authorization enforced outside the model, and human approval for high-impact actions [2] (Fact: industry security guidance). Target setting, KPI choice, variance explanation and management decisions stay primarily human-controlled.

---

## 1. Technique key

| Code | Technique | Best for | Limits / notes |
|---|---|---|---|
| PY | Python scripts (pandas etc.) | Parsing messy files, rules, matching | Needs hosting, testing, and someone to maintain it |
| PQ | Excel / Power Query | Combining same-schema files, repeatable cleaning | Combine Files requires the same file type and structure [3] (Fact) |
| SQL | SQL queries / views | Aggregation, reconciliation, KPIs | Needs data in a database |
| API | System APIs / connectors | ERP, POS, attendance (e.g. ZKBio Time lists an API doc [4], Vendor claim) | Many local or in-house systems have no API |
| ETL | ETL/ELT pipelines | Scheduled ingest → clean → load | Infrastructure cost |
| WF | Workflow automation (approvals, reminders) | Submission chasing, approvals, distribution | Platform quotas, e.g. Apps Script triggers 90 min/day consumer, 6 h/day Workspace; 6 min per execution [5] (Fact) |
| RPA | Robotic process automation (UI bots) | Systems without APIs; Microsoft positions desktop RPA for legacy apps lacking API access [6] (Vendor claim) | Brittle when UIs change |
| AI | AI agents / LLMs | Mapping suggestions, extraction, summaries, NL Q&A | Can be confidently wrong; must be constrained [2] |
| BI | BI platforms (Power BI, Looker Studio, Metabase) | Dashboards, scheduled refresh | Power BI Pro up to 8 refreshes/day; Premium/Fabric 48; schedule disabled after 4 consecutive failures [7] (Fact) |
| SCH | Scheduled jobs (cron/scheduler) | Time-based triggers | Needs monitoring and alerting |

## 2. Rating scale

- **Feasibility / Time savings / Priority:** H = high, M = medium, L = low.
- **Complexity / Integrations / Data-quality requirement / Risk of incorrect output:** H = high (harder or riskier), M, L.
- **Human approval:** Required / Review / Optional.
- **Classes:** **FA** = Fully automatable · **MA** = Mostly automatable with human review · **AI-D** = AI-assisted but decision-dependent · **HC** = Primarily human-controlled.

## 3. Matrix

| # | Task | Fitting techniques | Feasibility | Tech complexity | Required integrations | Data-quality req. | Expected time savings (Estimate) | Risk of incorrect output | Human approval | Priority | Class |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Data collection from departments | WF, API, SCH, ETL, (RPA) | H | M | Email/Drive, ERP/POS/attendance APIs | M | H (60–80%) | L | Optional | **H** | FA |
| 2 | Data entry & spreadsheet management | Forms + validation, AI (OCR/extraction), PY | M | M | Forms, document storage | M | M–H (40–70%) | M | Review (for extraction) | H | MA |
| 3 | Data cleaning & validation | PY, PQ, SQL, rule engine | H | M | Master data | H | H (60–80%) | M | Review exceptions | **H** | MA |
| 4 | Duplicate / missing record detection | SQL, PY, rules | H | L | Master data, expected-entity list | M | H (70–90%) | L–M | Review suspected duplicates | **H** | FA (missing) / MA (duplicates) |
| 5 | Reconciliation between systems | SQL, PY, ETL, rule matching | M–H | H | ERP, bank, POS, payroll | H | M–H (50–70%) | H (financial) | **Required** for adjustments | H | MA |
| 6 | Daily/weekly/monthly report preparation | ETL, SQL, BI, SCH, templating | H | M | Clean data layer | H | H (70–90%) | M (if upstream bad) | Review before send | **H** | FA (generation) / MA (sign-off) |
| 7 | Excel & Google Sheets management | PQ, Apps Script, PY; migrate logic to pipeline | M | M | Excel/Sheets, Drive | M | M (30–50%) | M | Optional | M | MA |
| 8 | Sales & revenue reporting | ETL, SQL, BI, SCH, AI (commentary) | H | M | POS/ERP, target master | H | H (70–90%) | M | Review commentary | **H** | FA (numbers) / MA (narrative) |
| 9 | Inventory & stock reporting | ETL, SQL, BI, alerts | H | M–H | ERP inventory, warehouse | H | M–H (50–70%) | M | Required for write-offs | H | MA |
| 10 | HR & attendance reporting | API, ETL, rule engine (shifts), WF | H | M–H | Biometric software/HRIS [4], roster | H | H (60–80%) | M (sensitive) | **Required** for regularisation & payroll | H | MA |
| 11 | Finance & expense reporting | ETL, SQL, AI (categorisation), WF | M–H | M | Accounting system, budget | H | M–H (40–70%) | H | **Required** | M–H | MA |
| 12 | Procurement & operational reporting | API/ETL, SQL, BI, alerts | M–H | M | ERP purchase/production | M | M (40–60%) | M | Review | M | MA |
| 13 | KPI tracking & monitoring | SQL, BI, SCH, alert rules | H | M | KPI dictionary, all sources | H | M–H (50–70%) | M | Optional (definitions need approval) | H | FA (calc) / HC (definitions) |
| 14 | Dashboard development & maintenance | BI, templates, refresh monitoring | M | M | BI tool, data layer | H | M (30–50%) | M | Review new dashboards | M | MA |
| 15 | ERP / CRM / database management | ETL (validated imports), SCH (backups), WF (change requests) | M | H | ERP/DB admin access | H | L–M (20–40%) | H (corruption) | **Required** for schema/master changes | M | HC (changes) / FA (backups) |
| 16 | Management decision support | AI (NL Q&A over governed data), BI drill-down | M | H | Semantic layer, all sources | H | M (30–50%) | **H** (plausible-but-wrong answers) | **Required** (human interprets) | M | AI-D |
| 17 | Report distribution & follow-up | WF, SCH, email/chat APIs | H | L | Email/WhatsApp/Teams, role directory | L | H (80–95%) | M (wrong recipient = data leak) | Review/approve sensitive reports | **H** | FA (routine) / MA (sensitive) |
| 18 | Documentation & data governance | Auto lineage, audit logs, KPI dictionary, access workflows | M | M | Platform-internal | M | M (30–50%) | L | **Required** for access/policy | M | HC (policy) / FA (logging) |

## 4. Classification summary

| Class | Tasks | Why |
|---|---|---|
| **Fully automatable** | 1 Collection · 4 Missing-record detection · 6 Report generation · 8 Sales numbers · 13 KPI calculation · 17 Routine distribution · 18 Audit logging · 15 Backups | Deterministic rules over known inputs; errors are detectable (completeness, refresh status) |
| **Mostly automatable with human review** | 2 Data entry/extraction · 3 Cleaning & validation · 4 Duplicate confirmation · 5 Reconciliation · 7 Spreadsheet mgmt · 9 Inventory · 10 Attendance · 11 Expenses · 12 Procurement/ops · 14 Dashboards | Machines do the bulk; ambiguous cases go to an exception queue; money, payroll and personal data need sign-off |
| **AI-assisted but decision-dependent** | 16 Decision support · narrative commentary for 6/8 · mapping suggestions for 1/3 | LLM output is useful but can be wrong; a person decides whether to act [2] |
| **Primarily human-controlled** | 13 KPI & target definition · 15 ERP schema/master changes · 18 Governance policy & access approval · write-offs, adjustments, disciplinary actions | Accountability, policy and authority decisions |

## 5. Short justifications for key ratings

- **Collection, validation and distribution get high priority:** these are where staff time goes [1], and job ads list "daily, weekly, monthly" reporting as a core duty [8][9]. They are rule-based, so outputs can be checked deterministically.
- **Reconciliation is MA, not FA:** matching rules handle most cases, but timing differences, partial payments and missing references need judgment, and adjustments carry financial risk.
- **Spreadsheet logic should move into a tested pipeline:** field audits report errors in most operational spreadsheets audited (83% weighted across 163; 91% in "Core 5") [10] (Independent finding). Excel should stay the input/output format users know, not the calculation engine.
- **Power Query alone is not enough for multi-format branch files:** Combine Files assumes identical structure [3]. Per-source mapping profiles (possibly AI-suggested, human-approved) close this gap.
- **AI agents must be scoped:** OWASP LLM06 (Excessive Agency) recommends minimal functionality and permissions, authorization outside the LLM, and human approval for high-impact actions [2]. In MIS terms: read-only access to governed data, write access only to drafts and exception queues, and human-approved sending.
- **RPA is a last resort:** use it only for systems with no API or export [6]. It is brittle and raises credential-handling concerns.
- **Platform quotas matter for SMB builds on Google/Microsoft tools:** Apps Script trigger runtime and email limits [5], and Power BI refresh caps [7], constrain "no-infrastructure" approaches as volume grows.

## 6. Suggested implementation priority (Recommendation)

| Wave | Capabilities | Classes covered |
|---|---|---|
| 1 (MVP) | Submission portal/inbox ingest → mapping profiles → validation rules → completeness check → consolidated sales/attendance report → approved distribution → audit log | FA + MA |
| 2 | Reconciliation engine (bank/collections, stock), expense categorisation with review, KPI dictionary + alerts | MA |
| 3 | AI assistant: mapping suggestions, variance commentary drafts, NL Q&A over governed data (read-only) | AI-D |
| 4 | Governance: lineage, role-based access workflows, retention policies | HC support |

---

## Sources (all accessed 2026-12-22)

1. Vena Solutions blog, "Time spent on analysis" (citing AFP/APQC FP&A survey, 430+ respondents) — https://www.venasolutions.com/blog/time-spent-on-analysis
2. OWASP GenAI Security Project, "LLM06:2025 Excessive Agency" — https://genai.owasp.org/llmrisk/llm062025-excessive-agency/
3. Microsoft Learn, "Combine files overview – Power Query" — https://learn.microsoft.com/en-us/power-query/combine-files-overview
4. ZKTeco, "ZKBio Time" product page — https://www.zkteco.com/en/ZKBio_Time/ZKBioTime
5. Google for Developers, "Quotas for Google Services" (Apps Script) — https://developers.google.com/apps-script/guides/services/quotas
6. Microsoft Learn training, "Robotic process automation" module introduction — https://learn.microsoft.com/en-us/training/modules/robotic-process-automation/1-introduction — *seen via search snippet only*
7. Microsoft Learn, "Configure scheduled refresh – Power BI" — https://learn.microsoft.com/en-us/power-bi/connect-data/refresh-scheduled-refresh
8. The Financial Express (BD), "10 Minute School is looking for an Executive in MIS" — https://thefinancialexpress.com.bd/jobs-and-opportunities/10-minute-school-is-looking-for-an-executive-in-mis
9. bdjobs.com Hot Jobs, ACI Premio Plastics, "Executive, Sales Administration" — https://hotjobs.bdjobs.com/jobs/ACI/aci1414.htm
10. R. Panko, "Audits of Operational Spreadsheets" — https://panko.com/ssr/Audits.html
