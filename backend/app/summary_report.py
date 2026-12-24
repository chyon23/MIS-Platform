"""Daily summary report: every KPI of one report type, per branch and in total, for one day.

The report for business models whose daily figure is not "sales vs target" (production, headcount, outlet closing).
Values come from kpi_values (accepted files only); a branch without an accepted file is MISSING, never 0.
"""
import datetime as dt
import html
import io
from decimal import Decimal

import xlsxwriter

from .kpi import current_kpis, kpi_values
from .reports import DAY_LABEL, PDF_CSS


def _plain(d: Decimal | None) -> str | None:
    return None if d is None else format(d.normalize(), "f")


def daily_summary(cur, report_type: str, business_date: dt.date) -> dict:
    cur.execute("SELECT id, name FROM report_types WHERE code = %s", (report_type,))
    rt = cur.fetchone()
    if not rt:
        raise ValueError("Unknown report type")
    kpis = [k for k in current_kpis(cur) if k["report_type"] == report_type]
    if not kpis:
        raise ValueError("No KPIs are defined for this report type")
    values = {k["code"]: kpi_values(cur, k, business_date) for k in kpis}
    status = values[kpis[0]["code"]]["status"]
    cur.execute("SELECT code, name FROM branches WHERE code = ANY(%s) ORDER BY code", (list(status),))
    names = {r["code"]: r["name"] for r in cur.fetchall()}
    rows = [{"branch_code": b, "branch_name": names.get(b, b), "day_status": st,
             **{k["code"]: _plain(values[k["code"]]["branches"].get(b)) for k in kpis}} for b, st in status.items()]
    total = {k["code"]: _plain(values[k["code"]]["total"]) for k in kpis}
    reported = sum(1 for st in status.values() if st == "accepted")
    columns = [{"code": k["code"], "name": k["name"], "unit": k["unit"]} for k in kpis]
    summary = {
        "title": f"{rt['name']} — daily summary", "report_type": report_type, "business_date": business_date.isoformat(),
        "branches_reported": reported, "branches_total": len(status), "columns": columns, "rows": rows, "total": total,
        "kpi_codes": [k["code"] for k in kpis],
        "headline": "   ".join(f"{c['name']}: {total[c['code']] or '—'}{' ' + c['unit'] if c['unit'] else ''}"
                               for c in columns[:3]),
    }
    cur.execute("""SELECT DISTINCT ON (s.branch_id) s.id, b.code, s.original_name, s.sha256, s.received_at,
                          m.version AS mapping_version, s.processing,
                          (SELECT count(*) FROM submission_rows r WHERE r.submission_id = s.id) AS rows
                     FROM submissions s JOIN branches b ON b.id = s.branch_id LEFT JOIN mappings m ON m.id = s.mapping_id
                    WHERE s.report_type_id = %s AND s.business_date = %s
                    ORDER BY s.branch_id, s.received_at DESC""", (rt["id"], business_date))
    inputs = [{"submission_id": str(r["id"]), "branch": r["code"], "date": business_date.isoformat(),
               "file": r["original_name"], "sha256": r["sha256"], "received_at": r["received_at"].isoformat(),
               "mapping_version": r["mapping_version"], "rows": r["rows"]}
              for r in sorted(cur.fetchall(), key=lambda r: r["code"]) if r["processing"] == "accepted"]
    return {"summary": summary, "inputs": inputs}


def summary_xlsx(summary: dict, inputs: list, version: int, generated_at: dt.datetime) -> bytes:
    """All text goes through write_string, so a name starting with '=' is never a formula."""
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    title = wb.add_format({"bold": True, "font_size": 14})
    head = wb.add_format({"bold": True, "bg_color": "#E3F0F1", "border": 1, "text_wrap": True})
    cell = wb.add_format({"border": 1})
    number = wb.add_format({"num_format": "#,##0.00", "border": 1})
    number_b = wb.add_format({"num_format": "#,##0.00", "border": 1, "bold": True})
    alert = wb.add_format({"border": 1, "bold": True, "font_color": "#B42318", "bg_color": "#FDECEA"})
    note = wb.add_format({"italic": True, "font_color": "#5F6B76"})

    def num(ws, r, c, value, fmt=number):
        if value is None:
            ws.write_string(r, c, "—", cell)
        else:
            ws.write_number(r, c, float(Decimal(value)), fmt)

    ws = wb.add_worksheet("Summary")
    ws.write_string(0, 0, summary["title"], title)
    ws.write_string(1, 0, f"Business date: {summary['business_date']}   Report version {version}   "
                          f"Generated {generated_at:%Y-%m-%d %H:%M} UTC   Branches reported: "
                          f"{summary['branches_reported']} of {summary['branches_total']}")
    cols = summary["columns"]
    ws.write_row(3, 0, ["Branch code", "Branch"] + [f"{c['name']} ({c['unit']})" if c["unit"] else c["name"] for c in cols], head)
    r = 4
    for row in summary["rows"]:
        ws.write_string(r, 0, row["branch_code"], cell)
        ws.write_string(r, 1, row["branch_name"], cell)
        for j, c in enumerate(cols, start=2):
            if row["day_status"] == "accepted":
                num(ws, r, j, row[c["code"]])
            else:
                ws.write_string(r, j, DAY_LABEL[row["day_status"]], alert)
        r += 1
    ws.write_string(r, 0, "TOTAL", head)
    ws.write_string(r, 1, f"{summary['branches_reported']} of {summary['branches_total']} branches", head)
    for j, c in enumerate(cols, start=2):
        num(ws, r, j, summary["total"][c["code"]], number_b)
    ws.write_string(r + 2, 0, "MISSING = no file received; NOT ACCEPTED = file has errors or its format is not set up. "
                              "Neither is counted as zero. Totals of % figures are weighted, not averaged.", note)
    ws.set_column(0, 0, 12)
    ws.set_column(1, 1, 24)
    ws.set_column(2, 1 + len(cols), 16)
    ws.freeze_panes(4, 2)

    src = wb.add_worksheet("Sources")
    src.write_row(0, 0, ["Branch", "Date", "File", "Received at", "Rows", "Mapping version", "SHA-256", "Submission ID"], head)
    for i, s in enumerate(inputs, start=1):
        for j, v in enumerate([s["branch"], s["date"], s["file"], s["received_at"], s["rows"], s["mapping_version"],
                               s["sha256"], s["submission_id"]]):
            if isinstance(v, int):
                src.write_number(i, j, v, cell)
            else:
                src.write_string(i, j, "" if v is None else str(v), cell)
    src.set_column(2, 3, 26)
    src.set_column(6, 7, 40)
    wb.close()
    return buf.getvalue()


def summary_html(summary: dict, inputs: list, version: int, generated_at: dt.datetime, xlsx_sha256: str) -> str:
    e = html.escape  # every value from data is escaped: names can contain anything

    def fmt(v):
        return "—" if v is None else f"{Decimal(v):,.2f}"
    cols = summary["columns"]
    head = "".join(f'<th class="n">{e(c["name"])}{" (" + e(c["unit"]) + ")" if c["unit"] else ""}</th>' for c in cols)
    rows = []
    for r in summary["rows"]:
        cells = ("".join(f'<td class="n">{fmt(r[c["code"]])}</td>' for c in cols) if r["day_status"] == "accepted"
                 else "".join(f'<td class="n flag">{DAY_LABEL[r["day_status"]]}</td>' for _ in cols))
        rows.append(f'<tr><td>{e(r["branch_code"])}</td><td>{e(r["branch_name"])}</td>{cells}</tr>')
    total = "".join(f'<td class="n">{fmt(summary["total"][c["code"]])}</td>' for c in cols)
    sources = "".join(
        f'<tr><td>{e(s["branch"] or "")}</td><td>{e(s["file"])}</td><td class="n">{s["rows"]}</td>'
        f'<td class="n">{s["mapping_version"] or "—"}</td><td class="hash">{e(s["sha256"])}</td></tr>' for s in inputs)
    footer = (f'{summary["report_type"]} {summary["business_date"]} v{version} · generated '
              f'{generated_at:%Y-%m-%d %H:%M} UTC · Excel SHA-256 {xlsx_sha256[:16]}…')
    css = PDF_CSS.replace("FOOTER", footer.replace("\\", "").replace('"', ""))
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head>
<body>
<h1>{e(summary["title"])}</h1>
<p class="meta">Business date {e(summary["business_date"])} · version {version} · branches reported
{summary["branches_reported"]} of {summary["branches_total"]}</p>
<table><thead><tr><th>Code</th><th>Branch</th>{head}</tr></thead>
<tbody>{"".join(rows)}<tr class="total"><td>TOTAL</td><td></td>{total}</tr></tbody></table>
<p class="note">MISSING = no file received; NOT ACCEPTED = file has errors or its format is not set up. Neither is counted as zero.
Totals of % figures are weighted by the underlying amounts, not averaged.</p>
<h2>Sources</h2>
<table class="src"><thead><tr><th>Branch</th><th>File</th><th class="n">Rows</th><th class="n">Mapping</th><th>SHA-256</th></tr></thead>
<tbody>{sources}</tbody></table>
</body></html>"""
