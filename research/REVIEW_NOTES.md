# Review Notes — Independent Research Review

- **Review date:** 2026-12-22
- **Reviewer role:** Independent Research Reviewer (spot-check of cited sources, cross-file consistency, minimal corrections)
- **Files reviewed:** MIS_DEPARTMENT_ANALYSIS.md, MIS_WORKFLOW_ANALYSIS.md, AUTOMATION_OPPORTUNITY_MATRIX.md, MARKET_AND_COMPETITOR_RESEARCH.md, BANGLADESH_MARKET_ANALYSIS.md, AI_AGENT_ARCHITECTURE.md, END_TO_END_AUTOMATION_WORKFLOWS.md, PROPOSED_SYSTEM_ARCHITECTURE.md, SECURITY_AND_GOVERNANCE.md
- **Not reviewed or edited:** PRODUCT_GAP_ANALYSIS.md, BUSINESS_FEASIBILITY.md, DEVELOPMENT_ROADMAP.md (being written concurrently by another agent)
- **Method:** Pages were fetched directly where possible. Where a fetch was blocked (HTTP 402/403), web search was used and this is stated in the verdict. No vendor was contacted. Nothing was installed.

**Totals:** 49 numbered checks. 38 Confirmed, 8 Partially confirmed, 1 Not confirmed, 1 Contradicted, 1 not checkable (blocked). 14 content edits across 3 files, plus this file.

---

## 1. Checks

Verdicts: **Confirmed** / **Partially confirmed** / **Not confirmed** / **Contradicted**.

### 1.1 Bangladesh law

| # | Claim | File | Source checked | Verdict | Action |
|---|---|---|---|---|---|
| 1 | PDP Act is Act/Law No. 63 of 2026 | BD, SEC | cybersecuritydatabase.org PDPA page; Securiti; BD Advocacy; bdlaws PDF filename | Confirmed (official HTML is garbled; the number comes from the PDF filename and secondary sources) | None |
| 2 | Act adopted on 10 April 2026 (SEC) / 9 April (BD, via [5]) | BD, SEC | cybersecuritydatabase.org ("adopted 10 April 2026"); BD Advocacy ("passed 9 April 2026") | Partially confirmed: the secondary sources differ by one day (passage vs adoption/assent?) | BD row now notes both dates |
| 3 | Act "in force 15 April 2026" (BD, via Omnistra [4]) | BD | cybersecuritydatabase.org and BD Advocacy both say **deemed in force from 6 Nov 2025**; Omnistra itself says "reported" | **Contradicted** | BD row corrected to "deemed in force 6 Nov 2025"; 15 April flagged as likely wrong |
| 4 | ss.23 and 31–35 deferred to a notified date | BD, SEC | cybersecuritydatabase.org; BD Advocacy | Confirmed | None |
| 5 | Enforcement around May 2027 | BD, SEC | Omnistra ("reported"); the database says notification comes "after 18 months from promulgation" | Partially confirmed (an inference, not a fixed date) | None (already hedged in both files) |
| 6 | Penalties up to Tk 25 lakh / Tk 50 lakh | BD, SEC | Securiti; cybersecuritydatabase.org | Confirmed (secondary). SEC correctly notes a turnover-based model in a source on the Ordinance | None |
| 7 | "No blanket data localisation" (stated as a feature of the Act) | BD | FE 25 Oct 2025 (a government statement on the Ordinance, **before gazettal**); Omnistra says the Nov 2025 text required a synchronised in-country copy, narrowed in Feb 2026 | Partially confirmed: true only for the government's description of the Ordinance; sources conflict; Act wording unverified | BD summary and §5.3 caveated (see C1) |
| 8 | Act restricts large transfers of NID/passport/TIN, biometric, genetic, criminal-record data | BD, SEC | Securiti; BD Advocacy | Confirmed (secondary) | None |
| 9 | Cyber Security Act 2026 = Act No. 81 of 2026, adopted 10 Apr 2026, deemed in force 21 May 2025, s.20 omitted by Act No. 99 of 1 Jul 2026, NCSA/CERTs/CII annual audit | SEC | cybersecuritydatabase.org CSA page | Confirmed (secondary database; official page not fetched) | None |
| 10 | Official bdlaws page for the PDP Act exists | SEC | bdlaws act-1692.html | Confirmed that the page exists; text garbled, as SEC says | None |
| 11 | Bangladesh Bank cloud guideline (Mar 2023) applies to banks, NBFIs, MFS, PSPs | BD | FE 17 Mar 2023 | Confirmed | None |
| 12 | "Private cloud is favoured for core data" (BB guideline commentary) | BD | FE [24] says the guideline does **not** prescribe a deployment model | **Not confirmed** | Relabelled **Unverified** |
| 13 | NGO ≤ Tk 50 lakh rule came from a "2025 amendment" | BD | ICNL: a Dec 2025 ordinance, enacted April 2026; the Tk 50 lakh refers to foreign donations | Partially confirmed | Wording corrected |

### 1.2 Bangladesh statistics and market

| # | Claim | File | Source checked | Verdict | Action |
|---|---|---|---|---|---|
| 14 | 2.44% of 11.19 lakh manufacturing units use computers/IT (Economic Census 2024) | BD | Daily Star [17] returned HTTP 402; the search index of the same article gives 2.44% of 11.19 lakh, BBS Economic Census 2024 | Partially confirmed (press only; BBS table not seen) | None (already labelled as a press report) |
| 15 | 46% of firms used computers and 50% had internet, 2019–22 (WB Digital Progress & Trends 2023) | BD | Daily Star [18], 24 Apr 2024 | Confirmed | None |
| 16 | ">40% of firms keep handwritten records" cited to [18] | BD | Not in [18]. It comes from a 2021 World Bank manufacturing survey ("Gearing Up…"), reported alongside [17]; the WB text reportedly says "around half" | Partially confirmed; **misattributed** | Citation moved to [17], scope (manufacturing, 2021) added |
| 17 | 31% of online MSMEs cite lack of knowledge (n=1,048) | BD | DAI PDF (text extracted) | Confirmed. n=1,048 is the whole sample, 51% online, June 2021 | Wording clarified |
| 18 | Internet subscriptions 137.81M in Sep 2026, cited to [20] | BD | [20] (FE, 3 Aug 2026) gives June: 135.94M. 137.81M is in FE 4 Dec 2026 | Partially confirmed: number correct, **source wrong** | New source [53] added; June total added |
| 19 | June 2026 split: 120.84M mobile, 15.10M fixed | BD | FE [20] | Confirmed | None |
| 20 | ~0.8M VAT filers, <0.4M online (~50%), gazette for 11 sectors drafted (Sep 2026) | BD | FE 21 Sep 2026 | Confirmed (the article lists 12 items under "11 sectors"; the gazette was not yet issued) | None |
| 21 | "Fewer than 20,000 EFD machines installed by 2024" | BD | TBS [8], 10 Dec 2023: ~18,000 businesses over three years against a 3.5 lakh target | Partially confirmed (businesses, not machines; Dec 2023) | Corrected |
| 22 | Shwapno MIS Executive posting (Power BI, automate reporting, deadline 13 Mar 2025) | BD | EWU CCC notice | Confirmed | None |
| 23 | Shwapno > 1,000 outlets | BD | TBS, 9 Aug 2026 (1,001 outlets) | Confirmed | None |
| 24 | >1,500 supershops, ~600 chain outlets | BD | Prothom Alo, **27 Jan 2024** | Confirmed but stale (Shwapno alone had 440 outlets then and 1,001 now) | Date and staleness caveat added |
| 25 | PiHR BDT 2,500/4,000/6,000 per month | BD | SoftwareFinder | Confirmed (third-party listing) | None |
| 26 | HRMS BD BDT 3,000 (≤30 employees) / 5,000 (≤60) per month | BD | Slashdot | Confirmed (third-party listing) | None |
| 27 | TallyPrime BD Silver USD 405, Gold USD 1,215 perpetual | BD, MKT | Official page returned 403; the search index of tallysolutions.com/bd confirms both prices | Confirmed (via search index); a reseller lists conflicting BDT prices | None |
| 28 | DGHS used DHIS2 from 2009, nationally by 2011 | BD | dhis2.org | Confirmed | None |
| 29 | POS BDT 12k–65k (bdstall) | BD | bdstall returned 403 | Not checked (blocked); remains [V] | Listed as unverified |

### 1.3 Tools, licences and prices

| # | Claim | File | Source checked | Verdict | Action |
|---|---|---|---|---|---|
| 30 | n8n Sustainable Use License: internal business use only; distribution only free for non-commercial purposes; `.ee` files need an Enterprise licence | ARCH | n8n LICENSE.md | Confirmed | None |
| 31 | n8n Starter €20, Pro €50, Business €667 (annual); 2.5K/10K/40K executions; Business self-hosted; daily licence ping | MKT | n8n.io/pricing | Confirmed | None |
| 32 | Metabase OSS AGPL; embedding needs AGPL compliance, the Embedding licence (keep "Powered by Metabase") or a commercial licence | ARCH, MKT | metabase.com/license | Confirmed | None |
| 33 | Metabase Starter $100/mo, Pro $575/mo, Enterprise from $20k/yr; SDK embedding, white-label, row/column permissions, tenant isolation Pro/Enterprise only; AI 1M tokens free then $3.75/1M | ARCH, MKT | metabase.com/pricing | Confirmed | None |
| 34 | Power BI Pro 8 scheduled refreshes/day; PPU/Premium/Fabric 48; schedule disabled after 4 consecutive failures | MIS, WF, MATRIX, MKT | MS Learn, scheduled refresh (updated 2026-05-06) | Confirmed. Not mentioned in the files: refresh pauses after 2 months of inactivity | None (minor omission noted) |
| 35 | Power BI subscriptions: images show the owner's RLS view; no sensitivity label on email body/preview; renamed page breaks subscription; subscribing others needs Pro/PPU; external recipients only on paid non-PPU capacity | MKT | MS Learn, end-user-subscribe (updated 2026-11-20) | Confirmed | None |
| 36 | Power BI Pro $14, PPU $24 user/month paid yearly; Copilot only on Fabric capacity plans | MKT | microsoft.com Power BI pricing | Confirmed | None |
| 37 | Power Query Combine Files needs the same file type and structure | MIS, WF, MATRIX | MS Learn, combine-files-overview | Confirmed ("same file type and structure (including the same columns)") | None |
| 38 | From Folder: same schema, headers, types and column count; column order may differ | MKT | MS Support, import from folder | Confirmed | None |
| 39 | Google Workspace Starter $7, Standard $14, Plus $22; Gemini in Sheets not in Starter | MKT | workspace.google.com/pricing | Confirmed (intro discounts from Jan 2027 not mentioned) | None |
| 40 | Apps Script triggers 90 min/day consumer, 6 h/day Workspace; 6 min per execution | MATRIX | Google Apps Script quotas | Confirmed | None |
| 41 | Celery does not support Windows | ARCH | Celery docs | Confirmed | None |
| 42 | procrastinate: MIT, PostgreSQL 13+, periodic tasks and retries | ARCH | procrastinate docs | Confirmed | None |

### 1.4 Benchmarks, surveys and security standards

| # | Claim | File | Source checked | Verdict | Action |
|---|---|---|---|---|---|
| 43 | Spider 2.0: 632 tasks; o1-preview 21.3% vs 91.2% Spider 1.0 and 73.0% BIRD | AI, E2E | arXiv 2411.07763 abstract | Confirmed | None |
| 44 | Spider 2.0 leaderboards: Lite 76.23 (5th 72.02), Snow 96.70, DBT 65.6; scores "may change" | AI | spider2-sql.github.io | Confirmed | None |
| 45 | BIRD: top test entry 83.62 (SiriusAI-SQL, 2026-12-09); human 92.96; paper: ChatGPT 40.08%, 12,751 pairs, 95 DBs, 33.4 GB | AI, E2E | bird-bench.github.io; arXiv 2305.03111 | Confirmed | None |
| 46 | AFP 2025: n=362, 96% use spreadsheets for planning, 93% for daily/weekly reporting | MKT | AFP report page | Confirmed | None |
| 47 | FP&A time 42% gathering / 33% administering / 25% analysis (AFP/APQC, 430+, ~2019) | MIS, MATRIX | Vena blog (2023) | Confirmed (survey year inferred from a URL, as MIS already says) | None |
| 48 | DataRails: 41% of FP&A manual, ~10 h/week, 70% Excel, 41% CFOs say error correction is the biggest challenge (200 CFOs, Feb 2022) | MIS, WF | PR Newswire | Confirmed (vendor survey, correctly labelled) | None |
| 49 | Panko: 83% weighted (163 sheets) and 91% Core 5 (MIS/MATRIX); "at least 86%" in recent audits (MKT) | MIS, MATRIX, MKT | panko.com Audits page (84% in text, 83% in table, 91% Core 5); arXiv 0802.3457 PDF ("at least 86%") | Confirmed: the figures come from two different Panko documents, so they are not a contradiction | None |
| — | Gartner: poor data quality costs "at least $12.9M/yr" (2020 research) | MIS, MKT | IBM page cites "a Gartner report", average USD 12.9M, no year | Partially confirmed (year not visible) | None (both files already mark it secondary) |
| — | OWASP LLM Top 10 2026 keeps Prompt Injection at #1 (via CSA, 21 Oct 2026); OWASP Top 10:2025 A01 Broken Access Control, A04 Cryptographic Failures | AI, SEC | CSA article; top10.owasp.org/2025 | Confirmed. Note: the 2026 list renumbers items (e.g. Excessive Agency LLM06→LLM03), and the files use 2025 IDs | None (AI file already flags this) |

Rows marked "—" are supplementary and not counted in the 49.

**Verdict counts (49 numbered checks):** Confirmed 38 · Partially confirmed 8 (#2, 5, 7, 13, 14, 16, 18, 21) · Not confirmed 1 (#12) · Contradicted 1 (#3) · Not checkable/blocked 1 (#29)
*(Misattributions (#16, #18) count as Partially confirmed because the number itself is right. #24 is counted as Confirmed but is stale.)*

---

## 2. Contradictions between files

| ID | Contradiction | Files | Proposed resolution | Status |
|---|---|---|---|---|
| C1 | **Data localisation.** BD said the Act has "no blanket localisation". SEC recommends hosting HR/payroll/biometric data in Bangladesh and says Ordinance-era rules required in-country storage of confidential/restricted data. | BD §Summary, §5.3; SEC §0, §9.1 | Both positions rest on secondary sources about the **Ordinance**. The Act's text is unverified. Resolution: (a) the legal status is **Unverified**: a government statement says no blanket localisation, but restricted data (NID, biometric) has transfer conditions; (b) in-country hosting of Restricted data is a **conservative design choice**, offered as an option or default, not marketed as a legal requirement; (c) get the official Act text translated and reviewed by local counsel before launch. | Caveats added to both files |
| C2 | **PDP Act dates.** BD: passed 9 Apr, "in force 15 Apr 2026". SEC: adopted 10 Apr, deemed in force from 6 Nov 2025. | BD §5.3; SEC §0, §9.1 | Use SEC's version (two secondary sources agree on 6 Nov 2025). Treat 9 vs 10 April as unresolved until the gazette is read. | BD corrected |
| C3 | **Standalone vs reuse.** ARCH §1 says the project is standalone with no dependency on any existing system, but an orphaned table directly below it recommended reusing another codebase's commits, tables (`attendance_events`, `employees`), an ERP sync worker, and "an in-house attendance data source". | ARCH §1 | The standalone statement wins, per the project owner's instruction that this is a new project. The orphaned fragment was removed. | Fixed |
| C4 | **Face-recognition attendance assumed.** E2E Workflow 2 and SEC §0/§6 assume a face-recognition attendance integration (review queues, match confidence). BD, MKT and ARCH treat attendance as generic biometric/HRM exports. | E2E, SEC vs BD, MKT, ARCH | Treat attendance as a generic export source. Keep face-recognition specifics as *one optional connector type*. Also flagged by the concurrent roadmap/gap docs. | Not edited (design content; noted for consolidation) |
| C5 | **Target segment / size.** MIS §3: medium companies (100–1,000 staff) are the strongest fit. BD §6: #1 is mid-to-large multi-factory RMG/manufacturing, #2 retail chains. MKT §1: SMB/mid-market in emerging markets. | MIS, BD, MKT | These are compatible if stated as "mid-market multi-branch organisations". The **sector** is still open: BD favours RMG, while sales/stock workflows (E2E Workflow 1, MKT §13) favour retail and distribution, where BD has the least evidence. Decide with primary interviews. | Not edited |
| C6 | **Pricing model.** MKT §13: per-company flat SaaS. BD §5.6: mid/large firms likely prefer a one-time licence + AMC or on-prem ([A], unvalidated). | MKT, BD | Both are assumptions. Offer SaaS (BDT) plus an on-prem licence + AMC option and validate in interviews. | Not edited |
| C7 | **AI access to sensitive data.** AI_AGENT: C4 Restricted data (salary, NID, biometric) is "**never** sent to an LLM". SEC §0: the assistant "never sees raw salaries or biometrics **unless a policy explicitly allows**". | AI §data classes; SEC §0 | Adopt the stricter AI_AGENT rule for biometric and national IDs (never). If salary analytics are needed, allow only aggregated or pseudonymised salary via policy. | Not edited (design choice for the main agent) |
| C8 | **BI stack.** ARCH: custom React dashboards in the MVP, Superset optional, Metabase not used in the MVP (AGPL/paid embedding). AI_AGENT and MIS treat Metabase/Power BI as the customer's existing BI that the platform feeds. | ARCH vs AI, MIS | Compatible: the platform *feeds* customer-owned BI (read-only views/exports) and does not *embed* AGPL Metabase. State this explicitly in the consolidated architecture. | Not edited |
| C9 | **Spreadsheet error rates** 83–91% (MIS, MATRIX) vs "≥86%" (MKT) | MIS, MATRIX, MKT | Not a real contradiction: two different Panko documents. Cite as "83–91% across field audits (Panko)". | Not edited |

---

## 3. Edits made (log)

| # | File | Change | Reason |
|---|---|---|---|
| E1 | PROPOSED_SYSTEM_ARCHITECTURE.md §1 | Removed an orphaned table fragment and a "[Rec] Reusing this stack…" paragraph that referenced another codebase (commit hashes, `attendance_events`/`employees` tables, `ERP_DRY_RUN` worker, "in-house attendance data source") | It contradicted the standalone-project statement directly above it and the owner's instruction that this project is not linked to any other project (C3) |
| E2 | BANGLADESH_MARKET_ANALYSIS.md Summary | Handwritten-records claim re-attributed from [18] to [17], with the 2021 WB manufacturing survey named | Misattribution (#16) |
| E3 | BD §1.2 table | Same correction plus scope (manufacturing, 2021; WB text says "around half") | #16 |
| E4 | BD Summary | "No blanket localisation" reframed as a government statement on the Ordinance; caveat that the Act's wording is unverified and sources conflict | C1, #7 |
| E5 | BD §5.3 "Act" row | Added 10 April adoption (database) and the deemed in-force date of 6 Nov 2025; flagged 15 April as likely wrong | C2, #3 |
| E6 | BD §5.3 "Localisation" row | Dated the FE statement (pre-gazettal); added the conflicting Omnistra/SCL readings; Act wording marked Unverified | C1 |
| E7 | BD §5.3 "Financial sector" row | "Private cloud favoured" relabelled Unverified | #12 |
| E8 | BD §5.2 internet table | Sep 2026 figure re-sourced to a new [53]; mobile/fixed split and Oct figure added; June total 135.94M added | #18 |
| E9 | BD Sources | Added [53] FE, 4 Dec 2026 | #18 |
| E10 | BD §5.4 EFD row | "Fewer than 20,000 machines by 2024" → "~18,000 businesses by Dec 2023 vs a 3.5 lakh target" | #21 |
| E11 | BD §2 NGO row | "2025 amendment" → "Dec 2025 ordinance enacted April 2026"; "foreign donations" | #13 |
| E12 | BD §2 Retail row | Supershop count dated Jan 2024 and marked stale | #24 |
| E13 | BD §1.2 DAI row | Clarified sample (n=1,048 total, 51% online, June 2021) | #17 |
| E14 | SECURITY_AND_GOVERNANCE.md §0 item 5 | Reviewer note: in-country hosting is a conservative design choice, not an established legal requirement | C1 |
| E15 | REVIEW_NOTES.md | Created (this file) | — |

---

## 4. Remaining unverified claims (priority order)

1. **Official text of PDP Act 2026 (Act 63/2026)**: localisation/transfer wording, data classification tiers, breach-notification timing, which penalty model applies, exact passage/assent date. Every legal statement in BD and SEC currently rests on secondary summaries (Securiti, cybersecuritydatabase.org, BD Advocacy, Omnistra, SCL). **Highest priority: needs Bangladeshi counsel.**
2. Whether the National Data Management Authority is operational, and the status of the National Data Management Ordinance 2025.
3. Whether the NBR online-VAT-return gazette (draft, Sep 2026) is now in force; Mushak form mapping; current EFD/SDC sector list and thresholds.
4. BBS Economic Census 2024 primary table for the 2.44% figure (Daily Star blocked with HTTP 402).
5. Bangladesh Bank cloud guideline circular text (deployment model, offshore hosting conditions).
6. SSLCOMMERZ and bKash merchant fees (only conflicting third-party figures).
7. Supershop POS prices (bdstall blocked), PrismERP "$5,000 one-time" (Software Advice blocked), Accord HRM / Jibika prices (blog claims), TallyKhata "~1M MAU".
8. FES "digital adoption index 0.35" and BRAC University Tally adoption study (search snippets only).
9. All MKT third-party prices marked [3P]: Looker Studio Pro, Zoho Analytics, Julius AI, NetSuite, Cube, M365 Copilot promo dates.
10. Power BI Embedded A1/F8 prices (third-party ThoughtSpot figures; Microsoft's pricing page did not render).
11. The FP&A Trends "45% of FP&A time on cleaning and reconciling" figure (search snippet only).
12. Willingness to pay, cloud vs on-prem preference, Bangla UI need, pharma/FMCG distribution practice in Bangladesh: assumptions with **no** survey evidence. Needs primary interviews.
13. All step-time estimates in MIS_WORKFLOW_ANALYSIS.md and time-savings percentages in AUTOMATION_OPPORTUNITY_MATRIX.md are labelled **Estimate** (analyst judgment). They are not measurements and should not be quoted as findings.

## 5. General observations

- Evidence labelling is generally good and honest in all nine files. Most hedges ("reported", "search snippet only", "[3P]") are accurate.
- The BD file's weakest areas were the ones the task flagged: claims taken from search snippets. Two were misattributed (#16, #18) and one was stale (#24). The headline numbers themselves held up.
- Text-to-SQL, licence, Power BI and Power Query claims are accurate and well cited.
- Leaderboard numbers (Spider 2.0, BIRD) are self-submitted and change over time. Re-check them before quoting them externally.
