# MIS Department Analysis — What an MIS Team Actually Does

- **Research date:** 2026-12-22
- **Author role:** MIS Domain Research Agent
- **Scope:** The 18 core responsibilities of a Management Information Systems (MIS) reporting team. For each one: the actual work, the tools, how it is done by hand today, how often, common errors, what can be automated, and what still needs human judgment. Includes a comparison of small, medium and large organisations, with a focus on South Asia and Bangladesh.
- **Claim labels:** **[Fact]** comes from a primary or official source. **[Vendor claim]** comes from a vendor or vendor-sponsored survey. **[Independent finding]** comes from academic or independent research. **[Recommendation / Estimate]** is analyst judgment. Citations appear as [n] and are listed in *Sources* at the end.

## Summary

"MIS" has two meanings, and a product has to serve the one that matches its buyers. In the academic sense, MIS means information systems for management. In South Asian job markets, "MIS Executive" usually names an **Excel-heavy reporting role**. That person collects data from departments, cleans and consolidates it, and sends daily, weekly and monthly reports and dashboards to management [1][3][4]. In some Bangladeshi organisations the same title instead means an **in-house IT or ERP developer or database administrator** [2]. Across both meanings, most of the time goes on collecting, reshaping and checking data rather than analysing it. One FP&A survey found 42% of time went to data gathering, 33% to administering processes, and only 25% to analysis [5] (Independent finding, 2019-era AFP/APQC data). This manual spreadsheet work is error-prone: Panko's compilation of field audits found errors in 83–91% of the operational spreadsheets audited [7]. The most automatable layer is collection, validation, consolidation, scheduled reports and distribution. Interpreting results, choosing targets, resolving exceptions and supporting decisions still need people.

---

## 1. What "MIS" means in practice

| Meaning | Typical title | Core work | Evidence |
|---|---|---|---|
| A. Reporting / analytics MIS (the most common meaning in South Asian job ads) | MIS Executive, MIS Officer, Executive – MIS, Sales Admin/MIS | Collecting departmental data; Excel/Sheets consolidation; daily, weekly and monthly reports; KPI dashboards | 10 Minute School (BD): "gather and analyze data from databases, spreadsheets, Google Data Studio", build reports and dashboards, SQL/Excel/Power BI/BigQuery/Metabase [1]. ACI Premio Plastics (BD, bdjobs): "daily, weekly, monthly sales reports", strong MS Excel [3]. Search-index snippets of Akij Venture and Betopia Group Executive-MIS ads mention daily sales reports, stock tracking and Excel/Google Sheets KPI dashboards [4] (full ad not retrievable; see Unverified) |
| B. Systems / ERP MIS | Senior Executive MIS, MIS Officer (IT) | In-house ERP module development, SQL database import, export and backup, user support | Amin Mohammad Foundation (BD): lead developer for the ERP Supply Chain module, ASP/PHP, MSSQL import/export/backup, "design data collection format" [2] |
| C. Academic MIS | Information systems / IS management | IT strategy, systems for decision support | Textbook definition (not the market this product targets) |

**Recommendation:** Build for Meaning A (reporting MIS). Treat Meaning B as an integration partner, the person who controls ERP and database access.

---

## 2. Responsibility-by-responsibility analysis

Frequency key: D = daily, W = weekly, M = monthly, Q = quarterly, A = ad hoc.

### 2.1 Data collection from departments
| Aspect | Detail |
|---|---|
| What the employee does | Chases branches and departments for their files (sales, stock, attendance, expenses), downloads email attachments and WhatsApp files, and exports data from ERP, POS or attendance devices [1][3][4] |
| Apps / sources | Email, WhatsApp/Telegram, Google Drive/OneDrive, ERP exports, POS, biometric attendance software (e.g. ZKTeco ZKBio Time, which generates attendance reports [12]) |
| Manual method today | Download → save to a dated folder → open each file → copy into a master workbook |
| Frequency | D (sales, attendance), W, M |
| Common errors / bottlenecks | Late or missing submissions; wrong template version; files overwritten; the wrong date's file used; staff time spent chasing people |
| Automatable | Submission portal or fixed upload folder, scheduled pulls from ERP/POS/attendance APIs, a submission tracker, automatic reminders. Power Query can combine every file in a folder **if they share a schema** [9] (Fact) |
| Human judgment | Escalating repeated late senders; accepting a late or partial submission |

### 2.2 Data entry & spreadsheet management
| Aspect | Detail |
|---|---|
| Does | Types in figures from paper or PDF; maintains master sheets (employee list, product list, branch list) |
| Apps | Excel, Google Sheets, paper registers, PDFs |
| Manual | Keying in data by hand, copy-paste, VLOOKUP to master lists |
| Frequency | D |
| Errors | Typos, wrong row or column, broken lookups after rows are inserted. Panko lists "mechanical" errors (slips) as a core category [7] |
| Automatable | Structured input forms with validation; OCR/AI extraction from PDFs and images, with review |
| Human | Confirming OCR or AI extractions where the source is ambiguous |

### 2.3 Data cleaning & validation
| Aspect | Detail |
|---|---|
| Does | Fixes date formats, trims text, maps branch and product names to master codes, checks totals against source |
| Apps | Excel (TRIM, Text-to-Columns, Power Query), Google Sheets |
| Manual | Rebuilds the same clean-up steps every cycle unless Power Query is used |
| Frequency | Every report cycle |
| Errors | Inconsistent rules between people; silent type conversion errors. In a vendor-commissioned survey, 41% of CFOs named "regular error identification and correction" their biggest manual challenge [6] (Vendor claim) |
| Automatable | Declarative validation rules (type, range, mandatory, referential), reusable mapping tables, data-quality scorecards |
| Human | Defining the rules; deciding what to do with records that fail validation |

### 2.4 Duplicate & missing record detection
| Aspect | Detail |
|---|---|
| Does | Finds double-entered invoices or punches, missing branches or days, gaps in serial numbers |
| Apps | Excel (COUNTIF, Remove Duplicates, conditional formatting), SQL |
| Manual | Visual scanning and ad-hoc formulas |
| Frequency | Every cycle |
| Errors | Over-deleting legitimate repeats (two genuine sales of equal value); missing a branch that sent nothing |
| Automatable | Key-based and fuzzy duplicate rules; completeness checks against the expected entity × date grid |
| Human | Deciding whether a suspected duplicate is real |

### 2.5 Data reconciliation between systems
| Aspect | Detail |
|---|---|
| Does | Matches ERP vs POS sales, bank statements vs collections, stock ledger vs physical count, payroll vs attendance |
| Apps | ERP/accounting (e.g. Tally, SAP, Odoo), bank statements, Excel |
| Manual | Side-by-side sheets, VLOOKUP/XLOOKUP matching, manual tick-off |
| Frequency | D (cash/bank), M (period close) |
| Errors | Timing differences treated as errors; partial matches; unexplained variances left to carry forward |
| Automatable | Rule-based matching (exact, tolerance, many-to-one), exception queue, ageing of unmatched items |
| Human | Explaining and approving variances; posting adjustments (high financial risk) |

### 2.6 Daily / weekly / monthly report preparation
| Aspect | Detail |
|---|---|
| Does | Refreshes the template, pastes new data, updates pivots and charts, writes a short commentary. Job ads repeatedly list "daily, weekly, monthly" reports [1][3] |
| Apps | Excel, PowerPoint, Google Sheets, Power BI / Looker Studio |
| Manual | The same steps every cycle; often an early-morning deadline before management meetings |
| Frequency | D / W / M |
| Errors | Stale data; a pivot not refreshed; a formula range that does not extend to new rows |
| Automatable | Scheduled refresh and generation (Power BI Pro allows up to 8 scheduled refreshes/day; Premium/Fabric up to 48 [10], Fact); templated PDF/Excel output |
| Human | Commentary, highlighting what matters, sign-off before sending |

### 2.7 Excel & Google Sheets management
| Aspect | Detail |
|---|---|
| Does | Maintains workbooks, macros, protection, sharing, version history |
| Apps | Excel (VBA, Power Query), Google Sheets (Apps Script) |
| Manual | Personal workbooks; macros only the author understands |
| Frequency | Continuous |
| Errors | Key-person dependency; broken links; version sprawl ("final_v3_REAL.xlsx"). Field audits report errors in most operational spreadsheets: 83% weighted across 163 audited sheets, 91% in the stricter "Core 5" set [7]; a 2004 report cited 49 of 54 audited sheets (91%) [8] (Independent finding) |
| Automatable | Moving logic out of spreadsheets into a governed pipeline; keeping Excel as the input and output format |
| Human | Ad-hoc analysis (Excel remains the analyst's tool) |

### 2.8 Sales & revenue reporting
| Aspect | Detail |
|---|---|
| Does | Branch- and SKU-wise sales, target vs achievement, growth vs last period, salesperson rankings [3][4] |
| Apps | POS, ERP, distributor DMS, Excel |
| Manual | Consolidating branch files, computing achievement %, emailing to management |
| Frequency | D (flash), W, M |
| Errors | Returns and discounts handled inconsistently; target sheet out of date; currency and VAT confusion |
| Automatable | Fully automated consolidation, target comparison and alerting |
| Human | Setting targets; explaining shortfalls; deciding incentives |

### 2.9 Inventory & stock reporting
| Aspect | Detail |
|---|---|
| Does | Stock positions, ageing, re-order alerts, stock movement, slow-moving items [4] |
| Apps | ERP/inventory module, warehouse sheets |
| Manual | Opening + receipts − issues = closing, computed in Excel; checked against physical counts |
| Frequency | D / W / M |
| Errors | Unposted transfers; unit-of-measure mismatches; negative stock |
| Automatable | Stock roll-forward, re-order-point alerts, anomaly flags (negative or sudden swings) |
| Human | Write-offs, physical count variances, purchase decisions |

### 2.10 HR & attendance reporting
| Aspect | Detail |
|---|---|
| Does | Daily attendance, late/absent lists, overtime, leave balances, headcount; inputs to payroll [3] |
| Apps | Biometric devices / ZKBio Time [12], HRIS, Excel |
| Manual | Export punches → map to shift rosters → compute late/OT in Excel |
| Frequency | D, M (payroll) |
| Errors | Missing punches; night-shift date crossover; roster changes not reflected |
| Automatable | Device/API pulls, shift rule engine, exception list (missing punch) |
| Human | Approving regularisation, leave and disciplinary decisions; **sensitive personal data** |

### 2.11 Finance & expense reporting
| Aspect | Detail |
|---|---|
| Does | Expense summaries by cost centre, budget vs actual, cash position |
| Apps | Accounting system, bank statements, expense claim sheets |
| Manual | Classifying expenses, building budget variance tables |
| Frequency | W, M |
| Errors | Miscoding of expenses; duplicate claims; accrual timing. 41% of FP&A processes were reported as manual in a vendor survey of 200 CFOs [6] (Vendor claim) |
| Automatable | Category suggestion, duplicate-claim checks, budget variance computation |
| Human | Approving claims, judging policy compliance, accounting treatment |

### 2.12 Procurement & operational reporting
| Aspect | Detail |
|---|---|
| Does | PO status, supplier lead times, pending GRNs, production/output (e.g. garments line efficiency, per a search snippet [4]) |
| Apps | ERP purchase/production modules, Excel |
| Manual | PO trackers in Excel updated by email |
| Frequency | D / W |
| Errors | Stale status; free-text supplier names |
| Automatable | Status pulls, overdue alerts, supplier scorecards |
| Human | Supplier negotiation and selection, exception follow-up |

### 2.13 KPI tracking & performance monitoring
| Aspect | Detail |
|---|---|
| Does | Maintains KPI definitions and computes them against targets [1][4] |
| Apps | Excel scorecards, BI tools |
| Manual | Recomputing every cycle; definitions live in people's heads |
| Frequency | D / W / M |
| Errors | Inconsistent KPI definitions across departments |
| Automatable | Central KPI dictionary, threshold alerts |
| Human | Choosing KPIs and targets; interpreting trade-offs |

### 2.14 Dashboard development & maintenance
| Aspect | Detail |
|---|---|
| Does | Builds dashboards in Excel, Looker Studio, Power BI or Metabase [1] |
| Apps | Power BI, Looker Studio, Metabase, Tableau |
| Manual | Dashboards built over manually refreshed spreadsheets |
| Frequency | Build A; maintain W |
| Errors | Refresh failures (Power BI disables a schedule after 4 consecutive failures [10], Fact); stale sources |
| Automatable | Templated dashboards over a clean model; refresh monitoring |
| Human | Layout choices; what management actually needs |

### 2.15 ERP / CRM / database management
| Aspect | Detail |
|---|---|
| Does | Master data upkeep, user support, data import/export, backups, sometimes in-house development (Meaning B) [2] |
| Apps | ERP (in-house or packaged), CRM, MSSQL/MySQL |
| Manual | Bulk imports via Excel templates; manual backups |
| Frequency | D / A |
| Errors | Bad imports corrupting masters; no audit trail |
| Automatable | Validated import pipelines, scheduled backups, master-data change requests |
| Human | Schema and access decisions; change approval |

### 2.16 Management decision support
| Aspect | Detail |
|---|---|
| Does | Ad-hoc analysis requests ("why did branch 3 drop?"), scenario tables, meeting packs [1] |
| Apps | Excel, PowerPoint, BI |
| Manual | Rushed one-off analysis |
| Frequency | A (frequent) |
| Errors | Analysis built on unvalidated data; no reproducibility |
| Automatable | AI-assisted natural-language Q&A over **governed** data, with drill-downs |
| Human | Causal interpretation, recommendations, accountability for decisions |

### 2.17 Report distribution & follow-up
| Aspect | Detail |
|---|---|
| Does | Emails reports, posts to WhatsApp groups, chases action items |
| Apps | Outlook/Gmail, WhatsApp, Teams |
| Manual | Composing emails and attaching files by hand |
| Frequency | D / W / M |
| Errors | Wrong recipient (data leak); wrong version attached; no read tracking |
| Automatable | Role-based scheduled distribution; action tracker. Note platform limits, e.g. Apps Script MailApp allows 100 recipients/day on consumer accounts and 1,500 on Workspace [11] (Fact) |
| Human | Approving distribution of sensitive reports; deciding follow-up |

### 2.18 Documentation & data governance
| Aspect | Detail |
|---|---|
| Does | Documents processes and methods [1]; controls access; keeps backups |
| Apps | Word, shared drives, sometimes nothing |
| Manual | Rarely done; knowledge stays in the person |
| Frequency | A |
| Errors | Key-person risk; no lineage ("where did this number come from?") |
| Automatable | Auto-generated lineage, audit logs, KPI dictionary, access logs |
| Human | Policy ownership, access approvals, retention decisions |

---

## 3. MIS structure by organisation size

| Dimension | Small business (≈10–100 staff) | Medium company (≈100–1,000) | Large enterprise (1,000+) |
|---|---|---|---|
| MIS staffing | None or 1 person, often combined with accounts or sales admin (e.g. Sales Admin with reporting duties [3]) | 1–5 MIS executives under Finance, Sales Ops or the MD's office [1][4] | Central BI/data team plus departmental MIS analysts; separate IT/ERP team |
| Data sources | Excel, Tally/accounting, WhatsApp, a POS | ERP (in-house or packaged), POS, biometric attendance, Google Sheets [1][2][12] | SAP/Oracle/Dynamics, data warehouse, CRM |
| Tooling | Excel/Sheets only | Excel + Power Query, Looker Studio / Power BI / Metabase, some SQL [1] | Enterprise BI, ETL/ELT, data governance tooling |
| Main pain | No time; no standard templates | Many branches and formats; consolidation and reconciliation overload | Governance, access control, a backlog of change requests |
| Buying behaviour | Price-sensitive, wants packaged templates | Wants consolidation + automation without an enterprise project | Long procurement; security review; prefers existing stack |
| Fit for a new platform (**Recommendation**) | Low ARPU; needs a very simple product | **Strongest fit**: real pain, meaningful budget, low incumbent BI maturity | Hard to displace incumbents; niche add-ons only |

Staff ranges are analyst judgment, not a sourced classification.

**Bangladesh / South Asia notes**
- Job ads for "MIS" roles combine reporting and dashboards [1][3][4] with, in some cases, ERP development and database administration [2]. A product must handle both Excel-first workflows and direct database/ERP connections. (Fact from the ads; Recommendation for the product implication)
- Tools named in BD ads include Excel, Google Sheets, Google Data Studio, SQL, Power BI, BigQuery and Metabase [1]. Excel skills (pivots, lookups) are a baseline expectation [3][4].
- Biometric attendance devices are a common data source; ZKTeco's ZKBio Time markets attendance report generation and lists an API document for download [12] (Vendor claim).

---

## 4. Cross-cutting evidence on manual effort and error

| Claim | Figure | Type | Source |
|---|---|---|---|
| FP&A time split | 42% gathering data, 33% administering processes, 25% analysis (430+ respondents; survey year appears to be 2019, article dated 2023) | Independent finding (AFP/APQC, reported by vendor Vena) | [5] |
| Manual FP&A share | 41% of FP&A processes manual ≈ 10 h/week; 70% rely on Excel for budgeting (200 US/UK CFOs, firms ≤500 staff, Feb 2022) | Vendor claim (DataRails) | [6] |
| Spreadsheet errors in field audits | 83% weighted average across 163 audited sheets; 91% in "Core 5" studies | Independent finding (Panko compilation) | [7] |
| Spreadsheet audits | 49 of 54 audited spreadsheets had errors (≈91%), as reported in 2004 | Independent finding (press report) | [8] |
| Cost of poor data quality | "At least $12.9M/year on average" (Gartner, 2020 research) | Analyst firm, **secondary citation only** (Gartner page returned 403) | [13] |

---

## Sources (all accessed 2026-12-22)

1. The Financial Express (BD), "10 Minute School is looking for an Executive in MIS" (posted 2023-03-22) — https://thefinancialexpress.com.bd/jobs-and-opportunities/10-minute-school-is-looking-for-an-executive-in-mis
2. The Business Standard (BD) jobs, "Senior Executive, MIS" — Amin Mohammad Foundation (deadline 2021-02-19) — https://www.tbsnews.net/node/188986
3. bdjobs.com Hot Jobs, ACI Premio Plastics, "Executive, Sales Administration" (deadline 2022-08-09) — https://hotjobs.bdjobs.com/jobs/ACI/aci1414.htm
4. CareerJet Bangladesh, "Executive- MIS" listings (Akij Venture, Betopia Group, Evitex Dress Shirt) — https://www.careerjet.com.bd/jobad/bdc0d34830d8daf038b7bf9e69a5ac0725 and https://www.careerjet.com.bd/jobad/bde9276fb735c051025ce6d35228e0eae5 — *only search-engine snippets seen; the pages returned a bot-verification wall*
5. Vena Solutions blog, "Time spent on analysis" (citing AFP/APQC FP&A survey) — https://www.venasolutions.com/blog/time-spent-on-analysis
6. PR Newswire / DataRails, "DataRails Survey: CFOs Suffer the Most Intensive Manual Work in the C-Suite" (2022-04-14) — https://prnewswire.com/news-releases/datarails-survey-cfos-suffer-the-most-intensive-manual-work-in-the-c-suite-301525683.html
7. R. Panko, Spreadsheet Research — "Audits of Operational Spreadsheets" — https://panko.com/ssr/Audits.html
8. Computerworld, "Sidebar: Oops!" (2004-05-24) — https://www.computerworld.com/article/1704893/sidebar-oops.html
9. Microsoft Learn, "Combine files overview – Power Query" — https://learn.microsoft.com/en-us/power-query/combine-files-overview
10. Microsoft Learn, "Configure scheduled refresh – Power BI" — https://learn.microsoft.com/en-us/power-bi/connect-data/refresh-scheduled-refresh
11. Google for Developers, "Quotas for Google Services" (Apps Script) — https://developers.google.com/apps-script/guides/services/quotas
12. ZKTeco, "ZKBio Time" product page — https://www.zkteco.com/en/ZKBio_Time/ZKBioTime
13. IBM, "What is data quality?" (cites Gartner, "How to Improve Your Data Quality", 2021) — https://www.ibm.com/topics/data-quality ; Gartner topic page (403 at access): https://www.gartner.com/en/data-analytics/topics/data-quality
