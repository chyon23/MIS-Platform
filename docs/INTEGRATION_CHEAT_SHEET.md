# Integration cheat sheet (for sales and IT calls)

**In one line:** we never log in to your systems. A small agent inside your network, or your ERP's own scheduled
export, sends us only the figures you agreed to, over HTTPS, outbound only.

## Four ways, in the order we suggest

| Way | What you give us | What you install | Time to start | Best when |
|---|---|---|---|---|
| 1. Scheduled export | Nothing in your systems; the ERP emails or drops a CSV/Excel each night | Nothing (or our agent to pick up the folder) | Days | Pilot; IT that installs nothing |
| 2. Agent + read-only API | An API user with read rights to named services (SAP OData, Odoo, ERPNext, Dynamics, Zoho) | Our agent on one Windows/Linux machine | 1–3 weeks (your approvals) | ERP has an API; the default once trust exists |
| 3. Agent + read-only database views | A login with SELECT on a few views, ideally on a **read replica** or reporting copy | Our agent | 1–2 weeks | Older or in-house systems with no API |
| 4. TallyPrime | Tally's XML server on the Tally PC | Our Tally agent | A day | Tally users |

Start every customer on way 1 so figures flow in days, while IT approves way 2 or 3.

## What your IT department will ask

| Question | Answer |
|---|---|
| Do you need inbound access or a VPN? | No. The agent connects out on HTTPS (443) to one address. |
| Can the agent change our data? | No. Read-only login or API user, fixed queries pinned by hash, read-only connection. Prove it at onboarding: an INSERT with that login fails. |
| Can you send the agent new queries? | No. It runs only the jobs in its local file; MIS cannot send it a query or a command. |
| Where is our ERP password? | Only on the agent machine, encrypted with Windows DPAPI. We never see it. |
| What do you receive? | Only the fields in the signed data agreement ([template](DATA_CONTRACT_TEMPLATE.md)); can be daily totals instead of raw lines. |
| How do we stop it? | Stop the scheduled task, lock the login, or have us revoke the agent's key (instant). |
| How do you know nothing was lost? | Every file carries a row count, a column total and a hash; MIS refuses a mismatch. Silent agents raise an alert. |
| Is our data kept apart from other customers'? | Yes: every row carries your company, the database refuses others' rows (row-level security), files are stored per company, keys are per company. Tested automatically. |
| Can it run fully on our premises? | Yes, as a paid option: the whole MIS in Docker on your server. Most customers use our cloud plus the agent. |

## Not offered yet

Short-lived tokens, request signing and mTLS for agents; single sign-on (SSO); a dedicated database per customer;
ready adapters for SAP (built when the first SAP customer gives a test system). Details:
[connector pipeline](CONNECTOR_PIPELINE.md), [general agent](../connectors/agent/README.md),
[research](../research/INTEGRATION_ARCHITECTURE.md).
