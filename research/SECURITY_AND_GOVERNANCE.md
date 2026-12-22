# Security and Governance: MIS Department Intelligence & Automation Platform

| Item | Value |
|---|---|
| Research date | 2026-12-22 |
| Author role | Security and Governance Agent (research only, no code written, nothing installed) |
| Status | Research draft for review. **Not legal advice.** The Bangladesh law findings must be confirmed by Bangladeshi counsel against the official Bengali text. |
| Evidence labels | **[Fact]**: a primary or official source says it. **[Vendor claim]**: a product vendor says it about its own product. **[Independent finding]**: a secondary or third-party source, or something observed in this research. **[Recommendation]**: this agent's proposal. |

## 0. Scope

This document covers a multi-company (multi-tenant) MIS automation platform with these properties:

- **Data held:** sales, finance and expenses, inventory, procurement, HR and attendance, and payroll-adjacent data such as salaries and deductions.
- **Optional integration (Phase 4, not MVP):** customer attendance-system exports (device, HRM or face-recognition). Employee code + timestamp only; biometric templates never enter the platform, but HR data still brings **restricted personal data** into scope.
- **Connectors:** ERP, CRM and accounting connectors that hold third-party API credentials.
- **Outputs:** generated reports and dashboards, plus scheduled distribution by email or chat.
- **AI assistant:** answers questions over company data and may propose actions.
- **First deployment:** Bangladesh businesses, either SaaS on a private cloud or on-premises.

**Out of scope:** application code, vendor selection for the LLM, and the legal opinion itself.

## Summary

1. **Most of the risk is broken access control between tenants and departments.** OWASP Top 10:2025 still ranks broken access control first (A01) [1]. In this platform, one bug in the shared reporting or AI layer could show one company's payroll to another company.
   - **[Recommendation]** Use defence in depth. Enforce tenant isolation in three places: in the app's authorisation check, in PostgreSQL Row-Level Security (RLS) with `FORCE ROW LEVEL SECURITY` and a non-owner, non-`BYPASSRLS` app role [4], and in the BI embed token [9].
2. **The AI assistant is just another user, and it gets less access than the human it is helping.**
   - It gets read-only, tenant-scoped and RLS-bound database credentials.
   - Its tools come from an allow-list. It has no raw SQL against base tables, only against curated views or a semantic layer.
   - Any outbound action (send, post, write-back) needs a human to approve it.
   - It never sees raw salaries or biometrics unless a policy explicitly allows that.
   - These controls map to OWASP LLM01 Prompt Injection, LLM02 Sensitive Information Disclosure and LLM06 Excessive Agency [3].
3. **Uploaded Excel files are both the main input and a main attack surface.** Controls needed:
   - Strip or refuse macros.
   - Limit decompression size, because xlsx files are zip archives.
   - Neutralise formula/CSV injection on every export [11].
   - Treat cell text as untrusted when the AI reads it, because it can carry indirect prompt injection.
4. **Bangladesh law changed in 2025–2026.** The best evidence available on 2026-12-22 is below. Section 9 gives exactly what was and was not verified.
   - The **Personal Data Protection Act, 2026 (Act No. 63 of 2026)** replaced the 2025 Ordinance. It was adopted on 10 April 2026 and is deemed in force from 6 November 2025 [17][18][19].
   - The Chief Data Officer section (s.23) and the complaint, fine and compensation sections (ss.31–35) only start on a date the government notifies [18].
   - The **Cyber Security Act, 2026 (Act No. 81 of 2026)** replaced the 2025 Cyber Security Ordinance. It is deemed in force from 21 May 2025 [22].
   - Biometric data is a sensitive category. Localisation and cross-border transfer rules exist, but their final wording in the Act was **not verified** from the official text.
5. **[Recommendation] Default design stance:**
   - Host HR, payroll and biometric data in Bangladesh, either on-premises or on an in-country private cloud. *(Reviewer note: this is a conservative design choice, not an established legal requirement. A government statement says there is no blanket localisation (BANGLADESH_MARKET_ANALYSIS.md [2]); the Act's final transfer wording is unverified. Offer it as an option and default for Restricted data; do not market it as legally mandatory.)*
   - Send external LLMs only minimised or pseudonymised data, with per-tenant opt-in.
   - Get specific consent for biometric processing, plus a documented deletion path.

---

## 1. Role-based access control (RBAC) plus attribute rules

**[Recommendation]**

- Use RBAC for coarse permissions and attribute-based rules (tenant, department, branch, data classification) for scoping.
- Every role is scoped to exactly one tenant, except the platform roles.
- Authentication follows NIST SP 800-63-4 [5]: multi-factor authentication (MFA) is mandatory for all admin, approver and auditor roles, and for anyone who can see salary data.
- The roles below are a minimum. ASVS 5.0 is the verification checklist [2].

### 1.1 Role catalogue

| Role | Scope | Can | Cannot | MFA |
|---|---|---|---|---|
| **Platform admin** (vendor staff) | Platform | Manage tenants, infrastructure, billing and feature flags | Read tenant business data by default. Break-glass access needs a ticket, the tenant's consent, a time limit, and is logged and alerted. | Required (phishing-resistant) |
| **Platform support** | Tenants that have opened a ticket | View config and job logs, with data masked | View raw rows or download exports | Required |
| **Company admin** | One tenant | Manage users, roles, departments, connectors, retention settings and AI settings | Approve their own role elevation (a second admin must). Read the audit log in a way that changes it. | Required |
| **MIS officer** | Tenant, the departments assigned to them | Build data pipelines, mappings, validations, reports and schedules. Run reconciliations. | Publish to external recipients without approval. See masked fields (salary, biometric) unless granted. | Required |
| **Department head** | Own department(s) and branch(es) | View their department's reports and KPIs, and approve that department's submissions | See other departments' rows | Recommended |
| **Approver / checker** | As assigned per workflow | Approve or reject maker submissions (journal adjustments, report publication, payroll exports) | Approve their own submissions (segregation of duties) | Required |
| **Viewer** | Specific dashboards and reports | Read-only | Export raw data (can be allowed per report) | Optional |
| **Auditor** (internal or external) | Tenant, read-only, time-boxed | Read the audit log, data lineage, approvals and report snapshots | Edit anything, or see biometric templates | Required |
| **AI service principal** | Acts *on behalf of* a user | Call allow-listed read tools under the effective permissions of the **calling user, narrowed further** | Write, send or delete without human approval. Access biometric templates. | Not applicable (workload identity) |
| **Connector service principal** | One connector in one tenant | Read from or write to the external system with the minimum scopes needed | Access other tenants' secrets | Not applicable |

### 1.2 Department-level permissions

**[Recommendation]** A permission is the tuple `(tenant_id, role, department_id[], branch_id[], data_class_max, actions[])`.

Data classes:

| Class | Examples |
|---|---|
| Public | Published KPIs |
| Internal | Sales and inventory figures |
| Confidential | Finance, procurement prices, attendance |
| Restricted | Salary, bank details, national ID (NID), biometric data, medical leave reasons |

These four classes intentionally mirror the four-tier classification that Bangladesh's data law reportedly uses [18][24]. The exact legal tier definitions were not verified (see section 9).

| Data domain | Default class | Who sees rows by default |
|---|---|---|
| Sales, revenue, collections | Internal | Sales department, finance, management, MIS |
| Inventory and stock | Internal | Operations, procurement, MIS |
| Procurement and vendor pricing | Confidential | Procurement, finance, management |
| Finance and expenses | Confidential | Finance, management. MIS sees aggregates only. |
| Attendance (time stamps) | Confidential | HR, the employee's line manager (own team only) |
| Payroll, salary, bank account | **Restricted** | HR payroll officer, finance payroll approver |
| Biometric templates and face images | **Restricted, never reportable** | Attendance service only. No human role reads templates. |

---

## 2. Row-level security (RLS)

**Principle [Recommendation]:** enforce the same scope at every layer, so that a bug in one layer does not cause a data leak.

### 2.1 PostgreSQL

**[Fact]** from the PostgreSQL documentation [4]:

- Once RLS is enabled on a table, all normal access must be allowed by a policy. If no policy exists, a **default-deny** policy applies.
- **Superusers and roles with `BYPASSRLS` always bypass RLS.** Table owners normally bypass it too, unless `ALTER TABLE … FORCE ROW LEVEL SECURITY` is set.
- `USING` filters the rows that are visible or targeted. `WITH CHECK` constrains the rows written.
- Permissive policies combine with OR. Restrictive policies combine with AND.
- Referential-integrity checks and `TRUNCATE` are not subject to RLS.

**[Recommendation]**

| Control | Detail |
|---|---|
| Separate roles | Migration/owner role ≠ application role ≠ AI read role ≠ reporting role. The app connects as a role with `NOBYPASSRLS` that owns nothing. |
| FORCE RLS | Use `ENABLE` + `FORCE ROW LEVEL SECURITY` on every tenant table. A CI test fails the build if any table that has a `tenant_id` column lacks a policy. |
| Tenant context | Each transaction sets `SET LOCAL app.tenant_id = …` and `app.user_id`, taken from the verified session and **never from request parameters**. Policies read `current_setting('app.tenant_id', true)` and fail closed if it is missing. |
| Restrictive tenant policy | Add one `AS RESTRICTIVE` policy that checks `tenant_id = current_setting(...)`, plus permissive department or branch policies. This way a permissive policy added by mistake cannot widen access across tenants. |
| Connection pooling | With transaction-mode pooling, use only `SET LOCAL` inside the transaction. Never use session-level `SET`, which can leak to the next tenant on the same connection. |
| Restricted columns | Use column privileges or views. Salary and bank columns live in a separate table with its own policy and field-level encryption (section 5). |
| Backups | Run backups as a dedicated role and keep them encrypted (section 7). The docs note that `row_security=off` makes a query error out rather than bypass RLS [4]. |

### 2.2 BI embedding

| Tool | How RLS is applied | Notes |
|---|---|---|
| Power BI Embedded | The embed token carries an **effective identity**, and that identity's RLS roles filter the data. Options are workspace-per-tenant isolation, dynamic RLS, and object-level security (OLS) for hiding columns or tables [9]. | **[Fact]** Assigning roles in the Power BI service does **not** affect RLS when using an embed token ("app owns data") [9]. The app must set the identity correctly. |
| Apache Superset (open source) | A backend-minted guest token carries `rls` clauses, for example `tenant_id = X` [10]. | **[Independent finding]** Community reports describe guest-token RLS regressions after upgrading to 5.0 and a double-application bug with virtual datasets [26]. The BI layer must **not** be the only enforcement point. |
| Any BI tool | Point the BI tool's database connection at a role that is itself RLS-bound. Pass tenant and user context through the connection or session where the tool supports it. Otherwise give each tenant its own read-only role or schema. | **[Recommendation]** |

### 2.3 AI queries

**[Recommendation]**

- The AI never gets a connection that can see more than the calling user can.
- Preferred pattern: the AI calls **typed tools** (`get_sales_summary(branch, period)`) or a **semantic layer** that compiles to SQL. That SQL runs on a read-only, RLS-bound role inside a transaction carrying the *user's* tenant and department context.
- Free-text-to-SQL is allowed only against curated, aggregated views. It runs with:
  - `default_transaction_read_only = on`
  - a statement timeout
  - a row limit
  - a parser allow-list of SELECT-only statements, with no functions that have side effects
- Restricted columns are not in the AI's views at all.

---

## 3. Audit trails

### 3.1 What to log

**[Recommendation]** Aligned with the NIST SP 800-53 AU family [6] and OWASP A09:2025 (Security Logging and Alerting Failures) [1].

| Event class | Fields |
|---|---|
| Authentication | User, tenant, method, MFA result, IP address, user agent, success or failure |
| Authorisation decisions | Denials always. Allows for Restricted data. |
| Data access | Report or dashboard viewed, export or download (row count, classification), and any access to Restricted fields |
| Changes | Who changed which record: before and after values (hash or encrypt Restricted values), reason, approval ID |
| Admin | Role grants, connector creation, secret rotation, retention changes, break-glass sessions |
| Workflow | Maker submission, checker decision, overrides |
| Distribution | Report sent: recipients, channel, report snapshot hash |
| AI | Prompt (redacted), tools called with their arguments, SQL generated, row counts returned, model and version, data sent to any external LLM (field list, not values), and the human approval of any proposed action |
| File ingestion | File hash, type, size, scan verdict, macro removal, rows accepted or rejected |
| Platform | Backup, restore test, key rotation, deployment |

**Never log:** passwords, secrets or tokens, full biometric templates, or plaintext salaries.

### 3.2 Append-only and tamper-evident options

| Option | How | Strength | Cost |
|---|---|---|---|
| A. Append-only table | App role has `INSERT` only (no `UPDATE`/`DELETE`), table owned by a separate role, plus a trigger that blocks updates | Protects against application-level tampering. Not against a database superuser. | Low (MVP) |
| B. Hash chain | Each row stores `hash = H(prev_hash ‖ row)`. A daily anchor hash is signed and stored outside the database (WORM storage or emailed to the tenant). | Tampering becomes detectable | Low–medium (MVP) |
| C. WORM object storage | Ship logs to object storage with object lock or retention, for example S3 Object Lock or MinIO object locking | Strong, practical immutability | Medium |
| D. SIEM | Forward to a security information and event management system (Wazuh or OpenSearch self-hosted, or a commercial SIEM) | Detection and alerting | Medium–high (later) |

**[Recommendation]** For the MVP use A + B, with logs shipped daily to WORM or offline storage. Add C and D for mid-size and enterprise tenants.

---

## 4. Encryption in transit and at rest

| Layer | Control | Label |
|---|---|---|
| In transit | TLS 1.2+ (prefer 1.3) everywhere, including database connections, connector calls and internal services. Use HSTS. On-premises deployments still use TLS internally. | Recommendation, aligned with ASVS 5.0 [2] and OWASP A04:2025 Cryptographic Failures [1] |
| At rest: disk and volume | Full-disk or volume encryption (LUKS, cloud volume encryption) for the database, file store and backups | Recommendation |
| At rest: object store | Server-side encryption with tenant-specific keys where possible | Recommendation |
| Backups | Encrypted with a key stored separately from the backup | Recommendation |

### 4.1 Field-level encryption: salaries, bank details, NID, biometrics

**[Fact]** Envelope encryption means encrypting data with a data key and then encrypting that data key under another key. In AWS KMS the root key never leaves the hardware security modules (HSMs) unencrypted [8].

**[Recommendation]**

- Encrypt Restricted fields in the application using AES-256-GCM, with a per-tenant data-encryption key (DEK). Wrap each DEK with a key-encryption key (KEK) held in a KMS or HSM: cloud KMS, HashiCorp Vault Transit or OpenBao for on-premises, or a hardware HSM for enterprise.
- Bind the ciphertext to `tenant_id` + `record_id` as additional authenticated data (AAD), so a ciphertext cannot be swapped between tenants.
- Exact-match lookups (for example NID) use a keyed HMAC "blind index", never plaintext.
- Aggregate reports on salary (department totals) are computed by a privileged payroll job and stored as aggregates. Viewers and the AI never need row-level decryption.
- **Biometric templates:**
  - Keep them in the attendance subsystem only, encrypted, never exported into the MIS warehouse.
  - The MIS platform receives only attendance *events* (employee ID, time, device, match confidence).
  - Delete templates when the employee leaves or withdraws consent.
- **Crypto-shredding:** deleting a tenant's DEK makes that tenant's encrypted fields, including those in backups, unrecoverable. This supports deletion (section 6).

---

## 5. Secure storage of ERP/CRM connector credentials

| Control | Recommendation |
|---|---|
| Storage | Secrets live in a secret manager (Vault or OpenBao on-premises, or a cloud secret manager). They are never in the database in plaintext, never in environment files committed to the repository, and never in logs. If they must sit in the database, envelope-encrypt them per tenant [8]. |
| Retrieval | Workers fetch secrets just in time with a short-lived workload identity. Secrets are scoped to `tenant/connector`, so a worker for tenant A cannot read tenant B's path. |
| OAuth | Prefer OAuth 2.0 with the **minimum scopes**, read-only where the use case is reporting. Store refresh tokens encrypted and access tokens only in memory. Respect provider revocation. |
| API keys and DB passwords | Use dedicated integration users in the source ERP with read-only roles and IP allow-lists where the source supports them. Never use a human admin's credentials. |
| Rotation | Rotate on a schedule (for example 90 days, or follow the provider) and immediately when staff leave or an incident occurs. Alert when a rotation fails. |
| Write-back | Write-back connectors (for example pushing journal entries) use separate credentials and always go through maker-checker approval (section 8). |
| On-prem sources | Use an outbound-only agent or gateway at the customer site that connects out over TLS, so the customer never opens inbound firewall ports. |

---

## 6. Data retention and deletion

**[Fact]** Reported secondary summaries say Bangladesh's Act requires that personal data not be kept longer than necessary, and provides access, rectification, erasure and consent-withdrawal rights [19]. These were not verified against the official text. GDPR Art. 5 (storage limitation, data minimisation) is a useful reference model [15].

**[Recommendation]** Retention is configurable per tenant and per data class, with defaults:

| Data | Default retention | Deletion method |
|---|---|---|
| Uploaded raw files | 90 days after successful ingestion | Hard delete from the object store, plus a lifecycle rule |
| Business facts (sales, inventory) | As the tenant sets it. Statutory accounting retention is decided by the tenant's own counsel. | Soft delete, then purge job |
| Attendance events | As HR policy and labour law require | Purge job |
| Biometric templates | Until employment ends or consent is withdrawn, then delete promptly | Delete from the attendance system and confirm. Crypto-shred. |
| AI prompts and responses | 30–90 days; redacted metadata kept longer for audit | Purge job |
| Audit logs | At least 1 year online; longer in WORM storage if the tenant or regulation requires. Secondary sources report a minimum of 5 years for some records under the Bangladesh Act [19]. **Not verified.** | Not user-deletable |
| Tenant offboarding | Export, then delete within 30 days | DEK destruction (crypto-shred) plus backup expiry |

---

## 7. Backup and recovery

**[Recommendation]** Based on NIST SP 800-34 contingency-planning practice [25].

| Tier | RPO | RTO | How |
|---|---|---|---|
| MVP / small business | ≤ 24 h (aim for 1 h with WAL archiving) | ≤ 8 h | Nightly encrypted `pg_dump` or base backup plus continuous WAL archiving (for example pgBackRest), stored off-site or in a different region. Keep the 3-2-1 copies: three copies, two media, one off-site. |
| Mid-size | ≤ 15 min | ≤ 4 h | Point-in-time recovery (PITR), a streaming replica, and an immutable backup copy |
| Enterprise | ≤ 5 min | ≤ 1 h | Hot standby in a second site, plus a tested failover runbook |

**Restore controls:**

- Run a restore test into an isolated environment **monthly** (MVP) and record the result in the audit log.
- Verify row counts and hash checksums after each restore.
- Keep at least one copy unreachable from production credentials, as protection against ransomware.
- Backups must satisfy the same localisation decision as the primary data.

---

## 8. Approval workflows: maker-checker and segregation of duties

| Action | Maker | Checker | Rule |
|---|---|---|---|
| Publish a report to management or external recipients | MIS officer | Department head or company admin | Different person. The checker sees a diff from the last version. |
| Manual data correction or override after validation | MIS officer | Data owner (department head) | Reason is mandatory. Before and after values are logged. |
| Reconciliation adjustment | Finance or MIS | Finance approver | Threshold-based: above X BDT needs two approvers |
| Payroll export or salary report | HR payroll officer | Finance payroll approver | Restricted data class, MFA re-authentication at approval time |
| Role grant or elevation | Company admin | Second company admin | No self-approval |
| New connector or write-back enablement | Company admin | Second admin, or the vendor's security review for write-back | |
| Retention change or bulk delete | Company admin | Second admin | 7-day delay before a destructive purge |
| AI-proposed outbound action (send email, post, write-back) | AI (proposes) | Human user with that permission | The AI cannot approve. The approval shows the exact payload. |

**Segregation of duties rules enforced in code [Recommendation]:**

- Maker ≠ checker.
- The approver must hold the permission independently.
- Approvals expire after 7 days.
- An approval is bound to a content hash, so any change after approval voids it.

---

## 9. Handling sensitive financial and employee information, including Bangladesh law

### 9.1 Verified legal status (as of 2026-12-22)

| Instrument | What was verified | Confidence | Sources |
|---|---|---|---|
| **Personal Data Protection Ordinance, 2025** (Ordinance No. 61 of 2025) | Gazetted 6 Nov 2025 by the interim government | High: multiple consistent secondary sources | [18][20][21] |
| **PDP (Amendment) Ordinance, 2026** (No. 23 of 2026) | Dated about 5 Feb 2026. Reportedly narrowed the cloud data-residency rule to *restricted* data and Critical Information Infrastructure (CII), and gave the Authority power to require relocation. | Medium: secondary only | [18][21] |
| **Personal Data Protection Act, 2026** (Act No. 63 of 2026; ব্যক্তিগত উপাত্ত সুরক্ষা আইন, ২০২৬) | Adopted by Parliament **10 April 2026**. Repeals Ordinances 61/2025 and 23/2026 (s.44). Deemed in force from **6 Nov 2025**. **s.23 (Chief Data Officer) and ss.31–35 (complaints, fines, compensation) commence on a date the government notifies**, after an 18-month window, which points to about May 2027 or later. | High for existence and number: the official bdlaws page exists, and the PDF filename reads "Act-No.-63-of-2026" (uploaded 2026-04-30) [16][17]. Medium for the section details, which come from a secondary database [18]. | [16][17][18][19] |
| Regulator | Reportedly the National Data Management Authority. One secondary source (DataGuidance, via search snippet) says it is not yet established. | Low–medium | [19][18] |
| Sensitive data | Secondary summaries list NID, passport, TIN, **biometric** (fingerprint, iris; face templates reasonably fall here), genetic data and criminal records. These need a higher, specific consent standard, and large-scale cross-border transfer is restricted. | Medium | [19][21] |
| Localisation / cross-border transfer | The 2025 Ordinance reportedly required confidential and restricted data to be stored in Bangladesh [20]. The Feb 2026 amendment reportedly narrowed this [21]. The Act reportedly ties transfer rules to a four-tier classification [18]. **The final wording in Act 63/2026 was NOT verified**: the official HTML rendered garbled and the PDF could not be text-extracted in this environment. | **Unverified** | [18][20][21] |
| Breach notification | Required where a breach is likely to cause significant harm. Timing is left to regulations, and **no hour or day count was found**. | Medium | [18][19] |
| Penalties | **Conflict between sources.** One source says Tk 25 lakh, or Tk 50 lakh for significant fiduciaries [18][19]. Another, writing about the Ordinance, says 1–2% / 2–5% of turnover [20]. Either way, the penalty sections are deferred. | Unresolved, so verify | [18][19][20] |
| **Cyber Security Act, 2026** (Act No. 81 of 2026; সাইবার সুরক্ষা আইন, ২০২৬) | Adopted 10 April 2026. Deemed effective 21 May 2025. Repeals and re-enacts Cyber Security Ordinance 2025 (No. 25 of 2025), which had replaced the Cyber Security Act 2023. Section 20 was omitted by Act No. 99 (1 July 2026). Creates the National Cyber Security Agency, CERTs, and CII obligations including an annual audit. | Medium–high (secondary database that cites the official bdlaws page) | [22][23] |
| National Data Management Ordinance 2025 | Gazetted together with the PDPO in Nov 2025. Creates a data authority. **Its 2026 status was not verified.** | Low | [24] |

**What is NOT verified:**

- The exact wording of localisation and classification in Act 63/2026.
- Breach notification timelines.
- Which penalty model applies.
- Whether the Authority is operational.
- Whether the NDMO became an Act.

**[Recommendation]**

- Before any production launch, obtain the official Bengali text from bdlaws.minlaw.gov.bd and a short opinion from Bangladeshi counsel.
- Treat this platform's customers as **data fiduciaries** and the platform as their **processor**. Back that with a data processing agreement (DPA) that flows the obligations down to the platform [20].

### 9.2 Practical controls for sensitive data

| Topic | Control |
|---|---|
| Biometric (face attendance) | Specific, written, withdrawable consent, with a non-biometric alternative such as a PIN or card. Templates stay in the attendance subsystem and are encrypted. Host in Bangladesh. Never send to an LLM. Delete on exit. Run a data protection impact assessment (DPIA) before enabling. |
| Salary and bank data | Restricted class, field-level encryption, payroll roles only, maker-checker on exports, watermarked PDFs, no AI row access |
| NID, TIN, passport | Store a masked display value plus an HMAC blind index. Show the full value only with justification and logging. |
| Financial statements | Confidential class. Department-scoped. Report snapshots are hashed at publication. |
| Exports | Classification banner, row limit, watermark with user and time, logged. Restricted exports need approval. |
| Data minimisation | Collect only the columns that reports need. Mapping templates drop unused columns at ingestion. |

---

## 10. Tenant isolation: options and recommendation

| Model | Isolation strength | Ops cost | Cross-tenant leak risk | Suits |
|---|---|---|---|---|
| **1. Shared database, shared schema, `tenant_id` + RLS** | Logical | Lowest | Bugs in policies or pooling. Mitigated by FORCE RLS plus a restrictive policy plus tests [4]. | Small and mid-size SaaS tenants (MVP) |
| **2. Shared database, schema per tenant** | Logical plus namespace | Medium: migrations × N | `search_path` mistakes | A few dozen mid-size tenants |
| **3. Database per tenant** (same cluster or server) | Strong logical; separate credentials and backups | Medium–high | Low | Tenants with payroll or biometrics, regulated or larger tenants |
| **4. Dedicated deployment** (on-premises or a single-tenant private cloud) | Physical | Highest | Lowest | Enterprise, banks, CII, customers who insist on on-premises |
| BI layer equivalent | Power BI documents the same ladder: dynamic RLS for many small tenants, workspace-per-tenant for large-scale isolation [9]. | | | |

**[Recommendation]** Use a hybrid, so customers can move between tiers:

- **Model 1** is the default for the MVP and small businesses.
- **Model 3** is a paid option for tenants with HR, payroll or biometric data.
- **Model 4** is for enterprise and on-premises Bangladesh deployments.

Make this possible by keeping `tenant_id` on every row in **all** models. Encryption keys, object-store prefixes, secret paths, queues and caches are also namespaced per tenant. Caches are a frequent and overlooked source of leaks.

**Mandatory test:** an automated cross-tenant test suite. Two seeded tenants try to read each other's data through every API, report, export and AI tool. It runs in CI.

---

## 11. AI-specific controls

Mapped to OWASP Top 10 for LLM Applications 2025 [3] and the NIST AI RMF [7]. **[Independent finding]** The OWASP GenAI project page now also links an "LLM Top 10 for 2026" and an "Agentic Top 10 2026" [3]. Their contents were not reviewed here, and a later revision should check them.

| # | Control | OWASP LLM ref | MVP? |
|---|---|---|---|
| 1 | **No unrestricted access.** The AI acts *as the calling user*, narrowed further. It uses a dedicated read-only database role (`NOBYPASSRLS`, `default_transaction_read_only`) on curated views. | LLM06 Excessive Agency | Yes |
| 2 | **Tool allow-list.** Typed functions with validated parameters. No shell, no arbitrary HTTP, no raw access to base tables. | LLM06 | Yes |
| 3 | **Human approval of outbound actions.** Sending reports, emailing, posting to chat, ERP write-back and deletions all stay proposals until a permitted human approves the exact payload. | LLM06 | Yes |
| 4 | **Prompt-injection defence for ingested content** | LLM01 Prompt Injection | Yes |
| 5 | **Data minimisation to external LLMs** | LLM02 Sensitive Information Disclosure | Yes |
| 6 | **Output handling.** Treat model output as untrusted. Parse generated SQL with an AST allow-list. Escape rendered HTML and Markdown. Apply formula-injection neutralisation to any AI-generated export. | LLM05 Improper Output Handling | Yes |
| 7 | **System prompt has no secrets.** Credentials and tenant rules are enforced in code and the database, never only in the prompt. | LLM07 System Prompt Leakage | Yes |
| 8 | **RAG/vector isolation.** Embeddings are stored with `tenant_id` and department metadata, and every retrieval is filtered with the same RLS. Restricted documents are not embedded. | LLM08 Vector and Embedding Weaknesses | When RAG is added |
| 9 | **Grounding and accuracy.** Answers cite the query or report that produced each number. Numbers come from executed queries, not model text. Show "AI-generated, verify before decision". | LLM09 Misinformation | Yes |
| 10 | **Cost and abuse limits.** Per-user and per-tenant token and query quotas, timeouts, row limits. | LLM10 Unbounded Consumption | Yes |
| 11 | **Supply chain.** Pin model versions. Review the provider's data-use and retention terms. Prefer providers with zero-retention options, or self-hosted models for Restricted workloads. | LLM03 Supply Chain | Yes (policy) |
| 12 | **Logging.** Prompt (redacted), tools, SQL, row counts, model ID, fields sent externally, approvals (section 3). | LLM01/02/06 forensics | Yes |
| 13 | **Evaluation.** Before each model or prompt change, run red-team test sets for injection and cross-tenant probing. | NIST AI RMF "Measure" [7] | Later (basic set in MVP) |

Detail for control 4, prompt-injection defence:

- Treat all file, email and ERP text as *data*. Put it in clearly delimited, untrusted context.
- Never let ingested content change tool permissions.
- Strip or flag instruction-like text in cells and comments.
- A successful injection should still find no high-impact tool to call (see controls 1–3).

Detail for control 5, data minimisation to external LLMs:

- Per-tenant setting: *off / aggregates only / pseudonymised rows*.
- Never send Restricted fields or biometrics.
- Replace names and IDs with tokens before the call and map them back afterwards.
- For sensitive tenants, offer an in-country or self-hosted model so the cross-border question does not arise.

**[Recommendation] AI authorisation rule:** effective permission = user permission ∩ AI policy ∩ tenant AI setting ∩ data class ≤ Confidential.

---

## 12. File-upload security (Excel, CSV, ZIP)

**[Recommendation]** Based on the OWASP File Upload Cheat Sheet [12] and the CSV injection guidance [11].

| Threat | Control |
|---|---|
| Macro-enabled files (`.xlsm`, `.xlsb`, `.xls` with VBA, `.xltm`) | Default policy: **reject** files with macros, or convert to `.xlsx` and drop the `vbaProject.bin` part. Never execute or open files in Office on the server. Parse with a library in a sandboxed worker that has no network access. |
| Extension or MIME spoofing | Check magic bytes and the internal structure, not just the extension. Allow-list `.xlsx`, `.csv`, `.ods` (optionally `.xls` in a sandbox). Rename to a random ID on storage. |
| Zip bombs (xlsx is a ZIP) | Cap compressed size (for example 25 MB), total uncompressed size (for example 200 MB), entry count, compression ratio and the number of rows and columns. Stream-parse. |
| XML external entities (XXE) and billion-laughs attacks inside OOXML | Disable DTDs and external entities in the XML parser |
| Malware | Antivirus scan (ClamAV self-hosted) before parsing. Quarantine bucket. |
| External links, DDE, hidden sheets | Ignore external links and DDE fields. Flag hidden sheets and very hidden sheets for the reviewer. |
| **Formula/CSV injection on export** | **[Fact]** Cells starting with `=`, `+`, `-`, `@`, tab, CR or LF (including full-width variants) can be treated as formulas by spreadsheet software [11]. Neutralise every exported cell that came from user or source data, and prefer typed numeric cells over text. **[Fact]** OWASP notes that simple quoting may fail in Excel after save and reopen [11]. Test with real Excel and LibreOffice. |
| Prompt injection in cell text | See section 11, control 4 |
| Storage | Encrypt in a per-tenant prefix. Serve back only through authorised, short-lived signed URLs with `Content-Disposition: attachment`. |
| Size and rate | Per-tenant upload quotas and rate limits |

---

## 13. Access-control and authorisation path

```mermaid
flowchart TD
    U[User / Scheduler / AI assistant] -->|TLS| GW[API Gateway<br/>rate limit, WAF]
    GW --> AUTHN[Authentication<br/>OIDC + MFA for privileged roles]
    AUTHN -->|verified claims: user_id, tenant_id, roles| PDP{Policy decision<br/>RBAC + dept/branch + data class}
    PDP -- deny --> LOGD[Audit: denied] --> R403[403]
    PDP -- allow --> KIND{Request type}
    KIND -- report/dashboard --> BI[BI embed token<br/>effective identity + RLS roles]
    KIND -- API read/write --> SVC[App service]
    KIND -- AI question --> AIG[AI gateway<br/>tool allow-list, redaction,<br/>quota, injection filters]
    AIG -->|typed tool call, user context| SVC
    AIG -.->|minimised/pseudonymised only,<br/>if tenant opted in| LLM[(External / self-hosted LLM)]
    SVC -->|SET LOCAL app.tenant_id, app.user_id| DB[(PostgreSQL<br/>FORCE RLS: restrictive tenant policy<br/>+ dept policies; NOBYPASSRLS role)]
    BI --> DB
    SVC -->|Restricted fields| KMS[KMS / Vault<br/>per-tenant DEK unwrap]
    SVC -->|write / send / publish| MC{Maker-checker<br/>approval?}
    AIG -->|proposed outbound action| MC
    MC -- pending --> HUM[Human approver ≠ maker<br/>MFA re-auth]
    HUM -- approved, hash-bound --> ACT[Execute: send / write-back]
    DB --> AUD[(Append-only, hash-chained<br/>audit log → WORM)]
    SVC --> AUD
    AIG --> AUD
    ACT --> AUD
```

---

## 14. Threat model

| # | Threat | Impact | Mitigation | Priority |
|---|---|---|---|---|
| T1 | Cross-tenant data leak through a missing `tenant_id` filter, pool session leakage, or a cache key without the tenant | Critical: one company's payroll is exposed to another, plus legal liability | FORCE RLS, restrictive tenant policy, `SET LOCAL`, tenant-namespaced caches, CI cross-tenant tests (sections 2, 10) | **P0** |
| T2 | Horizontal privilege escalation (a department head sees another department) | High | Department policies in the database and the app, plus BI effective identity | **P0** |
| T3 | Indirect prompt injection from an uploaded Excel file or ERP text, causing the AI to exfiltrate data or send email | High | No high-impact tools without approval, untrusted-content delimiting, AI ≤ user permissions, egress allow-list (section 11) | **P0** |
| T4 | AI over-reach: text-to-SQL reads salaries or modifies data | High | Read-only RLS role, curated views without Restricted columns, SQL abstract-syntax-tree (AST) allow-list | **P0** |
| T5 | Connector credential theft (ERP admin key) | Critical: the source system is compromised | Secret manager, least-privilege read-only integration users, rotation, per-tenant secret paths (section 5) | **P0** |
| T6 | Malicious upload: macro, zip bomb, XXE | Medium–high | Reject macros, size and ratio caps, hardened parser sandbox, antivirus (section 12) | **P0** |
| T7 | CSV/formula injection in exported reports opened by management | Medium–high | Neutralise exported cells, typed cells (section 12) | **P0** |
| T8 | Insider: MIS officer edits figures before publication | High (fraud, wrong decisions) | Maker-checker, before/after audit, hash-bound approvals, snapshots (section 8) | **P1** |
| T9 | Platform admin or vendor staff browses tenant data | High (trust, legal) | No default data access, break-glass with tenant consent and alert, field encryption | **P1** |
| T10 | Ransomware or deletion of the database and backups | Critical | Immutable or offline backup copy, separate credentials, monthly restore tests (section 7) | **P0** |
| T11 | Biometric template breach | Critical (irreversible; sensitive data under Bangladesh law) | Templates kept out of MIS, encrypted, in-country, deleted on exit, DPIA, consent (section 9) | **P0** if integrated |
| T12 | Sensitive data sent to an external LLM or across borders unlawfully | High (legal, cross-border rules) | Per-tenant AI data setting, pseudonymisation, no Restricted fields, in-country model option | **P0** |
| T13 | Account takeover through phishing | High | MFA, phishing-resistant MFA for admins [5], session limits, anomaly alerts | **P0** |
| T14 | Audit log tampering to hide fraud | High | Append-only table, hash chain, external anchor or WORM (section 3) | **P1** |
| T15 | Report misdistribution (wrong recipient or list) | Medium–high | Recipient allow-lists per report, approval for external domains, a preview showing the recipient count | **P1** |
| T16 | Hallucinated numbers used for decisions | Medium | Numbers only from executed queries, citations, disclaimers (section 11, control 9) | **P1** |
| T17 | AI cost or denial-of-service abuse | Medium | Quotas, timeouts | **P2** |
| T18 | Vulnerable dependencies or base images | Medium–high | Software bill of materials (SBOM), dependency scanning, pinned versions (OWASP A03:2025 Software Supply Chain Failures [1]) | **P1** |

---

## 15. Compliance mapping

| Control area | OWASP ASVS 5.0 [2] / Top 10:2025 [1] | OWASP LLM 2025 [3] | NIST SP 800-53 r5 [6] | ISO/IEC 27001:2022 Annex A [13] | SOC 2 TSC [14] | GDPR (reference) [15] | Bangladesh PDPA 2026 (as reported) [18][19] |
|---|---|---|---|---|---|---|---|
| RBAC, department scoping, RLS | Access control chapter; A01 | LLM06 | AC-2, AC-3, AC-6 | 5.15, 5.18, 8.3 | CC6.1–6.3 | Art. 25, 32 | Security safeguards (fiduciary duty) |
| MFA and authentication | Authentication chapter; A07 | n/a | IA-2, IA-5 (+ SP 800-63-4 [5]) | 5.17, 8.5 | CC6.1 | Art. 32 | Security safeguards |
| Audit trail | Logging chapter; A09 | LLM forensics | AU-2, AU-3, AU-9, AU-12 | 8.15, 8.16 | CC7.2 | Art. 5(2) accountability | Record keeping (reported ≥ 5 years [19]; unverified) |
| Encryption and keys | Cryptography chapter; A04 | n/a | SC-8, SC-12, SC-13, SC-28 | 8.24 | CC6.1, CC6.7 | Art. 32 | Security safeguards |
| Secrets for connectors | Secrets / configuration chapters; A02 | LLM03 | IA-5, SC-12 | 5.17, 8.24 | CC6.1 | Art. 32 | Processor contracts |
| Retention and deletion | Data protection chapter | LLM02 | SI-12, MP-6 | 5.33, 8.10 | C1.2, P4 | Art. 5(1)(e), Art. 17 | Retention limit, erasure right [19] |
| Backup and DR | n/a | n/a | CP-9, CP-10 (+ SP 800-34 [25]) | 8.13, 5.30 | A1.2, A1.3 | Art. 32(1)(c) | Security safeguards |
| Maker-checker and segregation of duties | Business logic chapter; A06 | LLM06 | AC-5 | 5.3 | CC5.1 | n/a | n/a |
| Tenant isolation | A01 | LLM08 | SC-4, AC-4 | 8.22 | CC6.1 | Art. 28, 32 | Processor obligations |
| AI controls | A05, A06 | LLM01–LLM10 | SA-, SI- families + NIST AI RMF [7] | 5.23 (cloud), 8.25–8.28 | CC7, CC8 | Art. 22, 35 | Cross-border and sensitive data rules |
| File upload | File handling chapter; A05, A08 | LLM01 (indirect) | SI-3, SI-10 | 8.7, 8.28 | CC6.8 | n/a | n/a |
| Biometric data | Data protection chapter | LLM02 | PT family | 5.34 | P series | Art. 9, 35 | Sensitive data: specific consent, transfer limits [19] |
| Breach response | A09 | n/a | IR-4, IR-6 | 5.24–5.27 | CC7.3–7.5 | Art. 33–34 | Notify the Authority if harm is significant; timing set by regulations [18] |
| Localisation | n/a | LLM02 | n/a | 5.31 (legal requirements) | n/a | Ch. V transfers | Restricted data / CII in-country (reported, **unverified**) [18][21] |

**Notes on the mapping:**

- The control IDs for ISO 27001, SOC 2 and NIST are this agent's own mapping from public summaries. The ISO standard itself is paid.
- ASVS 5.0 restructured its chapters, so the ASVS chapter names above should be confirmed against the 5.0.0 release document before they are used in a formal audit.

---

## 16. MVP must-have vs later

### MVP must-haves (build before the first paying tenant)

1. Shared-schema tenancy with **`FORCE ROW LEVEL SECURITY`**, a restrictive tenant policy, a `NOBYPASSRLS` app role and `SET LOCAL` context.
2. A CI cross-tenant and cross-department test suite covering the API, reports, exports and AI tools.
3. RBAC with the seven tenant roles above plus department and branch scoping. MFA for admins, approvers, auditors and payroll roles.
4. AI assistant limits:
   - Read-only, RLS-bound access.
   - Typed tool allow-list.
   - No Restricted fields.
   - Human approval for every outbound action.
   - Redacted prompt and SQL logging.
   - A per-tenant "external LLM data" setting, defaulting to aggregates only.
5. Field-level envelope encryption for salary, bank details and NID. Biometric templates never enter the MIS database.
6. A secret manager for connector credentials, with read-only integration users and minimum OAuth scopes.
7. A hardened upload pipeline (reject macros, zip-bomb caps, XXE off, antivirus) and **formula-injection neutralisation on all exports**.
8. An append-only, hash-chained audit log with a daily off-database anchor.
9. Maker-checker for report publication, manual overrides, payroll exports and role grants.
10. Encrypted backups with WAL/PITR, one immutable or off-site copy, and a **monthly tested restore**. RPO ≤ 24 h, RTO ≤ 8 h.
11. TLS everywhere and encryption at rest.
12. Per-tenant, per-class retention settings with a purge job, and tenant offboarding through crypto-shredding.
13. Bangladesh launch pack:
    - Counsel review of Act 63/2026.
    - DPA template.
    - Biometric consent text and a DPIA template.
    - In-country hosting option.

### Later (mid-size and enterprise)

- Database-per-tenant and dedicated or on-premises tiers, with an outbound-only connector agent.
- A SIEM, WORM log storage and anomaly detection (unusual exports, off-hours access).
- An HSM or customer-managed keys (BYOK) for enterprise.
- Single sign-on (SAML/OIDC) with the customer's identity provider, and SCIM provisioning.
- Fine-grained attribute-based access control (ABAC) policy engine (for example OPA/Cedar), plus an access-review campaign for periodic recertification.
- A RAG/vector store with tenant-filtered retrieval, plus an automated LLM red-team evaluation suite (the OWASP LLM 2026 and Agentic Top 10 checklists).
- PITR with RPO ≤ 15 min and a hot standby for an RTO ≤ 1 h tier.
- SOC 2 Type II or ISO 27001 certification, once there are enterprise customers to justify the cost.
- A data subject request portal: access, rectification, erasure, portability.

---

## Sources

All accessed 2026-12-22. "Fetched" means the page was retrieved and read in this research session. "Search result" means only the search-engine summary or title was seen. "Not re-fetched" means it is a well-known official URL cited for general reference that was not retrieved in this session.

| # | Title | URL | Access |
|---|---|---|---|
| 1 | OWASP Top 10:2025 | https://top10.owasp.org/2025 | Fetched |
| 2 | OWASP Application Security Verification Standard (ASVS 5.0.0, 30 May 2025) | https://asvs.owasp.org/ | Fetched |
| 3 | OWASP Top 10 for LLM Applications 2025 (GenAI Security Project) | https://genai.owasp.org/llm-top-10/ | Fetched |
| 4 | PostgreSQL Documentation: Row Security Policies (current = v19) | https://www.postgresql.org/docs/current/ddl-rowsecurity.html | Fetched |
| 5 | NIST SP 800-63-4, Digital Identity Guidelines (final, July 2025) | https://csrc.nist.gov/pubs/sp/800/63/4/final | Fetched |
| 6 | NIST SP 800-53 Rev. 5, Security and Privacy Controls | https://csrc.nist.gov/pubs/sp/800/53/r5/upd1/final | Not re-fetched |
| 7 | NIST AI Risk Management Framework | https://www.nist.gov/itl/ai-risk-management-framework | Not re-fetched |
| 8 | AWS KMS Developer Guide: AWS KMS cryptography essentials (envelope encryption) | https://docs.aws.amazon.com/kms/latest/developerguide/kms-cryptography.html | Fetched |
| 9 | Microsoft Learn: Security in Power BI embedded analytics (updated 2026-11-20) | https://learn.microsoft.com/en-us/power-bi/developer/embedded/embedded-row-level-security | Fetched |
| 10 | Apache Superset discussion #36975: Superset Embedded SDK (guest token RLS clause) | https://github.com/apache/superset/discussions/36975 | Search result |
| 11 | OWASP Community: CSV Injection | https://community.owasp.org/attacks/CSV_Injection | Fetched |
| 12 | OWASP Cheat Sheet Series: File Upload | https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html | Not re-fetched |
| 13 | ISO/IEC 27001:2022 Information security management systems | https://www.iso.org/standard/27001 | Not re-fetched |
| 14 | AICPA: SOC 2, SOC for Service Organizations: Trust Services Criteria | https://www.aicpa-cima.com/topic/audit-assurance/audit-and-assurance-greater-than-soc-2 | Not re-fetched |
| 15 | GDPR Art. 5: Principles relating to processing of personal data | https://gdpr-info.eu/art-5-gdpr/ | Not re-fetched |
| 16 | Laws of Bangladesh (official): ব্যক্তিগত উপাত্ত সুরক্ষা আইন, ২০২৬ (act-1692) | http://bdlaws.minlaw.gov.bd/act-1692.html | Fetched; Bengali text rendered garbled. Page exists. |
| 17 | Laws of Bangladesh (official PDF): Act No. 63 of 2026 | https://bdlaws.minlaw.gov.bd/upload/act/2026-04-30-15-42-43-Act-No.-63-of-2026.pdf | Fetched (binary; text not extracted) |
| 18 | Cybersecurity Database: Personal Data Protection Act 2026 (Bangladesh) | https://www.cybersecuritydatabase.org/en/documents/bd-personal-data-protection-act-2026/ | Fetched |
| 19 | Securiti: An Overview of Bangladesh's Personal Data Protection Act, 2026 (29 Jun 2026) | https://securiti.ai/bangladesh-personal-data-protection-act-overview/ | Fetched (vendor/secondary) |
| 20 | SCL Insights: The Personal Data Protection Ordinance 2025: What Every Bangladeshi Business Must Do (23 Apr 2026) | https://bd-scl.com/insights/personal-data-protection-ordinance-2025-compliance.html | Fetched (law-firm secondary) |
| 21 | Omnistra: Is Bangladesh's Data Protection Law Already in Force? | https://www.omnistra.io/blog/bangladesh-data-protection-law-in-force | Fetched (blog; self-declared uncertain) |
| 22 | Cybersecurity Database: Bangladesh Cyber Security Act 2026 (Act No. 81 of 2026) | https://www.cybersecuritydatabase.org/en/documents/bd-cyber-security-act-2026/ | Fetched |
| 23 | Laws of Bangladesh (official): Cyber Security Act 2026 (act-1710) | https://bdlaws.minlaw.gov.bd/act-1710.html | Not fetched (link from [22]) |
| 24 | The Business Standard: Govt issues gazettes of 2 landmark ordinances on data protection, governance | https://www.tbsnews.net/node/1281356 | Search result |
| 25 | NIST SP 800-34 Rev. 1, Contingency Planning Guide for Federal Information Systems | https://csrc.nist.gov/pubs/sp/800/34/r1/upd1/final | Not re-fetched |
| 26 | Superset notifications archive: "[5.0] Guest token RLS not working" | https://go.mail-archive.com/notifications@superset.apache.org/msg235519.html | Search result (community report) |
