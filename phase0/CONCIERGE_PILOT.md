# Concierge Pilot (weeks 4–7)

**Purpose:** prove the value before building any UI. For 2–3 companies, we produce their daily branch report for 2–4 weeks using scripts plus manual steps. The customer sees only the outcome: files collected, checked and consolidated, then a report sent after approval.

## Who qualifies
- Interviewed, with H1 or H2 confirmed.
- Shared anonymised sample files.
- Agrees to 2–4 weeks and a short weekly check-in.
- **Ideally pays a small pilot fee or signs the LOI** (H4 signal).

## How it runs each day

| Step | Today (manual + script) | Becomes in MVP |
|---|---|---|
| 1. Collect | Branches send files to a dedicated email address; a checklist tracks who has sent | Portal + email-in + status board |
| 2. Chase | We remind late branches at the agreed cut-off | Automatic reminders |
| 3. Standardise | One Python script per branch layout maps columns to a standard table | Saved mapping templates |
| 4. Validate | Script checks: missing branch, duplicates, negative or odd values, unknown SKU | Validation rules + reject/resubmit |
| 5. Consolidate and report | Script builds the Excel/PDF report (target vs actual) | Report templates |
| 6. Approve | Email draft to the company's approver; send only after their "approved" reply | Maker-checker approval |
| 7. Distribute and log | Send to their list; log time, file names and approval in a sheet | Distribution + audit log |

Scripts are written **only after** the real sample files arrive, so they fit the formats we actually see. They are throwaway: their job is learning, not product code.

## Measure (record per day in `pilot_<company_code>.csv`)

| Metric | Why |
|---|---|
| Minutes the company's MIS person spent on this report (baseline week vs pilot) | H1, value |
| Our minutes per day (setup vs steady state) | Onboarding cost; tests whether ≤10 person-days is realistic |
| Branches on time / late / missing | H2 |
| Errors caught before distribution (type and count) | H3 |
| Files arriving by email vs WhatsApp | H5 |
| New layouts needing custom code (count) | ≥80% mapping-coverage gate |

## Data rules
- Sales and stock data only. **No HR, salary, NID or biometric data.**
- Real files stay on one encrypted machine, outside git, and are deleted at pilot end unless the customer agrees in writing to keep them.
- Sign a simple NDA before receiving real (non-anonymised) files. Have a lawyer check the NDA and the LOI.

## Exit
At the end of the pilot ask: **"Would you pay BDT [X]/month to keep this running?"** A paid continuation or a signed LOI counts toward the Phase 0 gate.
