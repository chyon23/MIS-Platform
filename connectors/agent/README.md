# General agent (any ERP: export file, web API or database views)

For a customer whose ERP is inside their own network and who will not give us access to it. The agent runs on a
machine of theirs, reads only what they allowed, and pushes the agreed report data out to MIS over HTTPS.
For TallyPrime use the [Tally agent](../tally/README.md) instead.

```
Customer network                                                     MIS server
ERP export folder  ─┐
ERP web API (read) ─┼─> mis_agent.py ── outbound HTTPS only ──> /api/connector/submissions
DB views (read)    ─┘      outbox/ while offline                    same checks, versions, approval
```

## What it does and does not do (for the customer's IT)

- Reads only the jobs written in `mis_agent.ini`: an export file, a read-only API call, or a fixed SQL file.
- SQL: only the `.sql` files named in the ini run, each pinned by its sha256 (`sql_sha256`). A changed file is
  refused until IT reviews it and records the new hash with `python mis_agent.py hash FILE.sql`. The text must be
  one `SELECT` (or `WITH ... SELECT`); the connection is opened read-only, with a timeout and a row cap.
  MIS can never send the agent a query or a command.
- Connects out only: HTTPS to the MIS address. No inbound port, no remote shell, no admin rights on the ERP.
- Secrets (`api_key`, `password`, `auth_header`) are encrypted with Windows DPAPI by `python mis_agent.py protect`:
  only this Windows account on this PC can read them. MIS never sees the ERP password.
- Each upload carries a manifest (sha256, row count, column total). MIS refuses a file that does not match, and an
  idempotency key makes a retry return the first receipt instead of counting twice.
- After each run it reports "worked" or the error. MIS Setup shows its health and emails the admins when it has
  sent nothing successfully for 26 hours (changeable per key).
- To stop it: disable the scheduled task. To cut it off: revoke its key in MIS Setup. To restrict it further:
  lock the ERP user, or allow outbound traffic to the MIS host only.

## Give the agent read-only access (the customer's DBA)

Never rely on the agent only running `SELECT`: give it a login that cannot do anything else.

1. A dedicated login used only by the agent, allowed from the agent's host only.
2. `SELECT` on named reporting views, not on tables, and not broad roles (`db_datareader`, `pg_read_all_data`).
3. Views leave out sensitive columns (salary, NID, phone) and can filter rows.
4. Best: point it at a **read replica** or a nightly reporting copy, so a slow query cannot touch production.
5. At onboarding, show that an `INSERT`, `UPDATE` and `DROP` with this login fail, and keep the result.

```sql
-- PostgreSQL
CREATE ROLE mis_ro LOGIN PASSWORD '...';
GRANT USAGE ON SCHEMA reporting TO mis_ro;
GRANT SELECT ON reporting.v_sales_daily TO mis_ro;
-- SQL Server: a custom role with SELECT on the reporting views only
CREATE ROLE mis_reader; GRANT SELECT ON reporting.v_sales_daily TO mis_reader; ALTER ROLE mis_reader ADD MEMBER mis_ro;
-- MySQL
GRANT SELECT ON erp.v_sales_daily TO 'mis_ro'@'agent-host';
```

## Set up

1. In MIS Setup > Connectors: create a key. A branch key sends for one branch; **All branches (company key)** is for
   a central ERP, and then every job's data needs a `branch` column with the MIS branch codes.
2. On the agent machine: Python 3.10+ (and `pip install pyodbc` plus an ODBC driver if a job uses `source = sql`
   with anything other than SQLite).
3. Copy `mis_agent.py` and `mis_agent.ini.example`; rename the example to `mis_agent.ini` and fill it in
   (one `[job:...]` section per report; the example shows all three sources).
4. `python mis_agent.py protect` to encrypt the secrets in the ini.
5. Try: `python mis_agent.py run --dry-run` prints what would be sent; then `python mis_agent.py run`.
6. Schedule `python mis_agent.py run` in Windows Task Scheduler (e.g. 06:00 every day).

## Rotating the key

Create a new key in Setup, put it in the ini (`protect` again), check one run, then revoke the old key. Both work
in between, so there is no gap. Do it every 90 days and when someone with access leaves.
