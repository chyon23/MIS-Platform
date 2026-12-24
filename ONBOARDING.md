# Onboarding a new company (playbook)

Goal: from a signed pilot to the first approved, automatic report in **at most 10 person-days** (roadmap target). The **Getting started** checklist at the top of Setup tracks the same steps from real data.

## Before day 1 (with the customer)

| Ask for | Why |
|---|---|
| List of branches (code, name) | Bulk import |
| Who sends files at each branch (email) | Branch submitter accounts |
| One real file per branch per report, from the last week | Each branch's layout is set up once from a real file |
| Product (SKU) list with prices and reorder levels, if stock is in scope | Validation and stock value |
| Monthly targets per branch | Target vs actual |
| Who approves, who receives the report (emails or WhatsApp numbers) | Maker-checker and distribution |
| Cut-off time for each report | Status board, reminders, automatic run |

Sign the data processing agreement first (draft: `docs/legal/DPA_TEMPLATE.md`, have counsel review it). Do not take files with personal data the pilot does not need.

## Day 1: the company

1. Create the company and its first admin on the server: `python -m app.bootstrap create-tenant "Company name" admin@company.com` (on a server: see DEPLOY.md). The admin sets up two-step sign-in on first login.
2. Setup > **Import from Excel** > Branches: download the template, fill it, upload. Any bad row: nothing is saved, the rows are listed.
3. Setup > Import > Users: submitters with their branch code, the MIS officer(s), approver(s), viewers. Download the temporary passwords (CSV, shown once) and give each person theirs privately. Everyone must choose their own password at first sign-in; admins and approvers also set up two-step sign-in.
4. Setup > Users: limit area managers (viewers) to their branches if needed.

## Day 2-4: reports and file formats

5. Setup > **Business model**: pick the company's model (retail, distributor, garments, restaurant); it adds the report types, checks, KPIs and reports in one click. Then Setup > Report types to adjust: fields, which are required, min/max, key fields (duplicates), cross-checks. Set the cut-off and which branches send each report.
6. Master data: upload SKUs and targets (templates in that tab).
7. For each branch: upload its real file in **File upload**; the first time it waits for a format. Match columns once on the format screen (AI suggestions if the company turned AI on). Save: the file is processed and the same layout is recognised from then on. The checklist shows formats done / needed.
8. Fix what the validation finds with the branch (wrong codes, negative quantities, totals rows). Adjust a rule only if the branch is right.

## Day 5: reports, approval, sending

9. Reports: build today's report, check the numbers with the MIS officer against their old spreadsheet for 2-3 days (parallel run).
10. Set recipients per report. Test email: Setup > Users > "send me a test email". WhatsApp only if the customer has the Meta account (DEPLOY.md).
11. Reports > **Automatic run**: the time after the cut-off. The approver gets an email each day; nothing is sent before approval.
12. KPI tab: thresholds the management cares about (keep it to 3-5 at first).

## Week 2-4: run and measure

- Daily: status board at cut-off; reminders go automatically 15 minutes after.
- Weekly with the customer: how many files came through the portal vs WhatsApp (target ≥80% by week 4), MIS time spent on the flash report vs before (target ≥50% less), errors caught.
- Data feed (Power BI/Excel) and reconciliation only once the daily loop is stable.

## Checklist before going live

- [ ] DPA signed; privacy notice given to users (`docs/legal/PRIVACY_NOTICE.md`, counsel-reviewed)
- [ ] Backups run nightly; one restore test passed; off-site copy configured (`BACKUP_OFFSITE_DIR`)
- [ ] At least two people can approve (one can be away)
- [ ] Retention period agreed (Setup > Raw file retention; default 90 days)
- [ ] Audit log chain check passes (Audit log tab)
- [ ] Demo data never loaded on the customer's server
