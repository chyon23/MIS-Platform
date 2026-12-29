# Connector pipeline (one page)

How data from a customer's system reaches MIS. Every channel (agent, file upload, email, message) ends in the same
checks, versions and approval; this page covers the agent channel.

```
agent (customer network) ──HTTPS──> POST /api/connector/submissions ──> manifest check ──> per-branch receipt
                                     X-API-Key (upload-only)            mapping, validation, version, KPIs, approval
agent ──HTTPS──> POST /api/connector/heartbeat  (after every run: worked / error)
```

## Upload: `POST /api/connector/submissions` (multipart form)

| Field | Required | Meaning |
|---|---|---|
| `report_type` | yes | a report type the key may send |
| `business_date` | yes | the day the figures belong to (`YYYY-MM-DD`, see Business date below) |
| `file` | yes | CSV (UTF-8) or Excel |
| `idempotency_key` | recommended | same key + same content = the first receipt again; same key + other content = 409 |
| `sha256` | recommended | of the file as sent; a mismatch is refused (422) |
| `row_count` | recommended | data rows in the CSV; a mismatch is refused |
| `control_field`, `control_total` | recommended | a number column and its total; a mismatch (> 0.005) is refused |
| `agent_version` | optional | shown in Setup |

**Key types.** A branch key sends for its one branch. A company key ("All branches") needs a `branch` column with the
MIS branch codes; each branch's rows become that branch's submission, all in one transaction (an unknown branch code
refuses the whole file). The idempotency key is applied per branch.

**Receipt.** Branch key: `{id, sha256, processing, duplicate, ...}`. Company key: `{submissions: [...], duplicate}`.
`201` = new, `200` = repeat (the first receipt). `401` bad key, `403` report type not allowed, `409` key reused for
other data, `422` file refused (manifest mismatch, unknown branch, bad file). An agent retries only on no answer,
`408`, `429` and `5xx`; any other `4xx` goes to its `failed/` folder for a person to look at.

## Run report: `POST /api/connector/heartbeat` (JSON)

`{"ok": true}` or `{"ok": false, "error": "Cannot reach Tally"}`, plus `agent_version`. Setup shows each agent's
version, last run and error. A key with no successful upload or run for `silent_hours` (default 26) is flagged
"Silent", and the company's admins get one email per silence.

## Business date and late data

- The business date is the customer's local day in **Asia/Dhaka** (UTC+6, no daylight saving). The agent decides
  it (default: yesterday, `days_back = 1`), never the server clock.
- Late or corrected data: send the day again. A changed file becomes a new version of that branch's day; the old
  one is kept, and reports built later use the newest. A file identical to one already received is not counted twice.
- A day corrected after its report was sent: the MIS officer builds the report again; the new version shows what
  changed and goes out marked REVISED after approval.

## Security

Outbound HTTPS only, from the customer's side. Keys are upload-only, scoped to listed report types and one branch
(or the company), stored hashed, revocable at once, and audited on every use. MIS can never send an agent a query or
a command. Rotation: create a new key, switch the agent, then revoke the old one (both work in between).
Short-lived tokens: at the start of a run the agent swaps its key for a 30-minute token (`POST /connector/token`)
and uploads with that, so the key itself crosses the network once per run. Revoking the key stops its tokens at once.
Agents older than this, and servers older than this, fall back to sending the key.
Once every agent of a server is 1.1 (general) / 1.2 (Tally) or newer, set `CONNECTOR_TOKEN_ONLY=true`: the key alone
is then refused for uploads and heartbeats, and is used only to get a token.
Not yet: request signing and mTLS (planned for enterprise customers).
