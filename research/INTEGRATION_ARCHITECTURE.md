# Integrating with a customer's ERP and servers without full access

Research date: 2026-12-27. Question: when each customer has its own servers, database, ERP and security policy, and will
not give us full access, how does MIS Platform collect Sales, HR, Inventory and Finance data securely?
Evidence labels as in the rest of `research/`: **[F]** fact from an official or primary source · **[V]** vendor claim ·
**[R]** our recommendation or inference. Numbers in brackets point to the sources at the end.
Nothing in the code has been changed for this report.

---

## 1. The answer in short

The enterprise pattern is **"the customer's side sends, we never reach in"**:

- A small **agent (connector) runs inside the customer's network**, on a machine they own and control.
- It reads only what the customer allowed, through a **read-only technical user** on their ERP API or database.
- It makes **outbound HTTPS calls only**, so no inbound firewall port is opened and we never hold their ERP password.
- It sends **only the agreed report data** (often already summarised per day and branch) to MIS.

Microsoft's Power BI gateway [1], SAP's own Cloud Connector [2], Azure Data Factory's self-hosted runtime [5] and
Fivetran's Hybrid Deployment [4] all work this way. **[R] Our Tally agent already does**: it reads Tally on the
local PC, pushes CSV over HTTPS with an upload-only key, and queues files while offline. The recommendation is to
generalise that agent rather than build anything new from scratch.

---

## 2. Ways to get the data, best first

| # | Method | How it works | Access the customer gives | Effort for us | When to use |
|---|---|---|---|---|---|
| A | **Agent + ERP API** | Agent inside the network calls the ERP's API (SAP OData, SAP Business One Service Layer, Tally XML) and pushes the result to MIS | A technical API user limited to the read services we need | Medium, once per ERP type | The ERP has an API (most modern ones) |
| B | **Agent + read-only database views** | The customer's DBA creates views with only the needed columns and a login that may only SELECT those views; the agent runs fixed queries | One read-only login on a few views | Low per customer, once per DB type | Home-grown or older systems with no usable API |
| C | **Scheduled export file** | The ERP itself exports a report (Excel/CSV) to a folder, email or SFTP every day; the agent or email intake picks it up | None to their systems | Lowest | Fastest pilot; IT that will not install anything |
| D | **Full on-premise MIS** | The whole MIS stack runs in the customer's data centre | None outside their network | Higher support cost | Banks, groups with "no data leaves the building" rules |
| E | **RPA (screen bot)** | A bot clicks through ERP screens | A user account for the bot | High, fragile | Last resort only |

**[R]** Method C already works today (file upload, email intake). A is proven for Tally. B and generic API calls (A for
other ERPs) are the gap.

---

## 3. The ten questions

1. **Data without direct server access?** The customer runs our agent (A/B) or their ERP's scheduled export (C). We
   never log in to their server; their side sends to us.
2. **How ERP API integration works.** The ERP exposes web services; the customer creates a technical user and grants it
   only specific services. In SAP S/4HANA this is a *communication arrangement* with a *communication user*; the user's
   rights come from the scenario that is activated [3]. Standard scenarios may bundle more than read (the billing
   document scenario includes read, cancel and get-PDF [3]), so **[R]** ask the customer's SAP team for a custom
   scenario or CDS views that are read-only.
3. **No API?** Read-only database views (B), scheduled export files (C), and only as a last resort RPA (E).
4. **A lightweight agent on their server?** Yes, and it is standard practice [1][2][4][5]. Ours needs only Python
   (no other packages), so it can run on an existing Windows server or a small VM in their network.
5. **How the agent collects and sends.** On a schedule it runs fixed, reviewed queries or API calls, turns the result
   into the report's columns, and pushes it with an upload-only key over HTTPS. If the internet is down, the file waits
   in an outbox and goes with the next run (already built for Tally).
6. **Read-only database access.** A dedicated login in a role that has SELECT on named views only (not the broad
   "read everything" roles). In SQL Server, a custom role with SELECT on the reporting views rather than
   `db_datareader` [6]; in PostgreSQL, a read-only group role plus `ALTER DEFAULT PRIVILEGES` for new objects [7]. Views
   also hide columns such as salary or personal IDs.
7. **Process locally instead of in our cloud?** Yes, two ways: the agent sends daily totals only (raw lines stay
   inside), or the whole MIS runs on-premise (D). Fivetran's hybrid model is the same idea: processing inside the
   customer's network, only status metadata to the vendor [4].
8. **Cloud, on-premise or hybrid?** See section 5. **[R]** Hybrid (our cloud + their agent) for most customers;
   on-premise for the few whose policy forbids any data leaving.
9. **Keeping customers apart.** Today: every row carries its company and the database refuses other companies' rows
   (row-level security), files are stored per company, keys are per company and branch and stored only as hashes.
   ERP passwords stay on the customer's agent, never with us. **[R]** For a large customer, a separate database or a
   dedicated deployment.
10. **Sync, security, authentication, access.** Daily batches per business date; a re-sent day becomes a new version
    (nothing is overwritten); HTTPS only; one key per agent, upload-only, scoped to named reports, revocable at any
    time; every upload in the audit log; on our side, role-based users with two-step sign-in for admins and approvers.

---

## 4. Worked example: a company on SAP

Goal: Sales, Inventory, HR and Finance figures every morning, without access to SAP or the servers.

```mermaid
sequenceDiagram
    participant IT as Customer IT / SAP team
    participant SAP as SAP (inside network)
    participant AG as MIS agent (customer VM)
    participant MIS as MIS Platform (cloud)
    IT->>SAP: 1. Technical user + read-only services (OData / CDS views)
    IT->>MIS: 2. MIS admin creates an upload-only key per agent
    IT->>AG: 3. Install agent; SAP user and MIS key stay in its local config
    AG->>SAP: 4. Nightly: read yesterday's sales, stock, headcount, GL totals
    AG->>AG: 5. Map to report columns; optionally sum per branch/department
    AG->>MIS: 6. HTTPS push (outbound only); offline -> outbox, retry
    MIS->>MIS: 7. Same checks, versions, KPIs, approval as any file
    MIS-->>IT: 8. Status board shows each agent's last upload
```

Step by step:

1. **Agree the data list** with the customer: e.g. billing documents (sales), material stock, headcount per
   department, GL account balances. HR as **totals only** (our headcount model already stores no names or IDs).
2. **Their SAP team gives read access, not us.** S/4HANA: a communication user with only read services or custom
   CDS views exposed as APIs [3]. SAP Business One: a Service Layer user (REST/OData v4) [8]. Older ECC: an RFC user
   limited to specific read functions, or database views.
   **Do not use the ODP-RFC extraction API:** SAP Note 3255746 bars third-party tools from it, and reports say a 2026
   security patch blocks those calls; the advised route is OData [9]. (Vendor sources; confirm the note itself.)
3. **They install our agent** on a VM inside their network. Only outbound HTTPS to our address is needed; no inbound
   rule. If their policy requires it, they can limit outbound traffic to our host only.
4. **Credentials stay with them.** The SAP user's password lives in the agent's local config on their VM (encrypted
   with Windows DPAPI is the common practice [5]); MIS only ever sees the agent's upload key.
5. **Nightly run:** agent reads yesterday, maps to our report columns, pushes. Same checks, KPIs, reports and approval
   as any branch file.
6. **They stay in control:** they can switch off the agent, revoke our key, or tighten the SAP user at any time.

Typical time: the agent and our report types are reusable; per customer it is mostly their SAP team's
authorisation work (days to weeks in large companies). **[R]** Start the pilot on method C (their scheduled SAP export
to email) while their IT approves the agent.

---

## 5. Cloud, on-premise or hybrid

| | Cloud (SaaS, ours) | **Hybrid (our cloud + their agent)** | On-premise (all at the customer) |
|---|---|---|---|
| Where data is processed | Our server | Raw data read inside their network; agreed report data in our cloud | Their server |
| What they must allow | Upload of report files | One agent, outbound HTTPS | A server for the whole stack |
| Our cost to run and support | Lowest | Low | Highest (updates, backups, support per site) |
| Fits | SMEs, Excel/WhatsApp users | **Most mid-size and large companies** | Banks, strict groups |
| Our readiness | Built | Built for Tally; generic agent is the gap | Docker deployment package exists; no on-site update process yet |

**[R]** Default to hybrid. Offer on-premise only when a customer's policy demands it and pays for the support.

---

## 6. Fit with our current architecture

| Need | Today | Gap |
|---|---|---|
| Push-only connector, no inbound access | Tally agent: stdlib Python, outbound HTTPS, outbox | Only knows Tally |
| Scoped machine credentials | Upload-only API keys, per branch and listed reports, hashed, revocable, audited | A key covers **one branch**; an ERP agent sending all branches or departments needs a company-level key with the branch in the data |
| Same validation for every source | Yes: connector uploads go through mapping, checks, versions, approval | None |
| Read-only outbound feed (for their BI) | Feed keys, CSV | None |
| Tenant isolation | Row-level security, per-company storage, per-company keys | Optional dedicated DB for large customers (not needed yet) |
| Agent health | Key "last used" time | No per-agent "last run / last error" view, no alert when an agent goes silent |
| Local secrets | Plain `.ini` file on the agent PC | Encrypt with Windows DPAPI |
| On-premise option | Docker production package with HTTPS, backups | No update or support procedure for customer-hosted installs |

**[R] Verdict: compatible.** No change to the core is needed. The work is at the edge: a generic agent and broader key
scope.

---

## 7. Recommended architecture

```mermaid
flowchart LR
  subgraph Customer network
    ERP[(ERP: SAP / Tally / other)]
    DB[(Their database: read-only views)]
    EXP[Scheduled ERP exports]
    AG[MIS agent<br/>sources: Tally, SQL views, OData/REST, folder<br/>local config, outbox]
    ERP -- read-only technical user --> AG
    DB -- SELECT on views --> AG
    EXP -- folder --> AG
  end
  AG -- outbound HTTPS only<br/>upload-only key --> API
  EM[Email / portal / message / photo / voice] --> API
  subgraph MIS Platform
    API[Connector + intake API] --> V[Mapping and checks]
    V --> S[(Per-company data<br/>row-level security, versions, audit)]
    S --> R[KPIs, reports, approval]
    S --> F[Read-only feed]
  end
  R --> O[Owner / management]
  F --> BI[Their Power BI / Excel]
```

**Data flow:** source → agent (read-only, inside) → outbound HTTPS → our checks → per-company store → KPIs, reports,
approval → management; optionally a read-only feed back to their BI.

**Technologies:** Python standard library for the agent (as the Tally agent, nothing to install beyond Python), the
ERP's own API (OData / REST / XML) or a database driver chosen per customer, HTTPS with our existing API keys,
Windows Task Scheduler (or a Windows service) for the schedule, Windows DPAPI for local secrets. Server side: what we
already run (FastAPI, PostgreSQL with row-level security, Docker).

---

## 8. Implementation plan

**Status 2026-12-28:** steps 1–4 are built: company keys, the general agent (`connectors/agent`: folder, HTTP/OData,
SQL views pinned by hash), agent health with silent-agent alerts, DPAPI-encrypted secrets and key rotation; plus
the upload manifest and idempotency key from the review. Steps 5–6 wait for a real customer.

| Step | Work | Size |
|---|---|---|
| 1 | Company-level connector key: allowed for named branches or all, the branch read from a column in the data | Small |
| 2 | Generic agent: the Tally agent's outbox and upload kept, sources added as plug-ins: SQL view query, HTTP/OData GET, folder pick-up | Medium |
| 3 | Agent health in Setup: last run, last error, alert when an agent is silent past its time | Small |
| 4 | Encrypt agent secrets with DPAPI; key rotation (new key, old one revoked after the switch) | Small |
| 5 | SAP adaptor (S/4HANA OData or B1 Service Layer), only when a pilot customer is on SAP and gives a test system | Medium, per ERP |
| 6 | On-premise support procedure (updates, backups, remote help), only for a customer that requires it | Medium |

**[R]** Steps 1–4 make the platform ready for almost any ERP via views or exports. Step 5 waits for a real SAP customer;
we cannot test SAP without one.

---

## Sources (accessed 2026-12-27)

1. Microsoft, on-premises data gateway: outbound-only to Azure Relay, no inbound ports.
   https://learn.microsoft.com/data-integration/gateway/service-gateway-communication ·
   https://learn.microsoft.com/en-us/data-integration/gateway/service-gateway-onprem-faq
2. SAP Cloud Connector: reverse-invoke proxy, connection opened from on-premise, strict allow-lists of exposed
   resources. https://community.sap.com/t5/technology-blog-posts-by-sap/a-complete-guide-to-sap-cloud-connector-concepts-system-requirements-and/ba-p/14283064 ·
   https://learning.sap.com/courses/building-side-by-side-fiori-applications-with-sap-btp/securing-a-connection-between-on-premise-and-cloud
3. SAP S/4HANA communication scenarios and users (sales order SAP_COM_0109; billing document SAP_COM_0120 read/cancel/PDF).
   https://docs.mulesoft.com/salesforce-oms/latest/sap-s4hana-setup-guide ·
   https://userapps.support.sap.com/sap/support/knowledge/en/3831949
4. Fivetran Hybrid Deployment: agent inside the network, outbound connection, processing local, metadata only.
   https://fivetran.com/docs/deployment-models/hybrid-deployment
5. Azure Data Factory self-hosted integration runtime: credentials encrypted with DPAPI and stored locally.
   https://learn.microsoft.com/azure/data-factory/data-movement-security-considerations ·
   https://learn.microsoft.com/azure/data-factory/encrypt-credentials-self-hosted-integration-runtime
6. SQL Server database-level roles (db_datareader reads all tables and views).
   https://learn.microsoft.com/en-us/sql/relational-databases/security/authentication-access/database-level-roles
7. PostgreSQL read-only roles and default privileges.
   https://www.postgresql.org/docs/17/sql-alterdefaultprivileges.html · https://www.crunchydata.com/blog/creating-a-read-only-postgres-user
8. SAP Business One Service Layer (REST, OData v4 preferred).
   https://learning.sap.com/courses/leveraging-the-sap-business-one-service-layer/exploring-the-service-layer-api-architecture-and-capabilities
9. SAP Note 3255746 (ODP-RFC not permitted for third parties; OData advised) as reported by vendors and SAP user groups.
   https://sapinsider.org/articles/sap-note-3255746-how-to-achieve-data-integration-without-odp-rfc/ ·
   https://learn.microsoft.com/en-us/answers/questions/1804809/could-someone-from-microsoft-provide-details-on-sa ·
   https://assets.dm.ux.sap.com/sap-user-groups/pdfs/260530_sap_api_policy_overview.pdf

**Not verified:** the SAP note text itself (needs an SAP login); the exact read-only setup on a given S/4HANA release
(depends on the customer's SAP team); Azure IR port list. Nothing here was tested against a real SAP system.
