# Automating MIS Data Collection, Entry, Cleaning and Organisation

Research date: 2026-12-26. Scope: only the repetitive intake work of MIS staff, from departments to one central store. Reporting, dashboards and AI assistants are out of scope here; see the other files in `research/`.

Evidence labels (same as the rest of `research/`): **[F]** fact from an official or primary source · **[V]** vendor claim · **[I]** independent finding · **[R]** our recommendation or inference. Numbers in brackets point to the source list at the end.

---

## 1. Current MIS data-entry workflows

The work has the same five steps in every department. Only the source and the format change.

| Step | What the MIS person does today | Time sink |
|---|---|---|
| 1. Collect | Waits for files from each department (email attachment, WhatsApp, shared drive, printed sheet), chases the late ones | Chasing, re-asking for wrong versions |
| 2. Enter | Copies the rows into the master Excel or the ERP by hand; retypes paper or PDF figures | Typing, column-by-column copy |
| 3. Clean | Fixes dates, numbers stored as text, "12,500/-", spelling of names and codes, merged cells | Same fixes every day |
| 4. Validate | Looks for missing days, duplicates, totals that don't add up, codes that don't exist | Done by eye, often skipped under time pressure |
| 5. Organise | Pastes into one consolidated workbook per period, keeps versions, answers "which file is right?" | Version confusion, no audit trail |

**[I]** Evidence that this is common: 93% of finance teams use spreadsheets for reporting daily or weekly (AFP 2025, n=362) [1]; up to 45% of FP&A time goes on cleaning and reconciling data [1]; field audits found errors in most operational spreadsheets [1]. No survey was found for non-finance MIS teams or for Bangladesh, so the size of the problem there is an assumption until customer interviews confirm it.

### By department

| Department | Typical source | Typical format | Main repetitive task | Can be pulled automatically? |
|---|---|---|---|---|
| Sales | POS, ERP, branch/rep sheets | CSV/Excel export, daily | Combine branch files, remove duplicates, total by day | Yes when there is a POS/ERP export; otherwise file upload |
| Finance & Accounts | Tally/ERP, bank statements | Ledger export, bank CSV/PDF | Copy vouchers, match bank to books | Tally/ERP: yes (agent or API). Bank PDF: OCR, with review |
| HR | Attendance machine, HR sheet | Device CSV, Excel | Merge punches, find missing punches, headcount | Device export: yes |
| Inventory | ERP stock, warehouse sheet | Excel/CSV | Opening + in − out = closing check, stock by item | Yes from ERP; sheets by upload |
| Procurement | Purchase orders, supplier invoices | Excel, PDF invoices | Retype invoice lines, match PO ↔ invoice ↔ receipt | PDF invoices: OCR/IDP, with review |
| Operations / Production | Floor sheets, Google Sheets | Sheets, Excel, paper | Daily output, efficiency, downtime | Google Sheets: yes (API). Paper: photo + OCR |
| Marketing | Ad platforms, CRM | API, CSV | Copy spend and leads into one sheet | Yes (platform APIs / CRM export) |

**[R]** The pattern: wherever a system exists (ERP, POS, device, CRM, ad platform), the data can be pulled. Wherever a person types into Excel, the file can be accepted as it is and mapped once. Paper and PDF need OCR plus human review.

---

## 2. Automation methods compared

| Method | How it works | Best for | Limitations | Complexity |
|---|---|---|---|---|
| **File intake + saved column mapping** (Python, pandas/openpyxl) | Accept any Excel/CSV, detect the header row, map columns once per sender, then apply automatically | Department Excel files in different layouts | A new layout needs one new mapping; free-text cells still need rules | Low–medium |
| **Excel Power Query** | Built-in Excel ETL: combine files from a folder, transform steps | One analyst, files with the same layout | "Combine files" expects the same schema [1]; no validation workflow, no audit trail, lives on one PC | Low |
| **Google Sheets API** | Read the sheet on a schedule | Teams that already work in Sheets | 300 read requests/min per project, 60/min per user; 429 on overrun, needs backoff [5] | Low |
| **Email intake** (IMAP) | Read a mailbox, take attachments, identify the sender | Departments that already email files | Sender identity rests on SPF/DMARC; subjects are inconsistent | Low |
| **Email parsers (SaaS)** | Template/AI extraction from email bodies and PDFs | Orders, invoices arriving by email | Parseur: free 20 pages/month; paid $49 (100 pages) to $269 (3,000 pages) per month [6]; data leaves the company | Low (no code) |
| **API / database pull** | Scheduled query or API call into the central DB | ERP, CRM, POS with an API or readable DB | Needs credentials and IT access; schema changes break it | Medium |
| **ELT connector platforms** (Airbyte, Fivetran) | Pre-built connectors copy SaaS/DB data into a warehouse | Companies with many SaaS sources | Fivetran: free up to 500,000 monthly active rows, paid by quote, $5 base charge per connection from 2026 [3]. Airbyte: self-host free but you run it; cloud billed in credits; licence terms differ by component [2]. Neither handles messy human Excel or Tally desktop | Medium |
| **Local agent for desktop software** | Small program on the office PC reads the desktop app (e.g. TallyPrime's XML port) and pushes data out | Tally and other desktop ERPs | Must be installed and kept running on that PC | Medium |
| **RPA** (Power Automate Desktop, UiPath) | A bot clicks through screens like a person | Old systems with no export or API | Breaks when the screen changes; Power Automate: $15/user/month attended, $150/bot/month unattended [4] | Medium–high, ongoing maintenance |
| **OCR / document AI** (Azure Document Intelligence, UiPath Document Understanding) | Reads scanned PDFs and photos into fields | Supplier invoices, bank PDFs, paper sheets | Billed per page/operation [7][8]; accuracy varies with scan quality, so a person must check low-confidence fields | Medium |
| **AI (LLM) assistance** | Suggests column mappings, extracts fields from messy text, explains errors | New layouts, free-text cells | Can be wrong; must never change records silently; cost per call; data leaves the company unless self-hosted | Medium |
| **Rule-based validation** | Required fields, types, ranges, lookups, key uniqueness, sum checks | Every source | Rules must be written per data type | Low |
| **Probabilistic matching** (e.g. Splink, open source) | Scores record pairs to find near-duplicates without a shared ID | Customer/supplier/employee lists with spelling variants | Needs tuning and review; overkill for coded data [9] | Medium–high |
| **Scheduled sync** | Jobs run at set times; each run imports only new/changed rows | All pull-based sources | Needs idempotent loads so re-runs don't duplicate data | Low–medium |

**[R]** Order of preference: pull from the system → accept the file as-is with a saved mapping → OCR with review → RPA only as a last resort.

---

## 3. Cleaning, validation and duplicate detection

| Problem | Automatic fix or check | Human needed? |
|---|---|---|
| Header row not on row 1, merged title rows | Detect header row; skip blank/title rows | Only first time (confirm mapping) |
| Numbers as text, "12,500/-", "Tk 500", Bangla digits | Normalise to numbers | No |
| Mixed date formats | Parse known formats; reject ambiguous ones | When ambiguous (e.g. 03/04) |
| Codes that don't exist (item, employee, branch) | Lookup against master lists | Yes: add to master or correct the file |
| Missing required values | Block the row, tell the sender | Sender fixes |
| Exact duplicates (same key twice in one file) | Unique key per data type (e.g. bill no + line) | No |
| Same file sent twice / new version | File hash; a later version replaces the earlier one, history kept | No |
| Near-duplicates (spelling variants) | Fuzzy/probabilistic match, flagged for review | Yes |
| Totals that don't add up (qty × price ≠ amount) | Rule check, warning | Yes, decide which is right |
| Missing submissions (department didn't send) | Expected-vs-received check at cutoff time, automatic reminder | Escalation only |
| Unusual values (sudden spike) | Threshold or deviation alert | Yes, interpret |

---

## 4. Existing software and what it can't do

| Product | Category | Automates | Does not automate (for MIS intake) |
|---|---|---|---|
| Excel Power Query | Desktop ETL | Combining same-layout files, transforms | Collection, chasing, per-sender layouts, validation workflow, audit |
| Power Automate | Workflow + RPA | Email/file triggers, bots, AI Builder | Every flow is hand-built; MIS domain rules are yours to write [4] |
| Zapier / Make / n8n | Workflow | App-to-app triggers | Messy Excel, validation, expected-submission tracking |
| Airbyte / Fivetran | ELT connectors | SaaS/DB → warehouse | Human-made Excel, Tally desktop, cleaning rules, approvals [2][3] |
| Coefficient | Sheets/Excel connector | Scheduled refresh into sheets | Accepting files from people, validation [1] |
| Parseur, Docparser-type tools | Email/PDF parsing | Extracting fields from emails/PDFs | Consolidation, master-data checks, MIS workflow [6] |
| Azure Document Intelligence, UiPath DU | Document AI / OCR | Reading invoices, forms, scans | Everything after extraction [7][8] |
| Alteryx, Tableau Prep | Analyst data prep | Powerful cleaning flows | Needs a skilled analyst; price [1] |
| ERP (Odoo, ERPNext, SAP, Tally) | System of record | Data entered in the ERP itself | Data from departments not on the ERP, cross-system consolidation |

**[R]** Gap: each tool covers one piece. None of them, out of the box, does the whole MIS intake loop: *expect* a file from each department by a deadline, *accept* it in any layout, *validate* it against master data, *tell the sender* what is wrong, *keep versions and an audit trail*, and *store it centrally*. Today a person or a hand-built chain of three or four tools does that.

---

## 5. Recommended approach for large businesses

1. **Pull wherever a system exists.** ERP/POS/HR device/CRM: scheduled API or DB pull, or a local agent for desktop software (Tally). This removes typing entirely for those sources.
2. **Accept human files as they are.** Departments keep their own Excel/Sheets layout. MIS maps it once; after that, every upload (web, email, Google Sheet link) is mapped automatically.
3. **One validation engine for every source.** The same rules run whether data was pulled, uploaded or OCR'd: types, required fields, master lookups, keys, sum checks.
4. **Send errors back to the source.** The sender gets the exact row and reason and resubmits. MIS stops being the person who fixes other departments' files.
5. **OCR only for paper/PDF, with review.** Low-confidence fields go to a person; nothing is written without confirmation.
6. **AI as a helper, never as the writer.** Suggest mappings and explain errors; a person approves. All AI actions are logged.
7. **One central database, organised by department, data type and date**, with versions and an append-only audit log, so "which file is right?" always has one answer.

**What still needs a person:** confirming the first mapping for a new layout; correcting values the rules can't decide (ambiguous dates, unknown codes, near-duplicates, totals that disagree); approving OCR'd figures; deciding what an unusual value means; granting access to source systems.

---

## 6. Architecture: how data moves

```mermaid
flowchart LR
  subgraph Sources
    S1[Sales: POS / ERP]
    S2[Finance: Tally / bank]
    S3[HR: attendance device]
    S4[Inventory / Procurement: ERP, Excel, PDF invoices]
    S5[Operations: Google Sheets, paper]
    S6[Marketing: CRM / ad platforms]
  end
  subgraph Intake
    P[Scheduled pull<br/>API / DB / Sheets]
    A[Local agent<br/>Tally]
    U[Upload: web / email]
    O[OCR + review]
  end
  S1 --> P
  S6 --> P
  S5 --> P
  S2 --> A
  S3 --> U
  S4 --> U
  S4 --> O
  S5 --> O
  P --> M
  A --> M
  U --> M
  O --> M
  M[Mapping<br/>saved per sender] --> V[Validation<br/>types, masters, keys, sums]
  V -->|errors| R[Back to sender]
  R --> U
  V -->|accepted| DB[(Central DB<br/>by department, type, date<br/>versions + audit log)]
  DB --> X[Exports / BI / reports]
```

---

## 7. What the MIS Platform already does, and the gaps

Compared with section 5, checked against the code on 2026-12-26.

| Capability | Status in the platform |
|---|---|
| Expected submissions per sender and cutoff, reminders | Done (report types, status board, reminders) |
| Upload in any Excel/CSV layout, saved mapping per sender | Done (web portal, mapping) |
| Email intake (IMAP, per-sender token) | Done (`email_in.py`) |
| Local agent for Tally | Done (Tally connector, offline outbox) |
| API upload for other systems (API keys) | Done (`connector.py`) |
| Cleaning (BD number/date forms, Bangla digits) and validation rules, master lookups, keys, sum checks | Done |
| Versions, file hash, audit log, approval | Done |
| AI mapping suggestion (optional, logged) | Done |
| **Senders as departments** | Partly: the "branch" concept can stand for a department, but labels and models are written for branches |
| **Scheduled pull from Google Sheets** | Missing |
| **Scheduled pull from a DB / REST API** (ERP, CRM, POS) | Missing (only push via API key) |
| **OCR for PDF/photo with review** | Missing |
| **Near-duplicate (fuzzy) matching** for names | Missing (exact keys only) |

---

## 8. MVP plan (data intake only)

Most of the intake core exists. The MVP below only closes the gaps that matter for a department-based MIS, smallest first.

| Step | Work | Why first | Done when |
|---|---|---|---|
| 1 | Department mode: let a company call its senders "departments" and use a department model (Sales, Finance, HR, Inventory, Procurement, Operations, Marketing) with ready report types | Matches how large companies are organised; no new engine | A company can set up 7 departments and receive their files |
| 2 | Google Sheets pull: paste a sheet link, pick a schedule, reuse mapping + validation | Many departments already work in Sheets; low risk | A Sheet imports on schedule with the same checks as an upload |
| 3 | Generic DB/API pull: read-only SQL query or REST endpoint on a schedule, incremental by date | Removes typing for ERP/CRM/POS data | One ERP table loads daily without duplicates on re-run |
| 4 | OCR for PDF/photo with a review screen (only after a customer needs it) | Paper is real but expensive to do well; per-page cost | Low-confidence fields must be confirmed before the row is saved |
| 5 | Near-duplicate flagging for master lists (customers, suppliers, employees) | Only after real data shows spelling-variant problems | Suspected pairs listed for a person to merge or ignore |

**[R]** Steps 1–3 need no new paid services. Step 4 adds a per-page cost and sends documents to a cloud service unless an on-premise OCR is chosen; decide with the first customer. Do steps 4–5 only when a pilot shows the need.

---

## Sources (accessed 2026-12-26)

1. Earlier findings in this folder, with their own sources: `MARKET_AND_COMPETITOR_RESEARCH.md` (AFP 2025, FP&A Trends 2025, Panko spreadsheet errors, Power Query same-schema rule, Coefficient, Alteryx), accessed 2026-12-22.
2. Airbyte pricing: https://airbyte.io/pricing ; third-party summaries with conflicting figures: https://skyvia.com/blog/airbyte-pricing/ , https://blog.coupler.io/airbyte-pricing/ , https://www.integrate.io/blog/airbyte-cost.md ; managed-connector share: https://www.fivetran.com/blog/fivetran-vs-airbyte-features-pricing-services-and-more (vendor-authored, May 2025)
3. Fivetran usage-based pricing: https://fivetran.com/docs/usage-based-pricing ; https://blog.coupler.io/fivetran-pricing/ (2026 base charge)
4. Power Automate pricing: https://www.microsoft.com/en-us/power-platform/products/power-automate/pricing/ ; licence types: https://learn.microsoft.com/power-platform/admin/power-automate-licensing/types
5. Google Sheets API limits: https://developers.google.com/sheets/api/limits
6. Parseur pricing: https://parseur.com/pricing
7. Azure AI Document Intelligence pricing (per 1,000 pages; 500 free pages/month; amounts not readable in the fetched copy): https://azure.microsoft.com/pricing/details/ai-document-intelligence/
8. UiPath Document Understanding metering: https://docs.uipath.com/document-understanding/automation-cloud/latest/USER-GUIDE/metering-charging-logic ; July 2026 change to per-operation charging: https://docs.uipath.com/document-understanding/automation-cloud/latest/release-notes/july-2026.md
9. Splink (UK Ministry of Justice): https://www.gov.uk/government/publications/joined-up-data-in-government-the-future-of-data-linking-methods/splink-mojs-open-source-library-for-probabilistic-record-linkage-at-scale

**Not verified:** exact Azure per-page prices (page showed blanks); Airbyte's current plan prices and licence (sources disagree); how common each intake channel is among Bangladeshi companies (needs interviews).
