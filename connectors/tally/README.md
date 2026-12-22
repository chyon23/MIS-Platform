# Tally agent

Sends a branch's daily **sales vouchers** and **closing stock** from TallyPrime to MIS Platform, every day,
without anyone exporting Excel files. It only reads from Tally; it never changes anything there.

```
Tally PC                                              MIS server
TallyPrime (XML server, port 9000)  <- tally_agent.py -> /api/connector/submissions (API key)
                                       outbox/ if offline        -> same checks, reports, reconciliation
```

## In MIS (admin, once per Tally PC)

1. Setup tab > Connectors > **Create Tally report types** (makes `tally_sales` and `tally_stock`).
2. Create a key: a name (e.g. "Gulshan Tally PC"), the branch, and what it may send. **Copy the key now**: it is shown once.
3. Optional: in Setup, set who sends each Tally report, add KPIs on `tally_sales`, or a reconciliation
   (e.g. `tally_sales` vs bank deposits).

## On the Tally PC

1. Install Python 3.10 or newer (python.org; tick "Add to PATH"). No other packages are needed.
2. Copy `tally_agent.py` and `tally_agent.ini.example` to a folder, e.g. `C:\mis-agent\`.
3. Rename `tally_agent.ini.example` to `tally_agent.ini` and fill in the MIS address (ending in `/api`) and the key.
4. In TallyPrime: **F1 Help > Settings > Connectivity**: set "TallyPrime acts as" to **Server** (or Both), port **9000**.
   Keep the company open in Tally when the agent runs.
5. Test:
   ```powershell
   cd C:\mis-agent
   python tally_agent.py check
   python tally_agent.py run --dry-run
   ```
   `check` must say `Tally: OK` and `MIS: reachable, key OK`. The dry run prints the CSV it would send: compare
   a few lines with Tally's Day Book and Stock Summary before going live.
6. Send for real: `python tally_agent.py run`
7. Schedule it: Windows Task Scheduler > Create Basic Task > daily, after closing time (e.g. 21:30) >
   Start a program: `python`, arguments `tally_agent.py run`, start in `C:\mis-agent`. Add a second run later at
   night: anything that could not be sent (no internet, power cut) waits in `outbox\` and goes with the next run.

Another day: `python tally_agent.py run --date 2026-12-21`.

## What is sent

| Report | Columns | Notes |
|---|---|---|
| `tally_sales` | voucher_no, party, amount | Vouchers whose type counts as Sales in Tally, for that date. Amount is sent as a positive number; credit notes (returns) are not included. |
| `tally_stock` | item, closing_qty, closing_value | Every stock item's closing balance on that date. Negative stock is kept negative so MIS can flag it. |

## Troubleshooting

| Message | What to do |
|---|---|
| `Cannot reach Tally at ...` | Tally closed, company not loaded, or Connectivity not set to Server on that port |
| `MIS: not reachable` | Internet down or wrong `url` in the .ini (it must end in `/api`). Files wait in `outbox\` |
| `401` | Wrong key, or the key was revoked in MIS: create a new one |
| `403` | The key is not allowed to send that report: edit the key's report list (create a new key) |
| File moved to `failed\` | MIS refused it; open the CSV and the Status board in MIS to see why |

## Limits (be aware)

- Built and tested against Tally's documented XML format with sample responses and a stand-in Tally server.
  **It has not yet been run against a real TallyPrime installation**: do the dry-run comparison in step 5 at the
  first customer, and report any difference so the parser can be adjusted.
- One Tally company per key. A company that keeps several branches in one Tally (cost centres or godowns)
  needs an extension: tell us how they record branches.
- The `.ini` file holds the key: keep the folder private on that PC.
