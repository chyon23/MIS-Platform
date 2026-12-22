# Bangladesh Market Analysis — MIS Automation Platform

**Research date:** 2026-12-22
**Prepared by:** Bangladesh Business Research Agent (desk research only, using web search and page fetches. No vendor was contacted, nothing was signed up for or bought.)
**Scope:** Local MIS practices, the business tools in use, local ERP/BI/HR/POS vendors, constraints (power, internet, data-protection law, VAT/NBR, payments, language), customer segments and gaps for a product that automates MIS reporting (Excel/CSV collection, cleaning, reconciliation, scheduled reports, dashboards, KPI alerts, approvals, AI queries).

## Summary

- **Digital maturity is low and uneven.** Only 2.44% of manufacturing units use computers/IT in production (Economic Census 2024, as reported) [17]. A World Bank report found 46% of firms used computers in 2019–22 [18]. A 2021 World Bank survey of manufacturing firms, as reported in the press, found more than 40% still use handwritten records for business administration [17] *(reviewer correction: this was previously attributed to [18], which does not contain it)*. Large firms and Dhaka-based firms are far ahead of the rest. This means the people who would buy MIS automation are mid-to-large organisations, not the long tail of micro-firms.
- **MIS work is Excel + Power BI + SQL on top of an ERP or Tally.** Bangladeshi MIS job postings ask for advanced Excel (pivots), Power BI, SQL, and ERP knowledge. They also ask for daily, weekly and monthly management reports (Shwapno [11], 10 Minute School [12], an NGO/garment-style circular [13]).
- **The vendor landscape is crowded at the ERP layer** (PrismERP, iBOS, Pridesys, Mysoft Heaven, Infocrat, SkyLark, Odoo partners, Tally partners) **and at the HR/POS layer**. I found **no local product positioned specifically as "MIS reporting automation over existing ERP/Excel sources"**. That is the apparent gap, and it is unverified by primary interviews.
- **Regulation is moving.** The Personal Data Protection Act 2026 (Law 63 of 2026) reportedly replaced the 2025 Ordinance in April 2026 [3][5]. A government statement on the Ordinance (Oct 2025) said there is no blanket data localisation [2], and summaries of the Act say it restricts transfers of some sensitive data, such as NID and biometric data [3]. *Reviewer caveat: the Act's final localisation/transfer wording has not been verified from the official text, and sources on the Ordinance conflict (see SECURITY_AND_GOVERNANCE.md §9.1 and REVIEW_NOTES.md).* Its enforcement provisions are deferred [4][5]. NBR is pushing online VAT returns, and about 50% of VAT filers already file online [7].
- **Price sensitivity is high.** Local HR SaaS sells at roughly BDT 2,500–6,000 per month for SMEs [35][36]. Supershop POS sells for BDT 12,000–65,000 one-time [38]. TallyKhata bookkeeping is free [39]. Any pricing must be denominated in BDT and payable through local rails (bKash/SSLCOMMERZ).

### Evidence labels used in this document

| Label | Meaning |
|---|---|
| **[F] Verified fact** | Stated by a government body, regulator, statistics office or reputable news outlet citing one; source cited |
| **[V] Vendor claim** | The vendor's own marketing, partner listing or reseller page |
| **[I] Independent finding** | Academic paper, NGO/donor study, or third-party analysis |
| **[A] Assumption** | My own inference. It is not evidence |

Note on depth: pages marked "(fetched)" in Sources were read directly. The others were seen through search-result summaries only. Treat the second kind as leads that need confirming.

---

## 1. How MIS work is done in Bangladesh

### 1.1 Evidence from job postings

bdjobs.com search pages could not be fetched: the listing returned HTTP 404 to automated fetch. I used other postings of Bangladeshi employers instead.

| Employer / source | Sector | Duties stated | Tools | Label |
|---|---|---|---|---|
| Shwapno (ACI Logistics), MIS Executive – Risk & Compliance, deadline 13 Mar 2025 [11] | Retail supershop chain | Build and maintain Power BI reports, **automate reporting**, build dashboards, collect and interpret data for risk/compliance monitoring | Power BI, Excel, SQL | [F] posting |
| 10 Minute School, Executive – MIS, Mar 2023 [12] | Ed-tech | Collect data from databases and spreadsheets, maintain reports/dashboards, document processes, segment data for SMS/call campaigns, maintain DB accuracy and security | SQL, Excel, Power BI, BigQuery, Google Data Studio, Metabase; Python/R preferred | [F] posting |
| Muslim Aid, Executive – MIS (circular reproduced on ejobsalert) [13] | NGO (garment-production knowledge listed) | Daily/weekly/monthly management reports. Target-vs-actual, line efficiency, rejection/rework analysis. ERP/database knowledge | Advanced Excel (pivot tables), ERP | [F] posting (aggregator copy, not the original) |
| Garment daily production report practice [14] | RMG | Departments (cutting, sewing, finishing, packing) fill **printed forms**, and a data operator types them into an Excel DPR template early each morning | Excel | [I] practitioner guide |

**What this shows [A]:** The core loop is collect → re-key/merge in Excel → pivot → Power BI/PDF → email/WhatsApp to management. The data-entry and merge steps are the automation target. Power BI is already the dominant "last mile", so a new product should **feed or coexist with Power BI/Excel rather than try to replace them** at first.

### 1.2 Evidence on digital/ERP adoption

| Finding | Source | Label |
|---|---|---|
| 2.44% of 11.19 lakh manufacturing units use computers/IT in production (Economic Census 2024) | Daily Star [17] | [F] (press report of a BBS census; the BBS primary table was not checked) |
| 46% of Bangladeshi firms used computers and 50% had internet access (2019–22), from the World Bank Digital Progress and Trends Report 2023 | Daily Star [18] | [F] secondary |
| >40% of manufacturing firms use handwritten records for business administration (World Bank, "Gearing Up for the Future of Manufacturing in Bangladesh", 2021, FAT survey) | Daily Star [17] (reviewer: not in [18]); WB report text reportedly says "around half" | [F] secondary; 2021 data, manufacturing only |
| 31% of surveyed online MSMEs cite lack of knowledge as a barrier to digital tools (total sample n=1,048 MSMEs, of which 51% online; Ipsos fieldwork June 2021) | DAI country brief [19] | [I] (reviewer-verified from the PDF) |
| Business-sector digital adoption index 0.35/1 | FES SME study [16] | [I] (underlying dataset not confirmed) |
| SMEs in supply chains show low ERP (Tally Prime) adoption and remain on manual systems | BRAC University report [15] | [I] small-sample student/academic study |

---

## 2. MIS automation needs by sector

Duties are taken from sources where cited. "Automation need" is my assessment [A] unless a source is given.

| Sector | Typical MIS reporting work (evidence) | Common systems | Automation need [A] | Human judgment remains |
|---|---|---|---|---|
| **RMG / garments & manufacturing** | Daily production report (cutting→sewing→finishing→packing), target vs actual, line efficiency, DHU/rejection [13][14]. Attendance/overtime is "the foundation of payroll, overtime compliance and every buyer audit" [50] ([V], from an HR vendor) | Garment ERPs (Pridesys, iBOS, Mysoft Heaven, Infocrat, SkyLark, Datatex) [30–34], biometric attendance, Excel | **High**: multi-factory consolidation, OT compliance exceptions, DPR from forms/ERP exports, buyer-audit packs | Interpreting efficiency drops, OT approvals, audit responses |
| **Retail & supershops** | Shwapno MIS builds Power BI dashboards and automates risk/compliance reports [11]. The sector is growing: Shwapno passed 1,000 outlets [48]. Owners said in Jan 2024 there were >1,500 supershops, ~600 of them chain outlets [47] (stale: Shwapno alone had 440 outlets then and 1,001 by Aug 2026) | POS (local packages) [38], ERP, EFD/SDC for VAT [8][10] | **High** for chains: outlet-wise sales/stock reconciliation, shrinkage, POS↔EFD↔ERP reconciliation | Pricing/assortment decisions |
| **E-commerce / F-commerce** | Most F-commerce transactions are cash-on-delivery and unrecorded [46]. Estimates of Facebook sellers range from 200k–250k active to ~500k pages (e-CAB, via BSS) [46] | Facebook, courier portals, Excel/Google Sheets [A] | **Medium**: COD reconciliation (courier remittance vs orders), returns. Willingness to pay is likely low for small sellers [A] | Fraud/return disputes |
| **Distribution & supply chain (FMCG, pharma)** | No Bangladesh-specific source found. In comparable markets (India), pharma rep daily call reports still run on paper/Excel [I, non-BD] | SFA/DMS apps, Tally/ERP, Excel | **High** [A]: distributor stock/secondary sales consolidation, collections vs invoices | Territory/credit decisions |
| **Software companies** | 10 Minute School's MIS role spans SQL/BI and data quality [12] | Cloud DBs, BI tools (Metabase, Data Studio) | **Low–Medium**: they can build their own | — |
| **NGOs (donor reporting)** | NGOAB regulates foreign-funded NGOs. Its online system covers project proposals, fund release, audit report submission and compliance monitoring [42]. A Dec 2025 ordinance, enacted by Parliament in April 2026 (per ICNL [42]), lets NGOs receiving ≤ Tk 50 lakh/year in foreign donations start projects without prior approval, subject to notification and reporting [42]. FD-6 project templates and audit/activity reports are required [43] | Excel, Odoo (Friendship Bangladesh used an Odoo partner for HR/performance [27]), donor portals | **High**: one dataset → many donor formats, indicator tracking, branch consolidation | Narrative reporting, compliance sign-off |
| **Educational institutions** | No good source found on private institutions. BANBEIS search returned nothing | School/university MS, Excel | **Medium** [A]: fee collection reconciliation (bKash/bank), attendance, results | Academic decisions |
| **Healthcare** | Public sector: DGHS has used DHIS2 since 2009, nationally by 2011 [44][45]. Remaining problems are missing, inconsistent and incomplete data, DGHS/DGFP duplication, and weak private-sector data [45] | DHIS2 (public), hospital MS (private) | **Medium**: private hospital/diagnostic MIS (revenue by department, collections). The public sector is already served by DHIS2 | Clinical data governance |
| **SMEs (general)** | Low computer use, handwritten records [17][18]. Free mobile ledgers (TallyKhata) for shops [39]. Tally for accounting [25] | TallyKhata, Tally, Excel | **Low willingness to pay**. Need is high but budget is low [A] | — |

---

## 3. Commonly used business tools

| Tool / category | Evidence of local use | Pricing (public?) | Label |
|---|---|---|---|
| **TallyPrime** (Tally Solutions, India) | Has a dedicated Bangladesh site in Bangla and English, with a local Gold partner network (e.g. Accept Software Solutions, Farmgate) [25][26]. Accept advertises a "complete VAT module customized in Tally" [26] | Official BD site: "starts at USD 405" [25]. Reseller prices vary widely and conflict | [V] |
| **Odoo** | Many Bangladesh partners on odoo.com (Metamorphosis Ltd, Brain Station 23, Xsellence Bangladesh, Ogroni Informatix) [27][28] | Odoo licence public globally. Partner implementation: not public | [V] |
| **Local ERPs** | PrismERP, iBOS, Pridesys, Mysoft Heaven (Sheba ERP), Infocrat, SkyLark [29–34] | Mostly not public (see §4) | [V] |
| **SAP / Oracle** | Used by large groups and MNCs [A]. No local partner source was checked in this pass | Not checked | — |
| **HR/payroll SaaS** | PiHR, HRMS BD, Accord HRM, Jibika Plexus [35–37] | See §4 | [V] |
| **POS for supershops** | Many local packages sold on bdstall/bikroy [38] | BDT 12,000–65,000 listing prices [38] | [V] marketplace listings |
| **Mobile ledger** | TallyKhata (Progoti Systems): free bookkeeping app in Bangla, works offline [39] | Free [39] | [V] |
| **bKash / Nagad / SSLCOMMERZ** | Mobile money and the main payment aggregator. Their transaction exports are an MIS data source [A] | See §5.5 | — |
| **Power BI / Excel / SQL** | Required in MIS postings [11][12][13] | Microsoft list prices (global) | [F] postings |
| **DHIS2** | National public-health MIS [44] | Open source | [F] |

---

## 4. Local ERP, reporting, BI, HR and POS providers

Pricing is shown only where a public figure was found. Otherwise it says "not public".

| Provider | Offering | Target customers | Pricing | Website | Label |
|---|---|---|---|---|---|
| **PrismERP** (Tech Cloud Ltd) | Multi-industry ERP. Claims "65+ types of industries". RMG vertical | SME to enterprise | Software Advice lists "from $5,000 one-time". Capterra: contact vendor [29] | https://prismerp.net | [V] |
| **iBOS** | Enterprise ERP with an RMG module (merchandising, inventory) | RMG groups | Not public | https://ibos.io | [V] |
| **Pridesys IT** | Garments ERP (merchandising→production→export docs) | RMG/textile | Not public | https://clutch.co/profile/pridesys-it | [V] |
| **Mysoft Heaven (Sheba ERP)** | Garment/textile ERP, HRM. Cloud or on-prem | RMG, SMEs | Not public. Publishes SEO "price guides" without firm prices | https://mysoftheaven.com | [V] |
| **Infocrat Solutions** (est. 2007) | Textile and garments ERP | RMG/textile | Not public | https://clutch.co/profile/infocrat-solutions | [V] (self-reported Clutch) |
| **SkyLark Soft** | Garment production tracking / ERP, with Excel/PDF exportable MIS reports | RMG | Not public | https://www.skylarksoft.com | [V] |
| **Metamorphosis Ltd** | Odoo partner (Mirpur, Dhaka). References in retail, POS, VAT accounting, NGO (Friendship), manufacturing | SME–mid | Not public | https://odoo.com/partners/metamorphosis-ltd-1132898 | [V] |
| **Brain Station 23, Xsellence Bangladesh, Ogroni Informatix** | Odoo implementation partners | SME–mid | Not public | https://www.odoo.com/uk_UA/partners/country/bangladesh-19 | [V] |
| **Accept Software Solutions; SA Prime Solutions** | Tally Gold partners, Tally VAT customisation | SMEs | Tally from USD 405 (official) [25] | https://tallysolutions.com/bd/en/partners/accept-software-solutions | [V] |
| **PiHR** | HR & payroll SaaS | SMEs | ~BDT 2,500 (Tiny) / 4,000 (Small) / 6,000 (Mid) per month. Large: custom (third-party listing, conflicts with USD figures elsewhere) [35] | https://softwarefinder.com/hr/pihr | [V] third-party listing |
| **HRMS BD** | HR & payroll | SMEs | BDT 3,000/month up to 30 employees, BDT 5,000/month up to 60 (listing) [36] | https://slashdot.org/software/p/HRMS-BD/ | [V] |
| **Accord HRM, Jibika Plexus** | HRIS/payroll | SME–mid | Accord ~BDT 80–100/employee/month (blog claim). Jibika from ~BDT 5,000/month (third-party table) [37] | https://shomvob.com/blog/hr-and-payroll-software | [V] unverified |
| **Supershop POS packages** (various sellers) | POS + inventory, barcode, stock alerts | Small/mid shops | BDT 12,000–15,000 software-only. BDT 48,000–65,000 with hardware [38] | https://www.bdstall.com/details/pos-software-for-super-shop-40283/ | [V] |
| **TallyKhata** (Progoti Systems) | Mobile ledger, QR payments, credit scoring | Micro shops | Free. Claims ~1M MAU (unverified) [39] | https://www.tallykhata.com | [V] |
| **Power BI / BI consulting** | Directory listings (Techbehemoths lists 15 Dhaka "BI & Big Data" firms, e.g. Zylo Lab, Ontik). Many freelancers on Upwork/Fiverr [52] | Any | Not public | https://techbehemoths.com/companies/bi-big-data-consulting/dhaka | [V] directory. **No established Power BI consultancy was confirmed** |

Not verified in this pass: DataSoft, Southtech, Logic Software (Platform ERP). They appeared only in SEO "top 10" pages, so their offerings and customers are unconfirmed.

---

## 5. Constraints

### 5.1 Power reliability

| Evidence | Source | Label |
|---|---|---|
| May 2025: sharp rise in load-shedding around Ashulia/DEPZ after a gas cut to a captive plant. A factory reported 5–6 outages a day of 1–2 h each | bdnews24 [21] | [F] press |
| Aug 2026: Gopalganj BSCIC industrial estate lost ~5 h of an 11-h day, and production fell nearly by half | Dhaka Tribune [22] | [F] press |
| Power outages are hurting SMEs | Financial Express [23] | [F] press |
| Utilities have disputed some figures | (via [21]–[23] reporting) | — |

**Implication [A]:** Branch and factory data uploads will be late or partial. The product needs offline-tolerant ingestion: queued uploads, email/WhatsApp file intake, and "late data" flags on dashboards rather than silent zeros.

### 5.2 Internet

| Metric | Value | Source | Label |
|---|---|---|---|
| Internet subscriptions, Sep 2026 | 137.81 million (122.26M mobile, 15.55M ISP/PSTN); Oct 2026: 139.95M | BTRC via press [53] (reviewer: [20] gives June only) | [F] |
| Mid-2026 split | 135.94M total: ~120.84M mobile internet, ~15.10M fixed (June 2026) | BTRC via press [20] | [F] |

**Implication [A]:** Connectivity is mostly mobile. Fixed broadband (~15M) is concentrated in organisations and cities. A web app is viable for HQ users. Branch and field staff need lightweight mobile and low-bandwidth uploads.

### 5.3 Data protection and localisation (status as of late 2026)

| Item | Finding | Source | Label |
|---|---|---|---|
| Ordinance | The Personal Data Protection Ordinance 2025 was approved by the Advisory Council on 9 Oct 2025 [6] and is described as effective 6 Nov 2025 [4][5]. An amendment ordinance followed on 5 Feb 2026 [4] | [4][5][6] | [F]/[I] |
| Act | Parliament repealed the ordinance and passed the **Personal Data Protection Act, 2026 (Law 63 of 2026)** in April 2026. One guide gives 9 April 2026 [5]; a law database gives "adopted 10 April 2026" (see SECURITY_AND_GOVERNANCE.md [18]). Both [5] and that database say it is **deemed in force from 6 Nov 2025** (the Ordinance date). Omnistra's "reported" in-force date of 15 April 2026 [4] conflicts with this and is likely wrong (reviewer note) | [3][4][5] | [I]. **The official gazette text was not obtained** |
| Deferred provisions | Sections 23 (data officers) and 31–35 (complaints, administrative penalties) are deferred pending notification [5]. Enforcement is "reported" to start around May 2027 [4] | [4][5] | [I] |
| Localisation | Per a government statement on the Ordinance (25 Oct 2025, before gazettal), the PDPO has **no mandatory blanket localisation** and takes a "cloud-first" approach. A narrow "restricted" category (NID, biometric, voter rolls, DOB, core banking identifiers) has transfer conditions. 18-month transition [2]. **Conflicting sources:** Omnistra [4] says the gazetted Nov 2025 version required a synchronised in-country copy of cloud data, later narrowed by the Feb 2026 amendment to restricted data and CII; a law-firm note (SECURITY [20]) says confidential and restricted data had to be stored in Bangladesh. **The Act's final wording is unverified** | Financial Express [2]; Omnistra [4] | [F] press citing govt (Ordinance stage only); Act wording Unverified |
| Transfers under the Act | Notification is needed for large cross-border transfers of sensitive data. Large-scale transfers of NID/passport/TIN, biometric, genetic and criminal-record data are restricted [3] | Securiti [3] | [I] |
| Penalties | Up to Tk 25 lakh for negligence or for failing data-subject rights. Up to Tk 50 lakh for significant data fiduciaries [3] | [3] | [I] |
| Criticism | Concerns about executive powers and regulator independence [51] | TBS [51] | [I] opinion |
| Financial sector | Bangladesh Bank Guidelines on Cloud Computing (Mar 2023) apply to banks, NBFIs, MFS and PSPs [24]. "Private cloud is favoured for core data" is **Unverified**: [24] says the guideline does not prescribe a deployment model (reviewer check) | [24] | [F] for scope; preference Unverified. Circular text not read |

**Implications [A]:** HR/payroll data (NID numbers, biometric attendance templates) is the riskiest data an MIS platform would touch. Design to **avoid ingesting NID/biometric fields**, or to mask them at ingestion. Offer a Bangladesh-hosted or on-prem option for banks, MFS and buyers who are cautious. Get local legal review before launch.

### 5.4 VAT / NBR reporting

| Item | Finding | Source | Label |
|---|---|---|---|
| Online VAT returns | ~0.8M businesses file VAT returns and <0.4M file online (~50%). NBR is drafting a gazette (Sep 2026) to make online filing mandatory for 11 sectors (e.g. cigarettes, mobile phones, medicine, cement, banks, insurance, NBFIs, MFS) | Financial Express, 21 Sep 2026 [7] | [F] (not yet in force at article date) |
| EFD/SDC | Mandatory for listed retail/hospitality business types above the turnover threshold. Only ~18,000 businesses brought under EFD by Dec 2023, against a 3.5 lakh five-year target [8] (reviewer correction of "fewer than 20,000 machines by 2024"). Mandatory at highway hotels/restaurants from 2025 | [8][9][10] | [F] press |
| E-invoicing | One 2026 country profile says Bangladesh is not a CTC/clearance e-invoicing country | vatupdate booklet (403 on fetch; search summary only) | [I] unverified |

**Implication [A]:** A **VAT-reconciliation report** (POS/ERP sales vs EFD/SDC vs VAT return/Mushak forms) is a concrete, compliance-driven pain point for retail chains and manufacturers. The exact Mushak form mapping was not researched here and needs a tax adviser.

### 5.5 Local payments for SaaS

| Rail | Indicative cost | Source | Label |
|---|---|---|---|
| SSLCOMMERZ (aggregator) | 1.4% (university fee page). A third party says 2.5% per transaction and a BDT 25,500 setup fee. Figures conflict | [40] | [V]/[I] |
| bKash direct | 1.15% (university page). 1.5–2% per a payments blog. A direct merchant account needs Bangladesh Bank approval | [40][41] | [I] |
| Bank transfer / cheque / invoice | Common for B2B [A] | — | [A] |

**Implication [A]:** Bill in BDT, accept bank transfer and invoice for mid and enterprise customers, and use SSLCOMMERZ/bKash for SME self-serve. Foreign-currency card billing (a USD SaaS) is a known friction point. Not quantified here.

### 5.6 Willingness to pay and deployment preference

| Evidence | Source | Label |
|---|---|---|
| SME HR SaaS price points cluster at BDT 2,500–6,000/month [35][36] | [35][36] | [V] |
| POS is sold largely as one-time licences, BDT 12k–65k [38]. Tally is a one-time licence from USD 405 [25] | [25][38] | [V] |
| Local ERPs advertise both cloud and on-prem deployment (Mysoft Heaven) [32] | [32] | [V] |
| Free tools dominate micro-retail (TallyKhata) [39] | [39] | [V] |

**Assumption [A]:** Mid and large firms, especially RMG groups, prefer one-time licence plus AMC or on-prem, because of power and internet risk and data-control concerns. SMEs accept low monthly SaaS. No survey confirming this was found. **It needs primary validation through interviews.**

### 5.7 Bangla language

- [V] Tally's Bangladesh site and TallyKhata both market in Bangla [25][39], which suggests vendors see Bangla UI as necessary for SME and operator users.
- [A] MIS executives and management work in English (all postings above are in English). Branch and factory data-entry staff are likely to need a Bangla UI and Bangla number/date formats. AI natural-language queries should accept Bangla and "Banglish". Not verified.

---

## 6. Potential customer segments (ranked)

Ranking is my assessment [A], based on the evidence above.

| Rank | Segment | Why (evidence) | Risks |
|---|---|---|---|
| **1** | **Mid-to-large RMG / manufacturing groups (multi-factory)** | The largest formal sector with an established MIS function. DPR is manual, paper→Excel [13][14]. Attendance/OT compliance is buyer-audited [50]. Garment ERPs exist, but consolidation across factories and ERPs and exception alerts remain [A] | Crowded garment-ERP vendor field [30–34]. Expect on-prem/AMC demands. Sensitive worker data under PDPA [3] |
| **2** | **Retail supershop chains and multi-branch retail** | Fast outlet growth (Shwapno >1,000 outlets [48], ~1,500+ supershops [47]). Shwapno already hires MIS staff to automate Power BI reporting [11]. POS↔ERP↔EFD/VAT reconciliation is a compliance driver [7][8] | A small number of chains. Large chains may build in-house |
| **3** | **FMCG and pharma distributors / multi-depot trading** | Branch/depot consolidation and collections reconciliation fit the "5 branches, 5 Excel formats" pattern [A]. Many likely use Tally [15][25] | **No Bangladesh-specific evidence found.** Needs primary research |
| 4 | NGOs with multiple donors | Many-format donor reporting, NGOAB compliance [42][43] | Grant-funded budgets. Procurement cycles |
| 5 | Private hospitals/diagnostics, private universities | Collections and department revenue MIS [A] | Little evidence gathered |
| 6 | E-commerce / F-commerce | COD reconciliation pain [46] | Very low willingness to pay among small sellers [A] |
| 7 | Micro-SMEs | Big population but low computer use [17][18], free alternatives [39] | Low willingness to pay |

## 7. Potential market gaps

| Gap | Evidence basis | Confidence |
|---|---|---|
| **ERP-agnostic MIS consolidation layer**: ingest Excel/CSV/ERP exports from many branches, validate, reconcile, schedule reports. No local vendor found positioned this way. Local vendors sell full ERPs or freelance Power BI | §4 vendor scan [29–37][52] | Medium (desk scan only) |
| **Garment DPR and OT-compliance automation** layered over existing garment ERPs and attendance devices | [13][14][50] | Medium |
| **VAT reconciliation** (POS/ERP vs EFD/SDC vs online return) as online filing becomes mandatory for more sectors | [7][8] | Medium. Form-level detail unverified |
| **Bangla-first operator data entry + English management dashboards** | [25][39] + assumption | Low–Medium |
| **Offline/late-data-tolerant ingestion** for power and internet disruption | [20][21][22] | Medium |
| **PDPA-aware design** (masking NID/biometric fields, local hosting option) as a selling point once enforcement starts (~2027) | [2][3][4][5] | Medium |
| **Productised Power BI/MIS service for mid-market** (templates + managed service) instead of ad-hoc freelancers | [52] | Low |

## 8. What could not be verified

- bdjobs.com listings (fetch blocked/404). The job evidence comes from other channels.
- Any **market size** for MIS/BI software or services in Bangladesh. None found, and none is stated here.
- The official gazette text of the PDP Act 2026, its exact passage date, and the enforcement start date.
- The current NBR gazetted EFD/SDC sector list, the threshold, and the Mushak form mapping. Whether the online-return gazette (Sep 2026 draft) is now in force.
- Bangladesh-specific pharma/FMCG distribution MIS practices and SFA vendors.
- Education MIS (BANBEIS) and private-institution practices.
- Offerings and customers of DataSoft, Southtech and Logic Software (Platform ERP).
- Official SSLCOMMERZ/bKash merchant fee schedules (only conflicting third-party figures).
- Willingness to pay, and the on-prem vs cloud preference, for mid/large firms (assumption only).

---

## Sources

All accessed 2026-12-22. "(fetched)" means the page was read directly. All others were seen through search-result summaries.

1. The Daily Star — "Bangladesh's Personal Data Protection Ordinance 2025: key takeaways" — https://www.thedailystar.net/tech-startup/news/bangladeshs-personal-data-protection-ordinance-2025-key-takeaways-4015401
2. The Financial Express — "No mandatory data localisation in final PDPO" (25 Oct 2025) — https://thefinancialexpress.com.bd/national/no-mandatory-data-localisation-in-final-pdpo (fetched)
3. Securiti — "An Overview of Bangladesh's Personal Data Protection Act, 2026" (29 Jun 2026) — https://securiti.ai/bangladesh-personal-data-protection-act-overview/ (fetched)
4. Omnistra — "Is Bangladesh's Data Protection Law Already in Force?" (16 Aug 2026) — https://www.omnistra.io/blog/bangladesh-data-protection-law-in-force (fetched)
5. BD Advocacy — "Personal Data Protection Act 2026: Compliance Guide (Bangladesh)" — https://bdadvocacy.com/guides/personal-data-protection-act-2026-compliance-bangladesh/
6. Dhaka Tribune — "Government approves Personal Data Protection Ordinance, 2025" — https://www.dhakatribune.com/bangladesh/393590/bangladesh-government-approves-personal-data
7. The Financial Express — "Online VAT return submission mandatory for more businesses" (21 Sep 2026) — https://thefinancialexpress.com.bd/trade/online-vat-return-submission-mandatory-for-more-businesses (fetched)
8. The Business Standard — "Installation of electronic fiscal devices at snail's pace" — https://www.tbsnews.net/node/754662
9. UNB — "Electronic VAT machines made mandatory at highway restaurants" — https://unb.com.bd/category/Business/electronic-vat-machines-made-mandatory-at-highway-restaurants-to-halt-cheating-nbr/154567
10. Dhaka Tribune — "VAT collection through EFDs can boost govt revenue" — https://www.dhakatribune.com/bangladesh/government-affairs/346356/vat-collection-through-efds-can-boost-govt-revenue
11. East West University CCC — "MIS Executive, Risk & Compliance — Shwapno" — https://ewubd.edu/ccc-notice-details/mis-executive-risk-compliance-shwapno (fetched)
12. The Financial Express — "10 Minute School is looking for an Executive in MIS" (22 Mar 2023) — https://thefinancialexpress.com.bd/jobs-and-opportunities/10-minute-school-is-looking-for-an-executive-in-mis (fetched)
13. ejobsalert — "Executive – Management Information System (MIS), Muslim Aid" — https://ejobsalert.com/job/4126/executive-management-information-system-mis-job-circular
14. Online Clothing Study — "Tips to Make Daily Production Report Quickly" — https://onlineclothingstudy.com/tips-to-make-daily-production-report/
15. BRAC University DSpace — Tally Prime / ERP adoption among SMEs — https://dspace.bracu.ac.bd/items/78952c3a-2a01-4ac3-bcd9-70bdb9692963
16. Friedrich-Ebert-Stiftung Bangladesh — SME digitalisation study — https://library.fes.de/pdf-files/bueros/bangladesch/20011.pdf
17. The Daily Star — "Less than 3% of manufacturing units use computers" — https://tds-images.thedailystar.net/business/economy/news/less-3-manufacturing-units-use-computers-4180671
18. The Daily Star — World Bank digital adoption reporting — https://www.thedailystar.net/node/3593861
19. DAI — "Bangladesh Country Brief" (MSME digital survey) — https://www.dai.com/uploads/bangladesh-country-brief.pdf
20. The Financial Express — "Internet subscriber growth outpaces mobile connections in H1" — https://thefinancialexpress.com.bd/trade/internet-subscriber-growth-outpaces-mobile-connections-in-h1
21. bdnews24 — load-shedding in Ashulia/DEPZ (May 2025) — https://bdnews24.com/bangladesh/9efb8a492483
22. Dhaka Tribune — "Load shedding halves production at Gopalganj BSCIC" (Aug 2026) — https://www.dhakatribune.com/bangladesh/nation/417462/load-shedding-halves-production-at-gopalganj-bscic
23. The Financial Express — "Power outages bite into SMEs" — https://thefinancialexpress.com.bd/stock/power-outages-bite-into-smes-deepening-economic-strain
24. The Financial Express — "Central bank issues cloud computing guideline for financial sector" — https://thefinancialexpress.com.bd/trade/central-bank-issues-cloud-computing-guideline-for-financial-sector
25. Tally Solutions Bangladesh — Buy TallyPrime — https://tallysolutions.com/bd/buy-tally
26. Tally Solutions Bangladesh — Partner: Accept Software Solutions — https://tallysolutions.com/bd/en/partners/accept-software-solutions
27. Odoo — Partner: Metamorphosis Ltd — https://odoo.com/partners/metamorphosis-ltd-1132898
28. Odoo — Partners in Bangladesh — https://www.odoo.com/uk_UA/partners/country/bangladesh-19
29. PrismERP — https://prismerp.net/ ; Software Advice PrismERP profile — https://www.softwareadvice.com/erp/prismerp-profile
30. iBOS — "iBOS Enterprise ERP solution for RMG" — https://ibos.io/ibos-enterprise-erp-solution-for-rmg/
31. Clutch — Pridesys IT — https://clutch.co/profile/pridesys-it
32. Mysoft Heaven — "Garments manufacturing ERP Bangladesh" — https://mysoftheaven.com/pages/garments-manufacturing-erp-bangladesh
33. Clutch — Infocrat Solutions — https://clutch.co/profile/infocrat-solutions
34. SkyLark Soft — "Best Garment ERP Software in Bangladesh" — https://www.skylarksoft.com/best-garments-erp-software-in-bangladesh-gormg-erp-2/
35. SoftwareFinder — PiHR — https://softwarefinder.com/hr/pihr
36. Slashdot — HRMS BD — https://slashdot.org/software/p/HRMS-BD/
37. Shomvob — "HR and payroll software" — https://shomvob.com/blog/hr-and-payroll-software
38. BDStall — "POS Software for Super Shop" — https://www.bdstall.com/details/pos-software-for-super-shop-40283/
39. TallyKhata — https://www.tallykhata.com/en/home-eng/
40. TransFi — "SSLCOMMERZ alternatives for cross-border payments" — https://www.transfi.com/blog/sslcommerz-alternatives-for-cross-border-payments ; BUBT payment page — https://payment.bubt.edu.bd/
41. PhotonPay — "Payment methods in Bangladesh" — https://www.photonpay.com/hk/blog/article/payment-methods-in-Bangladesh
42. The Financial Express — "Govt launches online platform to digitise NGO services" — https://thefinancialexpress.com.bd/trade/govt-launches-online-platform-to-digitise-ngo-services ; ICNL Civic Freedom Monitor: Bangladesh — https://www.icnl.org/resources/civic-freedom-monitor/bangladesh
43. JICA — NGO Japan Desk: Bangladesh — https://www.jica.go.jp/activities/schemes/partner/ngo_support/japandesk/jd_bangladesh_e.html
44. DHIS2 — "Expanding routine data use in Bangladesh" — https://dhis2.org/expanding-routine-data-use-bangladesh/
45. PubMed Central — Bangladesh DHIS2 study — https://pmc.ncbi.nlm.nih.gov/articles/PMC7249629
46. BSS News — F-commerce / e-CAB — https://www.bssnews.net/business/369329 ; DHL — "Guide to F-commerce in Bangladesh" — https://www.dhl.com/discover/en-bd/e-commerce-advice/e-commerce-trends/guide-to-f-commerce-in-bangladesh
47. Prothom Alo — "Super shops see super business growth" — https://en.prothomalo.com/business/local/jre1tcn64r
48. The Business Standard — "Shwapno crosses 1,000-outlet mark nationwide" — https://www.tbsnews.net/economy/corporates/shwapno-crosses-1000-outlet-mark-nationwide-1510641
49. The Daily Star — "Superstore scene heats up as newcomers join the race" — https://online-d11.thedailystar.net/business/news/superstore-scene-heats-newcomers-join-the-race-4175166
50. MiHCM — "Attendance, shift & overtime management in Bangladesh garment factories" — https://mihcm.com/resources/articles/attendance-shift-overtime-management-bangladesh-garment-factories
51. The Business Standard — "Personal Data Protection Ordinance: A law that protects you from everyone except the state" — https://www.tbsnews.net/node/1416106
52. Techbehemoths — BI & Big Data consulting, Dhaka — https://techbehemoths.com/companies/bi-big-data-consulting/dhaka ; Upwork — Power BI specialists, Dhaka — https://www.upwork.com/hire/microsoft-power-bi-freelancers/bd/dhaka/
53. The Financial Express — "Internet subscribers surge by 2.14 million in October" (4 Dec 2026) — https://thefinancialexpress.com.bd/trade/internet-subscribers-surge-by-214-million-in-october (fetched by reviewer)
