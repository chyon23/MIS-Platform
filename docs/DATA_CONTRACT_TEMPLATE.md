# Data agreement: what MIS Platform receives from [Company]

One page per data source. The customer's IT and business owner sign it before any data is sent; any change needs a
new version of this page. Fill in the [brackets].

| | |
|---|---|
| Company | [name] |
| Source system | [e.g. SAP S/4HANA 2023, TallyPrime 4.1, in-house SQL Server] |
| How it is collected | [export file to a folder / read-only API user / read-only database login on views or a replica] |
| Where the agent runs | [machine name, location; or "no agent: scheduled export by email"] |
| Agent's MIS key | [key name in MIS Setup; branch or all branches] |
| Version, date | [v1, YYYY-MM-DD] |

## Data sent

| Report in MIS | Fields (only these) | Level of detail | How often, by when | Business date |
|---|---|---|---|---|
| [sales] | [branch, voucher_no, party, amount] | [one row per invoice / daily total per branch] | [daily, 06:00] | [previous day, Asia/Dhaka] |
| [stock] | [branch, item, closing_qty, closing_value] | [per item per branch] | [daily, 06:00] | [previous day] |
| [headcount] | [branch, department, headcount] | [totals only, no names or IDs] | [monthly, 1st] | [last day of month] |

## Not sent

[e.g. customer names and phone numbers, salaries, national ID numbers, bank details]. The agent's query, API call
or export does not select them. If a file includes them anyway, MIS stores only the fields above as figures, but the
raw file is kept until its retention period ends (shorter periods can be set in Setup): [contact] fixes the export.

## Access given

| | |
|---|---|
| Login / API user | [mis_ro], read-only, allowed from [agent host] only |
| Rights | [SELECT on reporting.v_sales_daily, reporting.v_stock] / [OData services X, Y, read only] |
| Tested at onboarding | INSERT, UPDATE and DROP with this login fail: [date, by whom] |
| Query files and hashes | [queries\sales.sql = sha256 ...] |

## Kept, deleted, stopped

- MIS keeps the data for [the subscription / N months]; uploaded files are kept for [N days] (Setup > retention).
- On leaving, [Company] gets all its data as one file, then it is deleted from MIS ([OPERATIONS.md](../OPERATIONS.md)).
- [Company] can stop the agent, lock the login, or ask us to revoke the key at any time.

## Contacts and sign-off

| Role | Name | Signature, date |
|---|---|---|
| [Company] business owner of the data | | |
| [Company] IT / database administrator | | |
| MIS Platform | | |
