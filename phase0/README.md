# Phase 0: Customer Validation

**Started:** 2026-12-22 · **Duration:** 6–8 weeks (Estimate) · **Source plan:** `research/BUSINESS_FEASIBILITY.md` §12–13, `research/DEVELOPMENT_ROADMAP.md` §2

## Goal
Find out whether real multi-branch companies have the pain we think they have, and whether they will pay, **before** writing product code.

## Who does what

| Task | Who |
|---|---|
| Prepare guides, templates, trackers, target list (this folder) | Claude (done) |
| Contact companies, run interviews, sign NDAs/LOIs | **You**: Claude does not send messages or contact anyone |
| Turn interview notes into themes and the go/no-go memo | Claude, from your notes |
| Concierge pilot scripts | Claude, **after** real anonymised sample files arrive |

## Files

| File | Use |
|---|---|
| `TARGET_LIST.md` | Selection criteria and seed list of 30+ companies (verify before outreach) |
| `OUTREACH_TEMPLATES.md` | LinkedIn / email / phone messages in Bangla and English |
| `INTERVIEW_GUIDE.md` | 45-minute problem interview (no pitch) plus a willingness-to-pay block |
| `interview_log.csv` | One row per interview (open in Excel) |
| `hypothesis_tracker.csv` | H1–H10 with pass and kill signals; update after each interview |
| `SAMPLE_FILE_GUIDE.md` | How a company anonymises sample files before giving them to you |
| `CONCIERGE_PILOT.md` | How to run 2–4 weeks of manual-plus-script reporting for 2–3 firms |
| `LOI_TEMPLATE.md` | Simple, non-binding letter of intent for design partners |

## Weekly plan (Estimate)

| Week | Work | Output |
|---|---|---|
| 1 | Finalise target list; send first 15–20 outreach messages | Shortlist, outreach tracked in `interview_log.csv` |
| 2–4 | 15–20 interviews (5–7 per week); collect anonymised sample files | Notes; files in `samples/` (outside git) |
| 3–4 | Partner conversations: 3–5 Odoo/Tally partners or POS/ERP vendors (H9) | Notes |
| 4–7 | Concierge pilot with 2–3 firms | Time saved, errors caught |
| 7–8 | Synthesis and go/no-go memo | `DECISION_MEMO.md` |

## Gate to start the MVP (all must pass)
- ≥12 interviews done.
- H1 and H2 pass (see `hypothesis_tracker.csv`).
- ≥3 design partners commit to weekly use.
- **≥2 paid pilots or signed LOIs** in or near the price band in BUSINESS_FEASIBILITY §5.
- Sample files show that per-source mapping covers ≥80% of layouts without custom code.

If the gate fails: narrow the scope (for example to one sector), pivot, or stop. Do not build anyway.

## Rules
- Collect **no HR, NID, salary or biometric data** in Phase 0.
- Anonymised or synthetic sample files only. Keep them out of git (`samples/` is git-ignored).
- No pitching during problem interviews. Ask about past behaviour, not opinions about a future product.
