# End-to-End Automation Workflows — MIS Department Intelligence & Automation Platform

| | |
|---|---|
| **Research date** | 2026-12-22 |
| **Author role** | AI Architecture Agent (research subagent) |
| **Scope** | Five reference workflows the platform should automate end to end: (1) Daily Sales MIS, (2) Attendance MIS, (3) Inventory MIS, (4) Financial Reconciliation, (5) Management AI Assistant. For each: steps, which steps are deterministic (T0), statistical (T1) or LLM (T2), human checkpoints, exception handling, outputs, and a Mermaid flowchart. |
| **Companion document** | AI_AGENT_ARCHITECTURE.md (agent definitions, tiers T0/T1/T2, the seven mandatory principles, NL-to-SQL controls). |

## Summary

- In all five workflows, **every number is produced by deterministic code or a database query (T0)**. LLMs (T2) appear in only three places: an optional mapping suggestion for unfamiliar file layouts, an optional narrative draft built from a computed "facts bundle", and the question-planning step of the AI Assistant. (Recommendation)
- **Human checkpoints are placed where a wrong automated decision is costly**: approving new file mappings, waiving blocking validation failures, resolving face-recognition review items, confirming non-exact reconciliation matches, and approving important reports before distribution.
- **Financial Reconciliation has a mandatory human sign-off** with four-eyes (preparer ≠ approver), and nothing writes back to the accounting or bank system.
- **Every workflow writes an append-only audit trail** and **every output carries data freshness, completeness status and traceable source references** (file/sheet/row or query ID).
- Workflow parameters shown as examples (cut-off times, tolerances, thresholds) are **illustrative defaults to be configured per customer**, not researched figures.

### Legend

| Tag | Meaning |
|---|---|
| **T0** | Deterministic software (rules, SQL, templates) |
| **T1** | Classical statistics / ML (baselines, outlier scores, fuzzy matching) |
| **T2** | LLM, constrained: no write tools, no outbound channel, output validated |
| **H** | Human checkpoint |
| Labels | **Fact** / **Vendor claim** / **Independent finding** / **Recommendation** as in AI_AGENT_ARCHITECTURE.md. Unlabelled design content in this file is **Recommendation**. |

### Common building blocks used by all workflows

| Block | Tier | Description |
|---|---|---|
| Source manifest | T0 | List of expected inputs per run (e.g. 5 branch files by 10:00). Drives "missing source" alerts. |
| Immutable raw store | T0 | Every received file stored as-is with SHA-256 hash, sender, received time. Never modified. |
| Mapping template | T0 (+T2 suggestion) | Versioned column/sheet mapping per source layout. |
| Staging → curated | T0 | Rows loaded to staging with `file_id/sheet/row` references; promoted to curated only after validation. |
| Change proposals | T0/T1 | Cleaning fixes are diffs (`old → new`, rule ID), approved before applying to the curated copy. |
| Metric catalogue | T0 | Versioned KPI definitions (formula, grain, owner). |
| Approval state machine | T0 + H | `draft → pending_approval → approved(artefact hash) → distributed`; any recompute resets to draft. |
| Audit log | T0 | Append-only record of every automated and human action. |
| Export hygiene | T0 | Text cells starting with `=`, `+`, `-`, `@`, tab or CR are escaped in generated CSV/Excel to prevent formula injection [2] (Fact: trigger characters per OWASP). |
| Untrusted-content handling | T0 | Cell text reaching any LLM is JSON-encoded inside tool results and labelled untrusted [1]. |

---

## Workflow 1 — Automated Daily Sales MIS

**Scenario:** Five branches each send a daily sales Excel file in their own layout. MIS must consolidate, check, compute revenue versus daily and month-to-date (MTD) targets, publish Excel + PDF, refresh the dashboard, get approval and distribute to management.

### Steps

| # | Step | Tier | Detail |
|---|---|---|---|
| 1 | Trigger | T0 | Scheduler fires at the configured cut-off (example: 10:00 for previous day). |
| 2 | Collect files | T0 | From upload portal / mailbox / shared folder / POS-ERP export. Hash and store raw. |
| 3 | Check manifest | T0 | Expected 5 branch files; missing → reminder to branch owner; escalation after grace period. |
| 4 | Map layout | T0 (+T2) | Match each file to its branch template. Unknown layout → LLM suggests mapping from headers + masked samples → **H: analyst approves template**. |
| 5 | Load staging | T0 | Parse, normalise dates/numbers (locale-aware, incl. Bengali digits if present), keep row references. Formula cells: read cached values, flag them. |
| 6 | Validate | T0 | Required fields; product/branch codes exist; `qty × unit_price − discount = line_amount` within tolerance; dates = business date; non-negative qty except returns. Severity block/warn. |
| 7 | Detect duplicates | T0 (+T1) | Exact: same invoice no. + branch. Probable: same amount, customer, timestamp within window (T1 score) → proposed as duplicate, not deleted. |
| 8 | Clean | T0 | Proposals for code synonyms, trimming, unit fixes; safe rule-based fixes auto-applied to curated copy; others → **H: diff review**. |
| 9 | Compute | T0 | Net revenue per branch/product/category, units, average ticket; daily target vs actual, MTD actual vs MTD target, run-rate projection to month end, variance %, rank. Decimal arithmetic, versioned metric definitions. |
| 10 | Flag anomalies | T1 | Branch revenue vs same-weekday baseline; flagged as "Statistical signal — needs review". |
| 11 | Draft narrative | T2 (optional) | From a facts bundle only; deterministic number-check rejects any figure not in the bundle; fallback to template text. |
| 12 | Render outputs | T0 | Excel (data + pivot-ready sheets) and PDF (management summary) from templates; header shows business date, data as of, sources received 5/5, validation status. |
| 13 | Update dashboard | T0 | Refresh curated tables/views feeding BI; tiles show freshness. |
| 14 | Request approval | H | Approver sees report, diff vs yesterday, open flags, waivers. Approves the exact artefact hash or rejects with comment. |
| 15 | Distribute | T0 | Notification sends to configured list only after approval; records delivery. |
| 16 | Audit | T0 | Every step logged. |

### Human checkpoints
- New/changed mapping template (step 4).
- Non-rule cleaning diffs and probable duplicates (steps 7–8).
- Waiving a blocking validation failure (step 6) — reason required.
- Report approval before distribution (step 14). Report class can be set to `auto` for low-sensitivity internal versions if the customer chooses; management/board versions should remain `approve`.

### Exceptions

| Exception | Handling |
|---|---|
| Branch file missing at cut-off | Reminder → escalation; if approver chooses, publish with "Partial: 4/5 branches" stamped and branch shown as *missing*, never as zero (Microsoft's guidance: "Don't interpret no result as zero" [5]). |
| Blocking validation failure | That branch excluded from computation until fixed/waived; report marked partial. |
| Duplicate file re-sent | Hash match → ignored and logged. Corrected re-send → new version supersedes old; diff shown. |
| Late correction after distribution | New version, re-approval, distribution with "Revised" banner and change summary. |
| LLM unavailable / budget exhausted | Template narrative; report not delayed. |
| Injection-like text in a cell | Row quarantined from LLM input; data still processed numerically; flagged for review [1]. |

### Outputs
Daily Sales MIS (Excel + PDF), refreshed dashboard, exception list (missing/invalid/duplicate rows with source references), anomaly flags, approval record, distribution log.

### Flowchart

```mermaid
flowchart TD
    A["Scheduler: daily cut-off (T0)"] --> B["Collect branch files, hash, store raw (T0)"]
    B --> C{"All expected files received?"}
    C -- No --> C1["Reminder and escalation (T0)"] --> C2{"Grace period over?"}
    C2 -- No --> B
    C2 -- Yes --> C3["Mark missing branches as MISSING (not zero)"]
    C -- Yes --> D{"Known layout template?"}
    C3 --> D
    D -- No --> D1["LLM suggests mapping (T2)"] --> D2["H: analyst approves template"] --> E
    D -- Yes --> E["Parse and load staging with row refs (T0)"]
    E --> F["Validate rules (T0)"]
    F --> G{"Blocking failures?"}
    G -- Yes --> G1["H: fix or waive with reason"] --> F
    G -- No --> H["Detect duplicates: exact (T0) and probable (T1)"]
    H --> I["Cleaning proposals as diffs (T0)"]
    I --> I1{"Needs review?"}
    I1 -- Yes --> I2["H: approve or reject diffs"] --> J
    I1 -- No --> J["Apply to curated copy (T0)"]
    J --> K["Compute revenue, daily and MTD vs target (T0)"]
    K --> L["Anomaly flags vs weekday baseline (T1)"]
    L --> M["Optional narrative from facts bundle (T2) + number check (T0)"]
    M --> N["Render Excel and PDF, refresh dashboard (T0)"]
    N --> O{"H: approve report?"}
    O -- Reject --> O1["Revise and recompute"] --> K
    O -- Approve --> P["Distribute approved artefact (T0)"]
    P --> Q[("Audit log")]
```

---

## Workflow 2 — Attendance MIS

> **Consolidation note:** attendance is treated as a generic export source (device/HRM/face-recognition system exports: employee code + timestamp) and is scheduled for Phase 4, not the MVP (DEVELOPMENT_ROADMAP.md §6).

**Scenario:** Attendance comes from a face-recognition attendance system and/or biometric device exports (CSV/Excel of employee code + timestamp). MIS must detect missing punches, compute working hours, flag unusual patterns, and publish department-wise reports.

**Integration note (Recommendation):** many attendance systems (especially camera/face-recognition systems) record raw recognition events with a timestamp but **no in/out direction**, and may hold low-confidence matches in a pending-review queue. Implications: in/out must be derived (e.g. first and last event of the work day, or device-to-direction mapping), per-employee shift schedules must be imported as a separate master, and pending review items must be resolved before a day is finalised.

### Steps

| # | Step | Tier | Detail |
|---|---|---|---|
| 1 | Collect events | T0 | Pull from attendance DB/API (read-only) or device export files; hash and store raw. |
| 2 | Load masters | T0 | Employee master (code, department, branch, active), shift schedules per employee, holidays/leave (from HR system). |
| 3 | Pre-check review queue | T0 + H | If face-recognition review items for the period are still `pending`, the day stays *provisional*; **H: HR resolves** (confirm identity or reject). |
| 4 | Normalise | T0 | Time zone (store UTC, report in local time, e.g. Asia/Dhaka), map device user IDs to employee codes, drop exact duplicate events (same employee, same device, within a few seconds — configurable). |
| 5 | Derive punches | T0 | Per employee per work day: in = first event in shift window, out = last event; handle overnight shifts by shift definition, not calendar date. |
| 6 | Detect missing punches | T0 | No events on a scheduled day (absent unless leave/holiday); only one event (missing in or out); events outside any shift. |
| 7 | Compute hours | T0 | Worked hours, late arrival, early departure, overtime per policy rules (grace minutes, rounding, break deduction) — all configurable and versioned. Rules must reflect company policy and applicable labour law; this document does not assert legal thresholds. |
| 8 | Unusual patterns | T1 | Examples: identical in-time to the minute on many consecutive days (possible proxy/manual entry), events at a branch the employee isn't assigned to, sudden change in hours vs own baseline, recognition confidence consistently near threshold. Output = "Statistical signal — needs review", **never an accusation**. |
| 9 | Corrections | H | Missing-punch regularisation requests (employee/manager) are proposals with reason; HR approves; raw events never edited. |
| 10 | Aggregate | T0 | Department/branch: headcount, present, absent, on leave, late count, avg hours, overtime hours. |
| 11 | Reports | T0 (+T2 optional) | Daily department attendance, monthly per-employee summary for payroll input; optional narrative from aggregates only (no names sent to an external LLM). |
| 12 | Approve & distribute | H + T0 | Department reports → department heads; payroll input file → **H: HR approval** before export to payroll. |
| 13 | Audit | T0 | All steps logged. |

### Human checkpoints
Face-recognition review queue (step 3); attendance corrections/regularisations (step 9); review of unusual-pattern flags (step 8); HR approval of monthly payroll input (step 12).

### Exceptions

| Exception | Handling |
|---|---|
| Device/camera offline (no events from a camera for a period) | Detect gap vs expected activity; mark affected employees *unknown* rather than absent; alert admin. |
| Employee not in master | Hold events in "unmapped" queue; H: HR maps or rejects. |
| Shift schedule missing | Hours computed as span only; late/overtime marked *not evaluated*. |
| Pending review items at month close | Month stays provisional; payroll export blocked unless HR explicitly closes with reason. |
| Clock skew on device | Detect implausible timestamps (future, far past); quarantine. |

### Privacy notes
Attendance timestamps and identities are personal data; biometric embeddings and face images are restricted and are **never** passed to the MIS platform or any LLM — only employee code + timestamp + confidence. Department-level outputs use aggregates; per-employee outputs are restricted to HR and the employee's line manager via row-level security [3].

### Outputs
Daily department-wise attendance report, monthly employee attendance summary, missing-punch list, exceptions/flags list, payroll input file (after approval), dashboard tiles (present %, late %, overtime hours).

### Flowchart

```mermaid
flowchart TD
    A["Pull attendance events: face-recognition DB or device export (T0, read-only)"] --> B["Load employee master, shifts, leave, holidays (T0)"]
    B --> C{"Pending face-recognition review items?"}
    C -- Yes --> C1["H: HR resolves review queue"] --> D
    C -- No --> D["Normalise: timezone, ID mapping, dedupe (T0)"]
    D --> E{"Unmapped employees or bad timestamps?"}
    E -- Yes --> E1["Quarantine; H: HR maps or rejects"] --> F
    E -- No --> F["Derive in/out per shift window (T0)"]
    F --> G["Detect absent, missing in/out, off-shift events (T0)"]
    G --> H["Compute hours, late, early, overtime by versioned policy (T0)"]
    H --> I["Unusual pattern scoring (T1): needs review"]
    I --> J{"Regularisation requests or flags?"}
    J -- Yes --> J1["H: HR approves or rejects proposals"] --> K
    J -- No --> K["Aggregate by department and branch (T0)"]
    K --> L["Render reports; optional narrative from aggregates (T2)"]
    L --> M{"H: approve? (payroll input mandatory)"}
    M -- Reject --> H
    M -- Approve --> N["Distribute to dept heads; export payroll input (T0)"]
    N --> O[("Audit log")]
```

---

## Workflow 3 — Inventory MIS

**Scenario:** Warehouses/branches send stock reports (ERP export or Excel); MIS checks opening vs closing balances against movements, flags inconsistencies and low stock, and raises reorder alerts.

### Steps

| # | Step | Tier | Detail |
|---|---|---|---|
| 1 | Collect | T0 | Stock snapshot per location (SKU, qty, unit, value) + movements (receipts, issues, transfers, sales, returns, adjustments) for the period. |
| 2 | Validate | T0 | SKU and location exist; unit of measure consistent (convert via approved UoM table); no negative stock unless allowed; valuation method consistent. |
| 3 | Roll-forward check | T0 | For each SKU × location: `opening + receipts + transfers_in − issues − sales − transfers_out ± adjustments = closing (system)`. Difference ≠ 0 → *inconsistency*. |
| 4 | Continuity check | T0 | Today's opening must equal yesterday's closing; break → inconsistency (possible missing file or backdated entry). |
| 5 | Physical count reconciliation (when counts exist) | T0 | Counted vs system qty; variance qty/value; above tolerance → exception. |
| 6 | Transfer matching | T0 | Transfer-out at location A must match transfer-in at B within transit window; unmatched → in-transit or exception. |
| 7 | Low stock & reorder | T0 | `available = on_hand − reserved`; alert when `available ≤ reorder_point`; suggested qty = per approved policy (e.g. up to max level, respecting MOQ/pack size). Reorder point and max level are master data owned by procurement. |
| 8 | Demand-based tuning (optional) | T1 | Propose reorder points from historical consumption and lead time variability; **proposals only**, H: procurement approves new parameters. |
| 9 | Anomalies | T1 | Simple baselines first, multivariate outlier methods only if needed [6]. Unusual shrinkage, sudden consumption spikes, slow-moving/dead stock by ageing. |
| 10 | Reports | T0 (+T2 optional) | Stock position, movement summary, inconsistency list, low-stock/reorder list, ageing; optional narrative from facts bundle. |
| 11 | Approve & distribute | H + T0 | Reorder alert list → procurement (alerts are informational; **no purchase order is created automatically**). Adjustment proposals → H: store manager + finance approval before anyone posts them in the ERP. |
| 12 | Audit | T0 | Logged. |

### Human checkpoints
Inconsistency investigation; physical count variance approval; any stock adjustment (posted by a person in the ERP, never by the platform); reorder parameter changes; decision to raise a purchase order.

### Exceptions

| Exception | Handling |
|---|---|
| Movement file missing for a location | Roll-forward not evaluated → location marked incomplete, not "consistent". |
| UoM mismatch (box vs piece) | Convert via UoM master; unknown conversion → block for that SKU. |
| Negative stock | Flag; likely missing receipt or timing; route to store manager. |
| Valuation change mid-period | Report qty and value separately; value variance explained by rule. |

### Outputs
Stock position report (by location/category), roll-forward inconsistency report with source references, low-stock and reorder alert list, count variance report, ageing/dead-stock report, dashboard tiles.

### Flowchart

```mermaid
flowchart TD
    A["Collect stock snapshots and movements (T0)"] --> B["Validate SKU, location, UoM (T0)"]
    B --> C{"Blocking issues?"}
    C -- Yes --> C1["H: fix or exclude location"] --> B
    C -- No --> D["Roll-forward: opening + in - out = closing (T0)"]
    D --> E["Continuity: today opening = yesterday closing (T0)"]
    E --> F["Match inter-location transfers (T0)"]
    F --> G{"Physical count available?"}
    G -- Yes --> G1["Count vs system variance (T0)"] --> H
    G -- No --> H{"Inconsistencies found?"}
    H -- Yes --> H1["Exception list with source refs; H: investigate"] --> I
    H -- No --> I["Low stock: available vs reorder point (T0)"]
    I --> J["Anomaly and ageing analysis (T1)"]
    J --> K["Optional reorder-parameter proposals (T1) -> H: procurement"]
    K --> L["Render reports; optional narrative (T2)"]
    L --> M{"H: approve distribution"}
    M -- Approve --> N["Send reorder alerts and reports (T0); no auto PO, no ERP write"]
    M -- Reject --> D
    N --> O[("Audit log")]
```

---

## Workflow 4 — Financial Reconciliation (bank vs ledger)

**Scenario:** Finance exports the cash/bank ledger from the accounting system and downloads bank statements (CSV/Excel/MT940/CAMT where available). The platform matches transactions using **approved rules**, lists unmatched items, produces an exception report, and requires **mandatory human verification and sign-off**.

### Steps

| # | Step | Tier | Detail |
|---|---|---|---|
| 1 | Collect | T0 | Ledger export and bank statement for the same account and period; hash and store raw. Files are uploaded by finance; the platform does not hold bank login credentials. |
| 2 | Validate | T0 | Account number matches configuration; statement opening balance = prior closing; `opening + credits − debits = closing` on both sides; currency; no gaps in statement sequence. |
| 3 | Normalise | T0 | Dates, signs (debit/credit convention), amounts as decimal, reference text normalised (case, spaces) for matching only — originals retained. |
| 4 | Rule-based matching | T0 | Applied in approved priority order, each match recording the rule ID: R1 exact reference + amount; R2 exact amount + date within N days; R3 one-to-many / many-to-one (e.g. deposit batch = sum of receipts) within limits; R4 amount within tolerance (e.g. bank charges) — only if finance has approved that rule. Rules and tolerances are versioned configuration. |
| 5 | Candidate suggestions | T1 | For remaining items, score candidate pairs (amount, date distance, reference similarity). Shown as **suggestions**, never auto-matched. |
| 6 | Classify unmatched | T0 | Ledger-only (outstanding cheques, deposits in transit), bank-only (bank charges, interest, unrecorded receipts), possible duplicates (same amount/reference twice). |
| 7 | Reconciliation statement | T0 | Bank closing balance ± timing items = ledger closing balance; unexplained difference must be shown explicitly. |
| 8 | **Verification (mandatory)** | H | Preparer reviews every non-exact match and every suggestion (confirm/reject), adds explanations for unmatched items. |
| 9 | **Sign-off (mandatory, four-eyes)** | H | Approver ≠ preparer signs the reconciliation; sign-off bound to artefact hash. |
| 10 | Adjustment proposals | H | Needed journal entries (e.g. bank charges) listed as proposals for finance to post in the accounting system. **The platform never posts entries or changes ledger/bank data.** |
| 11 | Archive & distribute | T0 | Signed reconciliation pack (statement, matched list with rule IDs, exceptions, sign-offs) archived; distributed to finance controller. |
| 12 | Audit | T0 | Every match, confirmation, rejection, rule version and sign-off logged. |

**Why no LLM in matching:** matching decisions affect financial statements, must be reproducible, and must be explainable by a rule ID to an auditor. NIST's GenAI profile lists confabulation as a generative-AI risk [7]; an LLM may at most explain an exception in words to the reviewer, and even that is optional. (Recommendation)

### Exceptions

| Exception | Handling |
|---|---|
| Balance continuity break | Block; request the missing statement/ledger period. |
| Duplicate bank lines (re-imported statement) | Detect by statement line ID/hash; quarantine. |
| Unexplained difference remains | Sign-off still possible only with explicit note and approver acknowledgement; difference carried to next period's open-items list. |
| Rule change requested | New rule version requires finance controller approval; old reconciliations remain reproducible with the old version. |
| Suspected fraud indicator (e.g. same payee/amount twice) | Flag to designated finance reviewer only (restricted visibility). |

### Outputs
Bank reconciliation statement, matched transactions with rule IDs, unmatched ledger items, unmatched bank items, exception report, proposed adjustment list, signed reconciliation pack, audit trail.

### Flowchart

```mermaid
flowchart TD
    A["Finance uploads ledger export and bank statement (T0)"] --> B["Validate balances, account, sequence (T0)"]
    B --> C{"Continuity or balance break?"}
    C -- Yes --> C1["Block; request missing period"] --> A
    C -- No --> D["Normalise dates, signs, amounts (T0)"]
    D --> E["Apply approved matching rules R1..Rn in order (T0)"]
    E --> F["Score candidates for leftovers (T1): suggestions only"]
    F --> G["Classify unmatched: timing, bank-only, ledger-only, duplicates (T0)"]
    G --> H["Build reconciliation statement and exception report (T0)"]
    H --> I["H: preparer verifies every non-exact match and suggestion"]
    I --> J{"H: approver (not preparer) signs off?"}
    J -- No --> I
    J -- Yes --> K["Adjustment proposals for finance to post manually"]
    K --> L["Archive signed pack; distribute (T0); no write-back"]
    L --> M[("Audit log")]
```

---

## Workflow 5 — Management AI Assistant

**Scenario:** A manager asks, e.g., "Which branch was furthest below its sales target this month, and how does it compare with last month?" The platform answers with a chart, a short explanation, and traceable source references, using only data the manager is authorised to see.

### Steps

| # | Step | Tier | Detail |
|---|---|---|---|
| 1 | Authenticate & scope | T0 | Resolve user, tenant, role, allowed branches/departments; set database session context for row-level security [3]. |
| 2 | Screen question | T0/T2 | Length/rate limits; lightweight injection/abuse screen [1]. |
| 3 | Plan | T2 | LLM receives the question + catalogue of metrics/views the user may access (names, descriptions, dimensions) — **not** raw data. It returns a strict-schema metric call `{metric, dimensions, filters, period, compare_to}` (Mode A, *Verified*) or, if no metric fits and the user is permitted, constrained SQL over allow-listed views (Mode B, *Unverified*). |
| 4 | Clarify if ambiguous | T2 + user | If the question is ambiguous ("sales" = gross or net?), ask the user rather than guess — Microsoft's Copilot guidance recommends defining a default interpretation or asking for clarification [5]. |
| 5 | Validate query | T0 | Mode A: schema-validated against the catalogue, compiled deterministically to SQL. Mode B: parse to AST (e.g. sqlglot [4]); single `SELECT`; objects, functions and columns on allow-list; inject `LIMIT`; `EXPLAIN` cost check; timeout. |
| 6 | Execute | T0 | Read-only role without `BYPASSRLS`, not table owner (owners/`BYPASSRLS` bypass RLS in PostgreSQL [3]); RLS filters rows. |
| 7 | Build chart | T0 | Chart type chosen by rules from result shape (time series → line; categories → bar), with units and period labels. |
| 8 | Explain | T2 | LLM receives the (aggregated, truncated) result as a JSON tool result and writes 2–4 sentences, citing result cells; deterministic number check rejects unsupported numbers. No causal claims unless backed by data. |
| 9 | Present with provenance | T0 | Shows: answer, chart, **Verified/Unverified** label, metric definition or SQL text, filters and period, data freshness, row count, "view source rows" link (to curated rows → file/sheet/row). |
| 10 | Feedback & reuse | H | User can flag wrong answers; analysts can promote a good Mode B query into a catalogued metric ("verified answer"). Unverified answers cannot be inserted into distributed reports without analyst review. |
| 11 | Audit | T0 | Question, plan, SQL, row count, model ID, tokens, labels logged. |

### Why this design (evidence)
- Text-to-SQL is still imperfect on realistic schemas: the Spider 2.0 paper's o1-preview agent solved 21.3% of enterprise tasks [8]; the leading BIRD test entry reaches 83.62% vs a 92.96% human baseline [9] (Independent finding / self-submitted leaderboard). Hence metric calls first, visible SQL, and *Unverified* labels.
- Leading vendors converge on semantic-layer-first answering with visible logic (Power BI Copilot [5]; ThoughtSpot's AgentQL, which it says is deterministically translated to SQL — Vendor claim, see AI_AGENT_ARCHITECTURE.md [16]).
- Prompt-injection and data-exfiltration risk is contained by giving the assistant no write tools and no outbound channel [10][11].

### Exceptions

| Exception | Handling |
|---|---|
| Question outside authorised scope | Answer states the user lacks access; does not reveal whether data exists. |
| No metric fits and user not allowed Mode B | Offer closest metrics; log as catalogue gap for analysts. |
| Validator rejects SQL | One retry with the validator's error; then fail gracefully with "couldn't answer safely". |
| Empty result | Say "no data for this filter/period" — never "zero" unless the metric is genuinely zero [5]. |
| Data stale or source incomplete | Answer shown with freshness warning and incomplete-source badge. |
| Budget/rate limit hit | Fall back to metric-picker UI without LLM. |

### Outputs
Answer card (chart + explanation + label), query/metric definition, source references, audit record; optionally a saved, analyst-verified metric.

### Flowchart

```mermaid
flowchart TD
    A["Manager asks a question"] --> B["Authenticate; set tenant and RLS context (T0)"]
    B --> C["Screen input: limits and injection check (T0/T2)"]
    C --> D["LLM plans using authorised metric catalogue only (T2)"]
    D --> E{"Ambiguous?"}
    E -- Yes --> E1["Ask user to clarify"] --> D
    E -- No --> F{"Catalogued metric fits?"}
    F -- Yes --> G["Mode A: strict metric call compiled to SQL (T0) - Verified"]
    F -- No --> H{"User allowed constrained SQL?"}
    H -- No --> H1["Offer closest metrics; log catalogue gap"]
    H -- Yes --> I["Mode B: LLM SQL over allow-listed views - Unverified"]
    I --> J["AST validation, allow-lists, LIMIT, cost check (T0)"]
    J -- Rejected --> J1["Fail safely or one retry"]
    G --> K["Execute read-only with RLS and timeout (T0)"]
    J -- Passed --> K
    K --> L["Build chart by rules (T0)"]
    L --> M["LLM explanation from aggregated result (T2) + number check (T0)"]
    M --> N["Show answer, label, SQL/metric, filters, freshness, source rows"]
    N --> O["H: feedback; analyst may promote to verified metric"]
    N --> P[("Audit log")]
```

---

## Cross-workflow comparison

| Workflow | Deterministic share | Where T1 is used | Where T2 is used | Mandatory human checkpoints | Writes to source systems? |
|---|---|---|---|---|---|
| 1 Daily Sales MIS | Nearly all | Probable duplicates, anomaly flags | Mapping suggestion, narrative (optional) | Template approval, waivers, report approval | No |
| 2 Attendance MIS | Nearly all | Unusual pattern flags | Narrative from aggregates (optional) | Face-recognition review queue, regularisations, payroll input approval | No |
| 3 Inventory MIS | Nearly all | Reorder parameter proposals, shrinkage/ageing anomalies | Narrative (optional) | Inconsistency investigation, adjustments, PO decision | No |
| 4 Financial Reconciliation | All matching decisions | Candidate scoring (suggestions only) | None required | Verification of every non-exact match; four-eyes sign-off | No |
| 5 Management AI Assistant | Validation, execution, charting | — | Planning, explanation | Clarification; analyst review before reuse in reports | No (read-only) |

"Deterministic share" is a qualitative design description, not a measured percentage.

## Recommended build order
1. Workflow 1 (Daily Sales) — highest frequency, clearest ROI, exercises every common block.
2. Workflow 3 (Inventory) and Workflow 2 (Attendance) — reuse the same blocks; Attendance integrates via file export or connector from the customer's attendance system, once per-employee shift schedules are imported.
3. Workflow 4 (Reconciliation) — high value but needs finance-grade controls and auditor-friendly outputs.
4. Workflow 5 (AI Assistant) — only after a curated metric catalogue exists; start with Mode A only.

---

## Sources

All accessed 2026-12-22.

1. Anthropic. "Mitigate jailbreaks and prompt injections." Claude Platform docs. https://platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/mitigate-jailbreaks
2. OWASP. "CSV Injection." https://community.owasp.org/attacks/CSV_Injection
3. PostgreSQL Global Development Group. "Row Security Policies." https://www.postgresql.org/docs/current/ddl-rowsecurity.html
4. SQLGlot (tobymao/sqlglot). https://github.com/tobymao/sqlglot
5. Microsoft Learn. "Optimize your semantic model for Copilot in Power BI." Updated 20 Nov 2026. https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-evaluate-data
6. scikit-learn. "Novelty and Outlier Detection." https://scikit-learn.org/stable/modules/outlier_detection.html
7. NIST. "AI RMF: Generative Artificial Intelligence Profile (NIST AI 600-1)." 26 Jul 2024. https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence
8. Lei, F. et al. "Spider 2.0: Evaluating Language Models on Real-World Enterprise Text-to-SQL Workflows." arXiv:2411.07763. https://arxiv.org/abs/2411.07763
9. BIRD-bench leaderboard. https://bird-bench.github.io/
10. OWASP GenAI Security Project. "OWASP Top 10 for LLM Applications 2025." https://genai.owasp.org/llm-top-10/
11. Willison, S. "The lethal trifecta for AI agents." 16 Jun 2025. https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/
12. (Removed: earlier draft referenced a local project schema; this project is now standalone.)
