# Market and Competitor Research — MIS Department Intelligence & Automation Platform

**Research date:** 2026-12-22 (all pricing and URLs checked on this date)
**Author role:** Market and Competitor Research Agent
**Scope:** BI/reporting tools, workflow automation, ERPs, spreadsheet/AI tools, and niche products closest to an "MIS automation" product (collect departmental Excel/CSV → clean/validate → reconcile → scheduled reports, dashboards, KPI alerts, approval before distribution, natural-language queries).
**Method:** Web search and official vendor pages/docs only. No sign-ups, trials, purchases, or installs.

### Evidence labels used in this document

| Label | Meaning |
|---|---|
| **[F] Fact** | Verified on the vendor's official docs or pricing page on 2026-12-22 |
| **[V] Vendor claim** | Vendor marketing language; not independently verified |
| **[I] Independent finding** | Surveys, academic research, analyst research, review sites (G2/Capterra/Gartner Peer Insights), resellers, community |
| **[3P] Third-party price** | A price only found in third-party sources, not on the official page |
| **[R] Recommendation** | This agent's own analysis |

> **Pricing caveat:** Prices change often, are frequently localized by visitor location, and several pages state they are "for marketing purposes only". Every price below is a list price as shown on 2026-12-22 and must be rechecked before any decision. "$" on Microsoft, Make, Airtable, Coefficient and Rows pages is shown without an ISO currency code; on US-locale pages it is presumed USD.

---

## 1. Summary

1. **[F] Every building block already exists separately.** Scheduled/subscribed report delivery (Power BI, Looker Studio, Tableau Pulse, Metabase, Superset), multi-file consolidation (Excel Power Query "From Folder"), workflow automation (Power Automate, n8n, Zapier, Make, Zoho Flow) and natural-language AI over data (Copilot/Agent Mode in Excel, Gemini in Sheets, Ask Zia, Tableau Agent, Qlik Answers, Looker Conversational Analytics) are mainstream, often in low-cost tiers [1][5][9][20][21][27].
2. **[I] Yet spreadsheets still dominate reporting work.** AFP's 2025 FP&A Benchmarking survey (362 respondents): 96% use spreadsheets for planning and 93% for reporting daily or weekly [30]. Vena's 2026 report: 90% use Excel for at least some modeling/reporting [31] (vendor-run survey). FP&A Trends 2025 research reports up to 45% of FP&A time is consumed by cleaning and reconciling data [32] (reported via search; secondary).
3. **[R] The gap is not features but *assembly and operation*:** the "last mile" between messy, inconsistently formatted branch submissions and a trusted, approved report. BI tools assume clean, modeled data; Power Query assumes same-schema files [22]; automation tools assume someone technical builds and maintains the flows.
4. **[R] Closest existing products are finance-specific (Datarails, Cube — FP&A consolidation) or analyst-specific (Julius AI, Rows, Coefficient).** None found that is positioned as a general MIS-team "intake → validation → reconciliation → approval → distribution" product for non-finance operational reporting (sales, inventory, attendance, collections) for SMB/mid-market in emerging markets. This is an inference from the products reviewed, not an exhaustive market scan.
5. **[R] Strongest opportunity:** an opinionated, template-driven "MIS operations" layer that sits *in front of* existing BI/ERP (not replacing them), with: submission tracking per branch/department, schema mapping for messy Excel, validation rules, reconciliation, human approval gate, and distribution via email/WhatsApp — with local-ERP/Tally connectors.

---

## 2. Product category map (they are not all direct competitors)

| Category | Products | Relationship to our idea |
|---|---|---|
| BI & dashboards | Power BI, Tableau, Looker / Looker Studio, Zoho Analytics, Qlik Cloud, Domo, Sisense | **Adjacent / downstream.** Strong at visualization and scheduled delivery; weak at intake of messy submissions and human approval workflows. Likely *integration targets*, not head-to-head rivals |
| Open-source BI | Metabase, Apache Superset | **Adjacent / possible components** (embed or reuse) |
| Workflow automation (iPaaS) | Power Automate, n8n, Zapier, Make, Zoho Flow | **Substitute for technical teams** ("build it yourself"); also possible components |
| ERP / business systems | SAP Business One, SAP S/4HANA, Oracle NetSuite, Dynamics 365 Business Central, Odoo, ERPNext, (TallyPrime regionally) | **Data sources.** Built-in reporting covers data *inside* the ERP; MIS work persists for cross-system and non-ERP data |
| Spreadsheets + AI | Excel (Power Query, Copilot/Agent Mode), Google Sheets (Gemini), Airtable | **Incumbent "competitor" = status quo.** Most MIS work happens here |
| Data prep / analytics automation | Alteryx | **Adjacent**, enterprise-priced |
| FP&A / finance consolidation | Datarails, Cube | **Closest in workflow** (consolidate spreadsheets, governed), but finance-only scope |
| Spreadsheet connectors / AI analysts | Coefficient, Rows, Julius AI | **Close in user persona** (analyst automating reports), narrower scope |

---

## 3. BI and reporting platforms

### 3.1 Profiles

| | **Microsoft Power BI** | **Tableau (Salesforce)** | **Google Looker / Looker Studio** | **Zoho Analytics** |
|---|---|---|---|---|
| Main purpose | Self-service + enterprise BI, part of Microsoft Fabric | Visual analytics, governed BI | Looker: semantic-model BI platform; Looker Studio: free dashboarding | SMB-friendly BI with AI assistant |
| Target customers | All sizes; strong in Microsoft 365 shops | Mid-market to enterprise | Looker: enterprise/data teams; Studio: SMB/marketing | SMB to mid-market, Zoho ecosystem |
| Scheduled / subscribed reports | **[F]** Email subscriptions hourly/daily/weekly/monthly/after refresh; up to 24 subscriptions per report; PDF/PPTX full-report attachments need Premium/PPU; paginated report attachments PDF, PPTX, XLSX, DOCX, CSV, XML; dynamic per-recipient subscriptions (preview); subscribing others requires Pro/PPU; external recipients only on paid non-PPU capacity [2] | **[F]** Tableau Pulse digests via email/Slack (daily/weekly/monthly) with off-cycle alerts on unfavorable trends [12] | **[F]** Looker Studio scheduled email with PDF; free tier = 1 schedule per report; Pro = up to 200; Slack/Google Chat delivery is Pro-only [9] | **[V]** Scheduled emailing and alerts (not verified in detail on 2026-12-22) |
| Refresh limits | **[F]** Pro 8 refreshes/day; PPU and Fabric 48/day [1] | — | — | — |
| AI features | **[F]** Copilot and Fabric workloads listed only on Fabric capacity plans [1] | **[F]** Tableau Agent in Pulse requires Tableau+ or "Try AI" [12] | **[F]** Looker Conversational Analytics: usage-based billing from 2027-02-01; overage $3.00/1M input and $20.00/1M output tokens [8] | **[F]** "Ask Zia" agents on all plans incl. Free (Data Analysis, Visualization, Formula, SQL agents); Data Prep Agent from Basic; credits-based [5] |
| Deployment | Cloud (Fabric); Power BI Report Server on-prem (not re-verified here) | Cloud, Server (self-managed) [10] | Cloud (Google Cloud) [8] | Cloud; separate on-prem edition (price page not captured) [5] |
| Pricing (official, 2026-12-22) | **[F]** Free; Pro **$14.00 user/month, paid yearly**; PPU **$24.00 user/month, paid yearly**; Fabric capacity variable [1] | **[F, via official pages in search index; direct fetch blocked 403]** Standard: Creator $75, Explorer $42, Viewer $15 user/month billed annually; Enterprise: $115 / $70 / $35; Tableau+ by quote [10] | Looker: **Not publicly listed** ("Call sales") [8]. Looker Studio: free. Looker Studio Pro: **[3P]** $9 per user per project per month (TrustRadius and others) [11] | **Not captured on official page** (amounts not in page text) [5]. **[3P]** Basic ~$30, Standard ~$60, Premium ~$145 per month (Capterra/Coefficient) — billing basis unclear [6] |
| Main advantages | Low per-user price; Excel/M365 integration; mature subscriptions | Best-in-class visual analytics; Pulse metric digests | Free Studio; Google ecosystem; semantic layer (LookML) | Low cost; AI on every plan; 250+ connectors (vendor claim) |
| Limitations | **[I]** Steep learning curve (DAX, modeling) and confusing licensing are frequent review complaints on G2/Capterra [33] | High per-user cost; annual contracts only [10] | Looker requires data engineers (LookML); Studio scheduling limited on free tier [9] | Smaller ecosystem outside Zoho |
| Suitable size | S–L | M–L | Studio: S–M; Looker: L | S–M |

| | **Qlik Cloud Analytics** | **Domo** | **Sisense** | **Metabase (OSS)** | **Apache Superset (OSS)** |
|---|---|---|---|---|---|
| Main purpose | Associative BI + automation | Cloud BI + data apps platform | Embedded analytics | Easy self-service BI | Open-source BI for data teams |
| Scheduled reports | **[F]** Enterprise tier "raises included reporting, automation" capacity [7] | **[V]** Alerts, scheduled reports | Not verified | **[V]** Alerts / dashboard subscriptions (standard Metabase feature; not re-verified) | **[F]** Alerts & Reports to email/Slack on schedule; requires Celery beat/workers, SMTP, headless browser (Playwright) [17] |
| AI | **[F]** Qlik Answers with monthly question allowance by edition; MCP server on all plans [7] | **[F]** Domo AI included; "AI Pro" by consumption [13] | Not verified | **[F]** Bring-your-own model/key free; Metabase AI service: first 1M tokens free then $3.75/1M tokens [14] | Not verified |
| Deployment | Cloud (client-managed edition not on page) [7] | Cloud | **[F]** SaaS, dedicated cloud, or on-prem [15] | **[F]** OSS self-host; Pro/Enterprise cloud or self-host [14] | Self-host (Apache 2.0, not re-verified) |
| Pricing (official) | **[F]** Starter **$300/month billed annually for 10 users, 10 GB**; next tiers $825/month (25 GB) and $2,750/month (50 GB) billed annually, unlimited users (edition names inferred by data size); Enterprise not listed [7] | **[F]** Credit-based consumption; user seats free; 30-day trial; **no list price published** [13] | **Not publicly listed** [15] | **[F]** OSS free (AGPL); Starter $100/mo or $1,080/yr (5 users, +$6/user/mo); Pro $575/mo or $6,210/yr (10 users, +$12/user/mo); Enterprise from $20,000/yr; USD excl. tax [14] | Free (OSS) |
| Suitable size | M–L | M–L | M–L (ISVs) | S–M (any with tech staff) | M–L with data engineers |

### 3.2 Independent observations on BI

- **[I]** G2 shows Power BI at ~4.5/5 over ~1,600 reviews; recurring cons are DAX/learning curve, performance on large data, and licensing confusion (especially external sharing) [33].
- **[F]** Power BI's subscription feature has non-trivial gotchas that matter for MIS distribution: images in subscription emails show data **as seen by the subscription owner** under row-level security; sensitivity labels are not applied to email body/preview images; report-page subscriptions break if the page is renamed [2]. **[R]** This is precisely where a governed "approve-then-distribute" step adds value.

---

## 4. Workflow automation platforms

| | **Power Automate** | **n8n** | **Zapier** | **Make** | **Zoho Flow** |
|---|---|---|---|---|---|
| Main purpose | Microsoft cloud flows + RPA | Developer-friendly workflow automation, self-hostable | No-code SaaS integration | Visual no-code scenarios | Zoho-ecosystem integration |
| RPA (desktop/legacy UI) | **[F]** Attended RPA in Premium; unattended in Process plan [16] | No | No | No | No |
| AI | **[F]** Copilot Studio credits sold separately [16] | AI/agent nodes (not re-verified) | **[F]** Agents on all plans (premium add-ons); Copilot in editor; Tables AI fields on paid plans [18] | **[F]** Maia, AI Agents (beta), AI Content Extractor, MCP server on all plans [19] | Not verified |
| Deployment | Cloud + desktop agent | **[F]** Cloud (Starter/Pro), self-hosted (Business); Community Edition self-hosted from GitHub [20] | Cloud | Cloud | Cloud |
| Pricing (official) | **[F]** Premium **$15.00 user/month, paid yearly**; Process **$150.00 bot/month, paid yearly**; Hosted Process **$215.00 bot/month**; Process Mining add-on $5,000 tenant/month [16] | **[F]** Starter **€20/month**, Pro **€50/month**, Business **€667/month**, all billed annually; 2.5K / 10K / 40K executions/month; Enterprise contact sales. Self-hosted license keys must ping n8n's license server daily [20] | **[F]** Free 100 tasks/mo; Pro from **$19.99/mo** (750 tasks, annual) / $29.99 monthly; Team from **$69/mo** (2,000 tasks, annual); USD, billable in 19 local currencies [18] | **[F]** Free 1,000 credits/mo; Core **$9/mo**, Pro **$16/mo**, Teams **$29/mo** at 10,000 credits; annual saves 15% [19] | **Not shown in page text** (plans Free / Standard / Professional; Free = 100 tasks, 5 flows) [21] |
| Main limitation for MIS teams | **[R]** Requires flow-building skill; connectors licensing tiers | **[R]** Requires technical operator; self-hosting = ops burden | **[R]** Per-task cost grows with volume; no data-quality semantics | **[R]** Same as Zapier; credits per module action [19] | **[R]** Best only inside Zoho stack |
| Suitable size | S–L (M365 shops) | S–L with dev skills | S–M | S–M | S–M (Zoho users) |

**[R] Assessment:** these tools can move files and trigger emails but have no built-in concept of "branch X hasn't submitted today", "column mapping for branch Y's layout", "reconciliation variance", or "manager approval before sending". An MIS team has to design all of that by hand — the main reason they stay manual.

---

## 5. Enterprise business systems (ERP)

| | **SAP Business One** | **SAP S/4HANA** | **Oracle NetSuite** | **Dynamics 365 Business Central** | **Odoo** | **ERPNext (Frappe)** | **TallyPrime** (regional) |
|---|---|---|---|---|---|---|---|
| Target | SMB | Large enterprise | Mid-market | SMB–mid | SMB–mid | SMB–mid | Small businesses in South Asia/Middle East |
| Reporting | Built-in reports, Crystal Reports (not re-verified) | Embedded analytics | Saved searches, dashboards (not re-verified) | Built-in + Power BI integration | Built-in reporting, spreadsheet BI (not re-verified) | Report builder, script reports | Built-in accounting/inventory reports |
| Deployment | On-prem / partner cloud | Cloud / on-prem | Cloud only | Cloud (SaaS) | **[F]** Odoo Online, Odoo.sh, on-prem (Custom plan) [23] | **[F]** Free self-host (GPL-3.0) or Frappe Cloud [24] | Desktop/on-prem (server with Gold) [26] |
| Pricing | **Not publicly listed** by SAP. **[3P]** UK G-Cloud document (GBP): ~£1,291.70/yr Professional, ~£662.40/yr Limited named-user subscription [25] | **Not publicly listed** | **Not publicly listed** [I: multiple resellers confirm custom quotes]. **[3P]** ~$999/month base + $129–$199/user/month (reseller estimates) [27] | **[F]** Essentials **$80.00**, Premium **$110.00**, Team Members **$8.00** — user/month, paid yearly [28] | **[F]** Page served **CAD** from our location: Standard CAD 35.20 (discounted; list CAD 44.00), Custom CAD 57.90 (list 73.00) per user/month; One App Free [23]. **[3P/search index]** USD Standard $31.10, Custom $61.00 user/month yearly [29] | **[F]** Software free; Frappe Cloud from $25/mo (₹2,500) on new platform; Standard $50/mo; Classic from $10/mo; no per-user fees [24] | **[F]** Bangladesh site: Silver perpetual **USD 405**, Gold perpetual **USD 1,215** [26] |

**[R] Assessment:** ERPs reduce MIS work only for data that lives inside the ERP. In SMB/mid-market reality, branches often run different systems (or none), so consolidation across ERP exports + spreadsheets + manual submissions remains an MIS job. Open, API-rich ERPs (Odoo, ERPNext) and the regionally dominant Tally are the most relevant connectors for a South-Asian-first product.

---

## 6. Spreadsheet and data tools

| | **Microsoft Excel (+ Power Query, Copilot)** | **Google Sheets (+ Gemini)** | **Airtable** |
|---|---|---|---|
| Role in MIS | The default MIS workbench | Common for SMBs and shared data collection | Lightweight database/app builder |
| Consolidation | **[F]** Power Query "From Folder" combines many files into one refreshable table, **but each file should have the same schema with consistent headers, data types and column count** (column order may differ) [22] | Formulas / Apps Script; connectors (e.g., Coefficient) | Forms + automations |
| AI | **[F/V]** Agent Mode in Excel is GA on web, Windows, Mac; plans multi-step tasks and works directly in the workbook; requires M365 Copilot license or M365 Personal/Family/Premium [34]. Earlier FAQ: no external data-source integration and not available in EU/UK at that time [34] (may be outdated) | **[F]** Gemini in Sheets included from Workspace Business Standard; not on Starter [35] | Not shown on pricing page [36] |
| Pricing (official) | **[3P/search index of microsoft.com]** M365 Copilot $30 user/month; Copilot Business $21 (promo $18 Jul–Dec 2026, sources conflict on end date) [37] — direct fetch of Microsoft page timed out | **[F]** Business Starter $7.00, Standard $14.00, Plus $22 per user/month (USD) [35] | **[F]** Free; Team $20, Business $45 user/month billed annually; Enterprise custom [36] |
| Limitation for MIS | **[R]** Copilot/Agent Mode works on *a workbook*; it is not a submission tracker, scheduler, approval workflow, or audit trail across branches | Same | Not designed for heavy numeric reporting |

**[I] Spreadsheet risk:** Panko's research summarizing field audits found errors in most operational spreadsheets audited — recent, better-method audits found errors in at least 86% [38]. Gartner (2020 research) estimates poor data quality costs organizations at least $12.9M per year on average [39] (dated figure; large-enterprise oriented).

---

## 7. Products closest to our idea

| Product | Actual category | What overlaps with our idea | What's missing vs. our idea | Pricing (2026-12-22) |
|---|---|---|---|---|
| **Datarails** | FP&A / finance consolidation, Excel-native | **[V]** "Finance teams can stay in Excel"; consolidation (multiple charts of accounts, currency translation, intercompany eliminations); AI agents for recurring analyses [40] | Finance-only scope; not for operational/HR/inventory MIS; quote-based | **[F]** Not publicly listed (Professional 2 users/1 integration; Premium 5 users; Expert 15 users — "Request Quote") [40] |
| **Cube** | FP&A, spreadsheet-native (Excel + Google Sheets) | **[V]** Connects ERP/source data to Excel/Sheets, consolidations, budget-vs-actuals [41] | Finance-only; mid-market pricing | **[F]** Tiered Bronze/Silver/Gold, no amounts published; **[3P]** ~$1,500/month starting (TrustRadius) [41] |
| **Coefficient** | Spreadsheet data connector + automation | **[F]** Scheduled refresh (daily/hourly), snapshots, alerts, dynamic recipients, AI functions in Sheets/Excel [42] | Pulls from SaaS/DBs into sheets; does not handle messy human-submitted branch files, validation workflow or approvals | **[F]** Free; Starter $49/mo; Pro $99 per user/mo (max 5); Enterprise custom; annual saves 17% [42] |
| **Rows** | AI spreadsheet with "AI Analyst" | **[F]** AI Analyst tasks, AI Vision on files, integrations, scheduled data-table refresh (daily on Plus, every minute on Pro) [43] | Analyst tool, not a multi-branch MIS operations workflow | **[F]** Free; Plus $8/user/mo ($6 annual); Pro $79/mo + $8/user ($59 + $6 annual) [43] |
| **Julius AI** | AI data analyst (chat over files/DBs) | **[V]** NL analysis, charts, notebooks; scheduled runs on higher tiers (third-party) [44] | Single-analyst productivity; no governance/approval/submission tracking | **[3P]** Plus ~$20, Pro ~$45, Business ~$450/month (official page blocked automated fetch; figures from third parties, conflicting) [44] |
| **Alteryx One** | Data prep & analytics automation | **[F]** Workflow automation runs, orchestration, scheduling on higher tiers [45] | Enterprise-priced, analyst-skill required | **[F]** Starter $250/month (USD, no automation runs); Professional and Enterprise custom [45] |
| **Freelance "MIS automation" services** | Services (Fiverr/Freelancer) | **[I]** Many listings sell Excel MIS reports built with Power Query/Power Pivot/DAX/VBA [46] | Bespoke, fragile, person-dependent | Varies |

**[R]** The existence of a freelance market for "automated Excel MIS reports" is indirect evidence that SMBs need this outcome but lack an off-the-shelf product they can operate without a specialist.

---

## 8. Competitor comparison table (capability view)

Legend: ● strong/native · ◐ partial or needs configuration/skills · ○ absent or not found · ? not verified

| Capability | Power BI | Tableau | Looker Studio | Zoho Analytics | Metabase | Power Automate | n8n/Zapier/Make | Excel + Copilot | Odoo/ERPNext | Datarails/Cube | Coefficient/Rows | Julius AI |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Dashboards | ● | ● | ● | ● | ● | ○ | ○ | ◐ | ◐ | ◐ | ◐ | ◐ |
| Scheduled report delivery | ● [2] | ● [12] | ◐ (1/report free) [9] | ◐ ? | ● ? | ◐ (build it) | ◐ (build it) | ○ | ◐ | ◐ | ● [42] | ◐ [44] |
| Ingest messy, inconsistent Excel from branches | ◐ (Power Query) | ◐ (Prep) | ○ | ◐ | ○ | ◐ | ◐ | ◐ (same-schema only) [22] | ○ | ◐ (finance templates) | ○ | ◐ (AI, ad hoc) |
| Submission tracking (who hasn't sent) | ○ | ○ | ○ | ○ | ○ | ◐ (build it) | ◐ (build it) | ○ | ○ | ◐ ? | ○ | ○ |
| Validation rules / data-quality checks | ◐ | ◐ | ○ | ◐ | ○ | ◐ | ◐ | ◐ | ◐ (in-ERP only) | ◐ | ○ | ◐ |
| Cross-system reconciliation | ◐ (model it) | ◐ | ○ | ◐ | ◐ (SQL) | ○ | ◐ | ◐ | ○ | ● (finance) | ○ | ◐ |
| Human approval before distribution | ○ | ○ | ○ | ○ | ○ | ● (approvals connector, not re-verified) | ◐ | ○ | ◐ | ◐ ? | ○ | ○ |
| KPI threshold alerts | ● (Data Activator) [2] | ● (Pulse) [12] | ○ | ◐ | ● ? | ◐ | ◐ | ○ | ◐ | ◐ | ● [42] | ○ |
| Natural-language Q&A | ● (Fabric Copilot) [1] | ● (Tableau+) [12] | ○ (Looker: ●) [8] | ● [5] | ● [14] | ◐ | ◐ | ● [34] | ◐ | ● [40] | ● [43] | ● |
| WhatsApp distribution/intake | ○ | ○ | ○ | ? | ○ | ◐ (connector) | ◐ (connector) | ○ | ◐ (apps) | ○ | ○ | ○ |
| Self-host / on-prem | ◐ (Report Server) | ● (Server) | ○ | ● (on-prem ed.) | ● | ○ | ● (n8n) | — | ● | ○ | ○ | ○ |
| Usable by non-technical MIS staff | ◐ [33] | ◐ | ● | ● | ● | ◐ | ◐ | ● | ◐ | ● (finance) | ● | ● |

---

## 9. Commodity features (widely available — do not differentiate on these)

| Feature | Evidence |
|---|---|
| Interactive dashboards and charts | All BI tools above; free tiers in Power BI, Looker Studio, Metabase OSS, Superset [1][9][14] |
| Scheduled email of a report/dashboard (PDF/image) | Power BI [2], Looker Studio [9], Tableau Pulse [12], Superset [17], Coefficient [42] |
| Connectors to common SaaS/DBs | Zapier, Make, n8n, Coefficient, Zoho Analytics [18][19][20][42] |
| Natural-language chat over data / AI chart generation | Copilot/Agent Mode in Excel [34], Gemini in Sheets [35], Ask Zia [5], Metabase AI [14], Qlik Answers [7], Rows [43] |
| Basic threshold alerts | Power BI Data Activator [2], Tableau Pulse [12], Coefficient [42] |
| Multi-file append of same-schema files | Power Query From Folder [22] |

**[R]** A new product that leads with "dashboards + AI chat" enters the most crowded, cheapest part of the market (Power BI Pro at $14/user/month; Looker Studio free; Zoho Analytics AI on its Free plan).

## 10. Features that remain hard to configure for non-technical teams

| Hard area | Why (evidence) |
|---|---|
| Data modeling / DAX / LookML | **[I]** Most-cited Power BI complaint on G2/Capterra [33]; Looker requires LookML developers (Developer user license type) [8] |
| Consolidating *differently formatted* files | **[F]** Power Query requires same schema per file [22]; branches rarely comply |
| Building reliable scheduled pipelines | **[F]** Superset reports require Celery beat/workers, SMTP, headless browser config [17]; n8n self-hosting requires operator + daily license ping for paid tiers [20] |
| Licensing to distribute reports | **[F]** Power BI: subscribing others needs Pro/PPU; external recipients need paid non-PPU capacity [2]. **[I]** licensing confusion in reviews [33] |
| Governance of what gets sent | **[F]** Power BI subscription images reflect the owner's RLS view and email body is not sensitivity-labelled [2] |
| Cross-tool approval workflows | **[R]** Requires stitching Power Automate/n8n approvals with BI exports; no BI tool reviewed offers "approve this report before it goes out" natively |

## 11. Where businesses still depend on manual MIS staff

| Manual area | Evidence |
|---|---|
| Spreadsheet-based reporting overall | **[I]** AFP 2025: 93% use spreadsheets for reporting daily/weekly (n=362) [30]; Vena 2026: 90% use Excel for some modeling/reporting (vendor survey, n=431) [31] |
| Cleaning and reconciling data | **[I]** FP&A Trends 2025: up to 45% of FP&A time on cleaning/reconciling (secondary report of the survey) [32] |
| Error-checking spreadsheets | **[I]** Panko: errors in ≥86% of spreadsheets in recent field audits [38] |
| Building/maintaining Excel MIS automation | **[I]** Ongoing freelance market for Power Query/VBA MIS report builds [46] |
| Chasing late or missing branch submissions, fixing layouts, interpreting variances, writing commentary, deciding what management should see | **[R]** Not addressed by any product reviewed; inference from feature review (sections 3–7). Needs primary validation (user interviews) — see gaps |

*Limitation:* independent evidence is strongest for finance/FP&A teams; no comparable survey was found for general (non-finance) MIS teams or for Bangladesh specifically.

## 12. Integration gaps

| Gap | Detail |
|---|---|
| Local / desktop ERPs and accounting | **[F]** TallyPrime is sold in Bangladesh as perpetual desktop licenses (Silver $405, Gold $1,215) [26]; mainstream BI/iPaaS tools have no first-party Tally connector found in this research (not exhaustively verified) |
| Messy Excel from branches | **[F]** Same-schema requirement in Power Query [22]; **[R]** need AI-assisted column mapping + per-branch templates |
| WhatsApp submissions and distribution | **[F]** WhatsApp Business Platform charges per delivered template message (since 2025-07-01); categories and rates change, Meta updates prices quarterly; utility templates inside the 24h window reported billable again from 2026-10-01 (third-party) [47]. **[R]** No BI tool reviewed offers native WhatsApp delivery; this is a regional differentiator but a cost line |
| Email attachments as data source | **[R]** Possible via Power Automate/Zapier/Make, but requires flow building; no BI tool parses incoming emailed reports natively |
| Paper/photo submissions | **[F]** Rows offers AI Vision on files [43]; **[R]** not integrated into a governed MIS pipeline anywhere |
| Low-bandwidth, local-currency billing | **[F]** Zapier converts USD at payment time [18]; **[R]** USD per-user SaaS pricing is a barrier for price-sensitive SMBs (see BANGLADESH_MARKET_ANALYSIS.md) |

## 13. Opportunities for a new product [R]

1. **"MIS Ops" intake layer (highest value):** branch/department submission portal + email/WhatsApp intake, submission status board ("4 of 5 branches submitted"), automatic reminders, per-source template mapping with AI-suggested column mapping, validation rules (missing dates, duplicates, negative stock, totals mismatch) and a rejection/resubmission loop. No reviewed product does this end-to-end.
2. **Reconciliation + approval gate before distribution:** rule-based cross-checks (e.g., branch sales vs. ERP/POS export vs. bank deposits), variance explanations drafted by AI but **approved by a human**, then distribution (email, WhatsApp, PDF/Excel) with audit trail. Directly addresses governance gaps in BI subscriptions [2].
3. **Pre-built MIS report packs + local connectors:** daily sales, stock, attendance, collections, expenses templates; connectors for Tally, Odoo, ERPNext, Excel/Google Sheets; export to Power BI/Looker Studio rather than competing with them.
4. **Pricing posture:** per-company (or per-branch) flat pricing rather than per-user, matching ERPNext/Domo/Qlik's move away from per-seat [13][24][7] and the price sensitivity of the target segment.
5. **Avoid:** building a general BI/dashboard tool or a general iPaaS — both are commoditized and cheap.

---

## 14. What could not be verified

- Tableau pricing page returned HTTP 403; prices taken from tableau.com pages as indexed by search (consistent across Cloud/Server pages and Capterra).
- Zoho Analytics and Zoho Flow official pages did not expose price amounts in fetched text; only third-party Zoho Analytics prices found.
- Looker Studio Pro official price page not found; $9/user/project/month is third-party. One source claims a 2026 rename to "Data Studio Pro" — unconfirmed.
- Microsoft 365 Copilot pricing page timed out; figures come from microsoft.com pages as indexed by search, with conflicting promo dates.
- Odoo page served CAD prices to our location; USD figures are from search-indexed odoo.com/third parties.
- Julius AI pricing page blocked automated fetch; all Julius prices are third-party and conflicting.
- SAP B1, S/4HANA, NetSuite, Looker, Sisense, Domo, Datarails, Cube: no public list prices.
- Feature claims marked "?" or "not re-verified" in tables (e.g., Metabase subscriptions, Power BI Report Server, Power Automate approvals, NetSuite saved searches) were not checked against current docs on 2026-12-22.
- No independent survey found specifically for non-finance MIS teams or for Bangladesh.

---

## Sources (all accessed 2026-12-22)

1. Microsoft — Power BI pricing. https://www.microsoft.com/en-us/power-platform/products/power-bi/pricing
2. Microsoft Learn — Email subscriptions for reports and dashboards in the Power BI service (updated 2026-11-20). https://learn.microsoft.com/en-us/power-bi/collaborate-share/end-user-subscribe
3–4. Not used (numbers kept so inline citations stay stable).
5. Zoho — Zoho Analytics pricing. https://www.zoho.com/analytics/pricing.html
6. Capterra — Zoho Analytics pricing (third-party). https://www.capterra.com/p/129749/Zoho-Analytics/pricing/ ; Coefficient — Zoho Analytics pricing breakdown. https://coefficient.io/zoho-analytics-pricing
7. Qlik — Qlik Cloud pricing. https://www.qlik.com/us/pricing
8. Google Cloud — Looker pricing. https://cloud.google.com/looker/pricing
9. Google Cloud — Looker Studio: Schedule automatic report delivery. https://docs.cloud.google.com/looker/docs/studio/schedule-automatic-report-delivery
10. Tableau — Pricing (Cloud / Server). https://www.tableau.com/pricing/cloud ; https://www.tableau.com/pricing/server
11. TrustRadius — Looker Studio pricing (third-party). https://www.trustradius.com/products/looker-studio/pricing
12. Tableau Help — Explore metrics / Get alerts with Tableau Pulse. https://help.tableau.com/current/online/en-us/pulse_explore_metrics.htm ; https://help.tableau.com/current/online/en-us/pulse_alerts.htm
13. Domo — Pricing model (consumption). https://www.domo.com/pricing/model
14. Metabase — Pricing. https://www.metabase.com/pricing/
15. Sisense — Pricing. https://www.sisense.com/pricing/
16. Microsoft — Power Automate pricing. https://www.microsoft.com/en-us/power-platform/products/power-automate/pricing
17. Apache Superset — Alerts and Reports documentation. https://superset.apache.org/docs/configuration/alerts-reports/ (content via search snippets of superset.apache.org admin/user docs)
18. Zapier — Pricing. https://zapier.com/pricing
19. Make — Pricing. https://www.make.com/en/pricing
20. n8n — Pricing. https://n8n.io/pricing/
21. Zoho — Zoho Flow pricing. https://www.zoho.com/flow/pricing.html
22. Microsoft Support — Import data from a folder with multiple files (Power Query). https://support.microsoft.com/en-us/office/import-data-from-a-folder-with-multiple-files-power-query-94b8023c-2e66-4f6b-8c78-6a00041c90e4
23. Odoo — Pricing. https://www.odoo.com/pricing
24. Frappe — ERPNext pricing. https://frappe.io/erpnext/pricing
25. UK Digital Marketplace G-Cloud 14 — SAP Business One pricing document (third-party reseller listing). https://assets.applytosupply.digitalmarketplace.service.gov.uk/g-cloud-14/documents/702210/988768215717282-pricing-document-2024-05-02-1847.pdf
26. Tally Solutions Bangladesh — Buy TallyPrime. https://tallysolutions.com/bd/en/buy-tally
27. Rand Group — How much does NetSuite cost (third-party). https://www.randgroup.com/insights/oracle-netsuite/how-much-does-netsuite-cost/ ; TrustRadius — NetSuite pricing. https://www.trustradius.com/products/netsuite-erp/pricing
28. Microsoft — Dynamics 365 Business Central pricing. https://www.microsoft.com/en-us/dynamics-365/products/business-central/pricing
29. Capterra — Odoo pricing (third-party). https://capterra.com/p/135618/Odoo/pricing/
30. AFP — 2025 FP&A Benchmarking Survey Report: Technology & Data. https://financialprofessionals.org/training-resources/resources/survey-research-economic-data/Details/afp-fpa-benchmarking-survey-report-technology
31. Vena Solutions — 2026 FP&A Impact Report (vendor survey). https://www.venasolutions.com/hubfs/The%202026%20FPA%20Impact%20Report/2026%20FP%26A%20Impact%20Report.pdf
32. FP&A Trends — FP&A Trends Survey 2025. https://fpa-trends.com/sites/default/files/docs/FPA-Trends-Survey-2025-OneStream.pdf (45% figure as reported in search results; not read in full)
33. G2 — Microsoft Power BI reviews. https://www.g2.com/products/microsoft-microsoft-power-bi/reviews ; Capterra — Power BI reviews. https://www.capterra.com/p/176586/Power-BI/reviews/
34. Microsoft Tech Community — Agent Mode in Excel is now generally available. https://techcommunity.microsoft.com/blog/ExcelBlog/agent-mode-in-excel-is-now-generally-available-on-excel-for-web/4476092 ; Microsoft Support — Agent Mode in Excel FAQ. https://support.microsoft.com/en-gb/office/frequently-asked-questions-about-agent-mode-in-excel-1cfd906d-40b4-46be-8e2d-65b893e28a02
35. Google — Workspace pricing. https://workspace.google.com/pricing
36. Airtable — Pricing. https://airtable.com/pricing
37. Microsoft — Copilot for business pricing. https://www.microsoft.com/en-us/copilot/pricing/business (via search index; direct fetch timed out) ; Microsoft Tech Community — Lock in current pricing on Microsoft 365 Copilot. https://techcommunity.microsoft.com/t5/microsoft-365-copilot-blog/act-now-lock-in-current-pricing-on-microsoft-365-copilot/ba-p/4502628
38. Panko, R. — Spreadsheet Errors: What We Know. What We Think We Can Do (arXiv 0802.3457). https://arxiv.org/pdf/0802.3457
39. Gartner — Data quality topic page (2020 research, $12.9M). https://www.gartner.com/en/data-analytics/topics/data-quality
40. Datarails — Pricing. https://www.datarails.com/pricing/
41. Cube — Pricing. https://www.cubesoftware.com/pricing ; TrustRadius — Cube reviews/pricing (third-party). https://www.trustradius.com/products/cube-software/reviews
42. Coefficient — Pricing. https://coefficient.io/pricing
43. Rows — Pricing. https://rows.com/pricing
44. Julius AI — Pricing (blocked to fetch). https://julius.ai/pricing ; Coefficient — Julius AI pricing (third-party). https://coefficient.io/julius-ai-pricing
45. Alteryx — Pricing. https://www.alteryx.com/pricing
46. Fiverr — example listing "automated Excel MIS reports using Power Query, Power Pivot and DAX" (illustrative). https://fiverr.com/deepak_analyst_/build-automated-excel-report-using-power-query-power-pivot-and-dax
47. Meta for Developers — Pricing on the WhatsApp Business Platform. https://developers.facebook.com/docs/whatsapp/pricing ; Twilio changelog (2025-06-24). https://www.twilio.com/en-us/changelog/meta-is-updating-whatsapp-pricing-on-july-1--2025
