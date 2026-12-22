# Business Feasibility: MIS Department Intelligence & Automation Platform

- **Research date:** 2026-12-22
- **Author role:** Product Strategy Agent
- **Scope:** Customer segments, pain points, competitor positioning, subscription model options with BDT price hypotheses, implementation and support costs, open-source vs commercial components, custom deployment, integration costs, risks and adoption barriers. Three strategic directions are compared and one is recommended. The file ends with interview hypotheses and a validation plan. Bangladesh comes first.
- **Labels:** **Fact** / **Vendor claim** / **Independent finding** / **Assumption** / **Recommendation** / **Estimate**. Every price or cost figure produced here is labelled **Estimate** or **hypothesis**. **No market size, revenue or demand figure is given, because no source for one was found** [5].
- **Citations:** written [n]; see *Sources*.

## Summary

- **Recommended direction: B, a Mid-sized Company MIS Platform, entered through a narrow wedge.** The wedge is a **branch/department submission + validation + approval layer** for multi-branch companies with 10–100+ reporting units. It feeds existing Power BI/Excel rather than replacing them. Earlier research identifies mid-sized firms as the strongest fit: real consolidation pain, some budget, and low BI maturity [1][5]. (Recommendation)
- **Why not A (Small Business):** willingness to pay is low (free TallyKhata; ~BDT 1,000/month inventory tools; HR SaaS at BDT 2,500–6,000/month) [5][10]. Computer use is low (46% of firms used computers in 2019–22) [5]. Small firms rarely have the multi-source consolidation problem.
- **Why not C (Enterprise):** procurement is long, incumbent BI and ERP are in place, and buyers expect SSO, SOC 2/ISO certification, on-prem deployment and database-per-tenant isolation [4][7]. A solo or small team cannot carry this before it has references.
- **Candidate segments, in order of evidence strength:** (1) supershop and multi-branch retail chains; (2) multi-factory RMG groups; (3) FMCG/pharma distributors (**no Bangladesh evidence; must be validated**) [5]. NGOs with multiple donors are a possible fourth.
- **Pricing hypothesis (Estimate, to be validated):** flat **per-company pricing tiered by number of reporting units (branches/departments)**, not per user. A paid onboarding fee covers mapping setup. Annual on-prem licence + AMC is offered for buyers who refuse SaaS. Indicative BDT tiers are in §5.
- **Top risks:** (a) the front-door pain may be real but solved "well enough" by a cheap MIS executive with Excel; (b) branch staff may not adopt a portal; (c) per-customer mapping and onboarding effort could make the business a services business; (d) PDPA obligations once enforcement starts (~2027) [5][7].

---

## 1. Customer segments

| Segment | Evidence for the pain | Typical sources | Buyer / user | Fit (Recommendation) |
|---|---|---|---|---|
| **Supershop & multi-branch retail chains** | Shwapno (>1,000 outlets) hires MIS staff to "automate reporting" in Power BI [5] (Fact, job posting). Owners cite >1,500 supershops, ~600 of them chain outlets [5] (press). POS ↔ EFD/SDC ↔ VAT reconciliation is a compliance driver [5] | Local POS packages, ERP, Excel | Head of MIS / Finance; MIS executive | **High.** The largest chains may build in-house [5]. Mid-tier chains (10–100 outlets) are the target (Assumption) |
| **Multi-factory RMG / manufacturing groups** | DPR typed from printed forms into Excel each morning [5]; MIS postings require target-vs-actual and line efficiency [5]; attendance/OT is buyer-audited [5] (Vendor claim) | Garment ERPs (Pridesys, iBOS, Mysoft Heaven…), biometric attendance, Excel | Group MIS / Factory MIS head | **High pain, harder sale.** Crowded garment-ERP field; on-prem and AMC expectations (Assumption); HR data is restricted under the PDPA [5][7] |
| **FMCG / pharma distributors, multi-depot trading** | Fits the "N branches, N formats" pattern by inference only; **no Bangladesh-specific source** [5] | Tally, SFA/DMS apps, Excel | Owner / Accounts head | **Unknown.** Treat as a hypothesis |
| NGOs with multiple donors | One dataset → many donor formats; NGOAB reporting [5] | Excel, Odoo, donor portals | Program/MIS officer | Medium; grant-funded budgets and slow procurement |
| Private hospitals, universities | Collections and department revenue [5] | Hospital MS, bKash/bank | Finance | Low evidence |
| Micro/small SMEs, F-commerce | Low computer use; free tools [5] | TallyKhata, Excel | Owner | Low willingness to pay |

**Size cut (Assumption):** roughly 100–1,000 staff and **5–100 reporting units**. This matches the "Medium company" column in MIS_DEPARTMENT_ANALYSIS.md: 1–5 MIS executives, "many branches and formats; consolidation and reconciliation overload" [1].

## 2. Pain points (evidence → product response)

| Pain | Evidence | Strength | Product response |
|---|---|---|---|
| Chasing late or missing submissions | Job ads; workflow composite [1][2] | Medium (inferred, not measured) | Submission portal + manifest + reminders |
| Differently formatted files | Power Query requires the same schema [3] (Fact) | High (technical fact) | Per-source mapping templates |
| Time spent gathering rather than analysing | 42% gathering / 33% administering / 25% analysis (AFP/APQC, ~2019) [1]; up to 45% on cleaning/reconciling (FP&A Trends 2025, secondary) [3] | Medium (finance teams, not BD) | Automate collect → validate |
| Spreadsheet errors | 83–91% of audited operational spreadsheets had errors [1] (Independent finding) | High (but old and not BD-specific) | Move logic into a tested pipeline |
| Wrong recipient or version, no approval | Power BI subscription RLS/labelling gotchas [3] (Fact) | Medium | Approve-then-send, audited |
| Cross-system reconciliation | Duty in job ads; workflow analysis [1][2] | Medium | Phase 2 reconciliation |
| Power and internet disruption causing late data | Load-shedding press reports; mostly mobile internet [5] | Medium | Late-data flags, email-in, low-bandwidth upload |

**Key evidence gap:** none of these pains has been measured in Bangladeshi companies. All Bangladesh evidence comes from job ads and desk research [5]. Phase 0 interviews exist to close this gap.

## 3. Competitor positioning map

Axes: **X = scope of the MIS operations loop covered** (dashboard-only → full intake, validation, reconciliation, approval, distribution). **Y = price and implementation weight** (light/cheap → heavy/expensive). Positions are qualitative (Recommendation), based on [3][5].

```mermaid
quadrantChart
    title Positioning (qualitative)
    x-axis "Dashboards / analysis only" --> "Full MIS ops loop (intake to approved distribution)"
    y-axis "Light / cheap" --> "Heavy / expensive"
    quadrant-1 "Heavy, full loop"
    quadrant-2 "Heavy, analysis"
    quadrant-3 "Cheap, analysis"
    quadrant-4 "Target: light, full loop"
    "Looker Studio": [0.15, 0.08]
    "Power BI Pro": [0.25, 0.2]
    "Zoho Analytics": [0.25, 0.18]
    "Metabase OSS": [0.18, 0.15]
    "Excel + Copilot": [0.3, 0.2]
    "Zapier/Make/n8n": [0.45, 0.25]
    "Power Automate": [0.5, 0.35]
    "Coefficient/Rows": [0.35, 0.22]
    "Datarails/Cube": [0.65, 0.75]
    "Alteryx": [0.45, 0.8]
    "Local ERPs": [0.55, 0.7]
    "Freelance Excel MIS": [0.5, 0.3]
    "Proposed product": [0.82, 0.3]
```

| Position | Who | Implication |
|---|---|---|
| Cheap analysis | Power BI, Looker Studio, Metabase, Zoho, Excel+Copilot | **Integrate with them**; never compete on dashboards or AI chat [3] |
| Build-it-yourself automation | Zapier, Make, n8n, Power Automate | Real substitute for teams with technical staff. Our edge: MIS concepts built in (manifest, mapping, approval) [3] |
| Heavy, finance-only consolidation | Datarails, Cube, Alteryx | Prove the workflow is valuable; priced out of the BD mid-market (Cube ~$1,500/mo per a third party [3]) |
| Local ERPs and partners | PrismERP, iBOS, Mysoft Heaven, Odoo/Tally partners | **Possible channel partners**, not just competitors; they could resell the "MIS layer" across their installed base (Assumption) |
| Services | Freelance Power Query/VBA MIS builds; Dhaka BI consultancies [3][5] | Shows demand for the outcome; also the main "status quo" competitor |

**Status quo is the real competitor:** an MIS executive with Excel and WhatsApp. The entry-to-early-career software engineer salary range of BDT ~25,000–47,000/month [11] (third-party aggregator) is used here as a **rough proxy** for junior office-IT pay. No MIS-executive salary source was found, which is a gap. The product must cost clearly less than the staff time it saves, or improve accuracy and control enough that management pays for those.

## 4. Subscription model options

| Model | Pros | Cons | Fit for BD mid-market (Recommendation) |
|---|---|---|---|
| **Per company (flat)** | Simple; no seat counting; matches the move away from per-seat pricing at ERPNext, Domo and Qlik [3] | Leaves money on the table with large customers | Good for the smallest tier |
| **Per branch / reporting unit** | Scales with the value driver (more sources = more pain); easy to explain | Customers may merge branches to save money | **Primary axis (recommended)** |
| Per user | Industry default (Power BI $14/user) [3] | Branch submitters are many and low-value, so per-user pricing discourages adoption, which defeats the front door | **Avoid**, except for a few "approver/admin" seats if needed |
| Tiered (feature + volume) | Upsell path (reconciliation, connectors, AI) | Complexity | **Combine:** tiers by unit count + add-on modules |
| On-prem perpetual/annual licence + AMC | Matches POS/Tally/local ERP buying habits [5] (Vendor claim/Assumption) | Support burden; upgrades harder | Offer to RMG and cautious buyers, priced higher |

### 5. Price hypotheses (BDT), all **Estimate / hypothesis to validate**

Anchors: SME HR SaaS at BDT 2,500–6,000/month [5]; basic inventory SaaS around BDT 1,000/month and Tally single-user subscription about BDT 12,000–15,000/year (reseller listings) [10]; local VPS around BDT 3,500–9,000/month [12]; Odoo implementation BDT 3–5 lakh for small projects (vendor blog) [13]. Mid-sized MIS consolidation is a higher-value job than single-function SME tools, so hypotheses sit above the HR SaaS band. Interviews may prove this wrong.

| Tier | Scope | Monthly (BDT, Estimate) | Notes |
|---|---|---|---|
| Starter | Up to 10 reporting units, 2 report templates, email distribution | 8,000–15,000 | Self-serve, bKash/SSLCOMMERZ payment [5] |
| Growth | 11–50 units, reconciliation add-on, KPI alerts | 20,000–40,000 | Invoice/bank transfer |
| Scale | 51–150 units, connectors, dedicated DB | 45,000–90,000 | Annual contract |
| Onboarding fee (one-time) | Mapping setup for each source layout, templates, training | 30,000–150,000 | Main lever for recovering implementation cost |
| On-prem licence | Annual licence + AMC | Annual ≈ 12–15× Growth monthly (Estimate) | Only when the customer requires it |

**Willingness to pay is unvalidated.** Test these ranges in interviews with Van Westendorp-style questions (§10) before publishing any price.

## 6. Implementation and support costs (Estimate)

All figures are **Estimates** from this analysis. They use the cited salary and hosting anchors and are not quotes.

| Cost item | Basis | Estimate |
|---|---|---|
| Founder/dev time to MVP | Roadmap Phase 1, ~12–16 weeks solo (see DEVELOPMENT_ROADMAP.md) | Opportunity cost; or 1 hired mid-level developer at BDT ~41,000–100,000/month [11] (third-party aggregator) |
| Hosting (SaaS, early) | 1–2 local BDIX VPS at ~BDT 3,500–9,000/month each [12] + off-site backup | BDT ~8,000–25,000/month total (Estimate) |
| Email delivery | SMTP / transactional email provider | Low; not researched |
| LLM API | **Not in the MVP.** Later: per-tenant budgets; batch nightly narratives [6] | Not quoted; provider prices change often [6] |
| Per-customer onboarding | Mapping 5–50 source layouts, master data (branch/SKU), templates, training | **3–15 person-days per customer** (Estimate; depends on mess) |
| Ongoing support | New layouts, user questions, failed imports | **0.5–2 person-days/customer/month** in year 1 (Estimate) |
| Legal | Counsel review of PDPA Act 63/2026, DPA template [7] | One-time fee; not researched |
| Security hygiene | Dependency scanning, backup restore tests [7] | Mostly time |

**Implication (Recommendation):** onboarding and support, not hosting, are the dominant cost. The onboarding fee and reusable mapping templates per POS/ERP export format (e.g. "Tally Day Book export v1") are what keep this a product business rather than a services business.

## 7. Open-source vs commercial components

From PROPOSED_SYSTEM_ARCHITECTURE.md [4]; licences are as that file reports them (several are marked unverified there).

| Need | Use (licence) | Avoid / caution |
|---|---|---|
| API, jobs, DB | FastAPI, procrastinate (MIT), PostgreSQL | Celery on Windows (unsupported) [4] |
| Data processing | Polars, DuckDB, fastexcel, Pandera | — |
| Reports | XlsxWriter, WeasyPrint (BSD) | — |
| Workflow | Custom state machine | **Embedded n8n**: the Sustainable Use License forbids customer-configured automations without an OEM agreement [4] (Fact) |
| Dashboards | Customer's own Power BI/Looker via views | Power BI Embedded (fixed capacity cost; ~$736/mo for A1 per a third party) [4]; Metabase OSS embedding (AGPL) [4] |
| Grid | AG Grid Community (MIT) | Excel export/pivot are Enterprise-only [4] |
| AI (later) | Provider-agnostic gateway; local model for on-prem | Sending Restricted data to external LLMs [7] |

## 8. Custom deployment requirements

| Mode | Who | Requirement | Phase |
|---|---|---|---|
| Multi-tenant SaaS, Bangladesh-hosted VPS | Retail chains, distributors | Postgres RLS + CI cross-tenant tests [7] | MVP |
| Dedicated VM / DB-per-tenant | Larger tenants, HR data | Same code path, different connection string [4] | Phase 3 |
| On-prem (Docker Compose on office server) | RMG groups, cautious buyers | Offline-tolerant; queued email; local backup; upgrade process [4] | Phase 3+ (only with paying demand) |

**Data residency:** sources disagree on whether the final PDPA requires localisation (see contradictions in DEVELOPMENT_ROADMAP.md §7). Hosting in Bangladesh from day one avoids the question for the MVP (Recommendation).

## 9. Integration costs

| Integration | Approach | Cost (Estimate) |
|---|---|---|
| Excel/CSV/email-in | Core product | Included |
| Google Sheets | Sheets API, read only | Low (2–5 dev-days) |
| Tally | Start with standard report exports; native connector only if ≥3 customers need it | Export templates: low; connector: medium–high (TallyPrime is desktop/on-prem [3]) |
| Odoo / ERPNext | Open APIs | Medium (1–3 weeks each) plus maintenance |
| Local ERPs (PrismERP, iBOS, etc.) | Export files; partner with the vendor | Unknown APIs; partner-dependent |
| POS packages | Export files | Per-package export templates |
| WhatsApp Business Platform | Approved templates via provider | Dev: medium; **per-message charges** (Meta, changing) [3] |
| Power BI / Looker Studio | Read-only Postgres views/CSV | Low |

## 10. Risks and adoption barriers

| Risk / barrier | Likelihood | Impact | Mitigation |
|---|---|---|---|
| "Excel + MIS executive is good enough"; WTP below cost | Medium–High (Assumption) | High | Phase 0 WTP tests; position on control and accuracy, not only time |
| Branch staff won't use a portal | Medium | High | Accept email-in and WhatsApp-forwarded files; Bangla UI; nothing new to learn beyond "upload" |
| Onboarding is too bespoke, so the business becomes a services company | High | High | Paid onboarding; reusable export templates; refuse custom features outside the roadmap |
| Large chains build in-house; ERP vendors add the feature | Medium | Medium | Target mid-tier; partner with ERP vendors |
| PDPA enforcement (~2027), cross-border data | Medium | Medium–High | BD hosting; no HR/biometric data in the MVP; DPA; counsel review [5][7] |
| Power and internet disruption | High | Medium | Late-data flags, queued uploads [5] |
| Payment friction (USD cards) | Medium | Medium | BDT invoicing, bank transfer, SSLCOMMERZ/bKash [5] |
| Solo-founder capacity (dev + sales + support) | High | High | Tight MVP; ≤5 customers until onboarding is templated |
| Security incident (cross-tenant leak) | Low–Medium | Critical | RLS, CI tests, MFA (P0 items) [7] |

---

## 11. Strategic directions compared

| Dimension | **A. Small Business MIS Automation** | **B. Mid-sized Company MIS Platform** | **C. Enterprise MIS Intelligence Platform** |
|---|---|---|---|
| Target | 10–100 staff, 1–5 sources, owner-run | 100–1,000 staff, 5–100+ reporting units, 1–5 MIS staff | 1,000+ staff, central BI team, SAP/Oracle |
| Pain fit | Low–Medium: few sources to consolidate [1] | **High**: many branches and formats; consolidation and reconciliation overload [1] | Medium: governance and backlog; tools already in place [1] |
| WTP evidence | Low: free and ~BDT 1,000–6,000/mo tools [5][10] | Unknown, plausibly higher (Assumption) | High, but long procurement [1] |
| Competition | Free tools, Excel, TallyKhata | Status quo + iPaaS + freelancers; **no positioned product found** [3][5] | Incumbent BI, ERP vendors, SIs |
| Product complexity | Low–Medium (self-serve, very simple) | Medium (multi-branch, approvals, RBAC) | **High** (SSO, ABAC, on-prem, DB-per-tenant, certification) [7] |
| Dev requirements | Polished self-serve UX, templates, low support | Core loop + onboarding tooling + 1–2 connectors | Enterprise security stack, SLAs, a team |
| Sales motion | Self-serve, marketing-heavy | Founder-led, design partners, ERP-partner channel | Long enterprise sales, RFPs |
| Cost to serve | Low per customer, but needs volume | Medium (onboarding) | High |
| Time to first revenue (Estimate) | Long: needs volume | **3–6 months** after MVP via design partners | 12+ months |
| Fit for a solo or small team | Possible, but weak economics | **Best** | Poor |

### Recommendation: Direction B, with a narrow wedge

1. **Evidence of pain is strongest** for medium companies with many branches. Both the MIS domain file and the Bangladesh file point there [1][5].
2. **The differentiated features** (front door, approval, later reconciliation) only matter once there are multiple sources. They are the weakest selling point for small firms [3].
3. **Direction C is out of reach** without references, certification and a team [7]. B can grow into C later via dedicated and on-prem deployment, on the same code path [4].
4. **Borrow from A:** keep onboarding light and the UI simple so mid-tier chains can adopt it without an IT project.
5. **First wedge use case:** daily branch sales + stock submission → validated consolidated flash report → approved email distribution. Leave HR/attendance out at first (PDPA restricted data) [7].

---

## 12. Hypotheses to validate (customer interviews)

| # | Hypothesis | Pass signal | Kill / pivot signal |
|---|---|---|---|
| H1 | MIS teams at multi-branch firms spend ≥1 h/day collecting, chasing and standardising branch files | ≥60% of interviewees describe this unprompted, with a time estimate | Most sources already come from one ERP/POS export |
| H2 | Missing or late submissions and format variation are a top-3 pain | Ranked top-3 by ≥50% | Ranked below dashboards/analysis |
| H3 | Management would pay for "approved, audited" reports (control and accuracy), not just time saved | Interviewees cite past wrong-number or wrong-recipient incidents | No incidents; "we trust our MIS person" |
| H4 | Mid-tier chains (10–100 units) will pay BDT 8,000–40,000/month + an onboarding fee | ≥3 LOIs or paid pilots in this band | Acceptable price < BDT 5,000/month |
| H5 | Branch staff will upload through a portal or email-in instead of WhatsApp | Branch managers accept it in pilot; ≥80% of submissions arrive via the product by week 4 | Persistent WhatsApp-only behaviour |
| H6 | Cloud SaaS hosted in Bangladesh is acceptable to retail/distribution buyers | No on-prem demand from target segment | On-prem demanded by most |
| H7 | Reconciliation (POS vs ERP vs bank/EFD) is the next most valuable module | Ranked as top-2 pain by finance heads | Ranked low |
| H8 | Distributors (FMCG/pharma) share the same pain | ≥3 distributor interviews confirm it | Their DMS already consolidates |
| H9 | ERP/POS vendors or Tally/Odoo partners would refer or resell | ≥1 partner agrees to a co-pilot | Vendors see it as competition |
| H10 | Customers already using Power BI want us to feed it, not replace it | Majority prefer "feed Power BI" | Majority want built-in dashboards |

**Top 5 to test first:** H1, H2, H4, H5, H3.

## 13. Validation plan: finding design partners

**Goal:** 15–20 interviews → 3–5 design partners → ≥2 paid or LOI-backed pilots before writing MVP code beyond spikes.

| Step | Activity | Channel (no outreach is done by this agent; the user decides) |
|---|---|---|
| 1 | Build target list: 30–50 mid-tier supershop/retail chains, multi-depot distributors, multi-factory RMG groups | Press lists of supershop chains [5]; employers posting "Executive – MIS" on bdjobs, CareerJet and university career pages [1][5]; LinkedIn |
| 2 | Recruit interviewees: MIS executives (users) and Finance/MIS heads (buyers) | LinkedIn; personal network; university alumni; BASIS/e-CAB events (Assumption: relevant associations) |
| 3 | 45-min problem interviews (no pitch): walk through yesterday's report; collect anonymised sample files; ask about time, incidents and tools | Interview guide built on H1–H10 |
| 4 | WTP probe: Van Westendorp four questions + "what would you stop paying for?" | Same interview, final 10 min |
| 5 | Concierge pilot: for 2–3 firms, run their daily consolidation for 2–4 weeks using scripts + a manual approval email. Measure time saved and errors caught | Tests value before UI exists |
| 6 | Partner channel test: 3–5 conversations with Odoo/Tally partners and local ERP vendors [5] | Partner pages listed in [5] |
| 7 | Decide: proceed / narrow / pivot, using the pass/kill signals above | Written decision memo |

**Ethics and privacy:** collect only anonymised or synthetic sample files. Sign a simple NDA. Do not collect HR, NID or biometric data during validation [7].

---

## Sources

All accessed 2026-12-22.

1. MIS_DEPARTMENT_ANALYSIS.md (sibling): roles, size comparison, AFP/APQC time split, Panko audits.
2. MIS_WORKFLOW_ANALYSIS.md (sibling): workflow composites and time estimates.
3. MARKET_AND_COMPETITOR_RESEARCH.md (sibling): competitor capabilities, list prices, commodity features, WhatsApp pricing, Tally pricing.
4. PROPOSED_SYSTEM_ARCHITECTURE.md (sibling): stack, licences (n8n SUL, Metabase AGPL), Power BI Embedded cost, deployment modes.
5. BANGLADESH_MARKET_ANALYSIS.md (sibling): segments, local vendors, HR SaaS prices, POS prices, PDPA, payments, power/internet.
6. AI_AGENT_ARCHITECTURE.md (sibling): LLM cost controls; per-token prices deliberately not quoted.
7. SECURITY_AND_GOVERNANCE.md (sibling): PDPA Act 63/2026 status, tenancy models, MVP security must-haves.
8. AUTOMATION_OPPORTUNITY_MATRIX.md (sibling): priority waves.
9. END_TO_END_AUTOMATION_WORKFLOWS.md (sibling): workflow designs.
10. BDStall, "Inventory POS Billing Software Monthly Subscription" (listing, BDT 1,000) — https://www.bdstall.com/details/inventory-pos-billing-software-monthly-subscription-137777/ ; BME, "Tally Prime Accounting Software Price in Bangladesh" (reseller) — https://bme.com.bd/software/management-software/tally — seen via search summary; reseller figures conflict.
11. Multiplier, "Average salary in Bangladesh" (entry SE BDT 25,000–47,000/mo; senior 41,000–100,000/mo) — https://www.usemultiplier.com/bangladesh/average-salary ; Payscale, "Software Engineer salary in Bangladesh" — https://www.payscale.com/research/BD/Job=Software_Engineer/Salary — search summary only; aggregator data, noisy.
12. WHTop aggregator listings of Bangladesh BDIX VPS (e.g. Diana Host NVMe VPS M5, 4 vCPU/8 GB, BDT 8,999/mo; Host Seba BDIX Pro BDT 3,444/mo) — https://www.whtop.com/plans/dianahost.com/149131 ; https://www.whtop.com/plans/hostseba.com/166385 — third-party, verify on provider sites.
13. HasThemes blog, Odoo cost in Bangladesh (implementation BDT 3–5 lakh small to 20–50+ lakh large) — https://hasthemes.com/blog/?p=69940 — vendor blog, search summary only.
