"""Monthly MIS pack: the owner's month in one approved file.

Month to date up to the chosen day (run it on the last day for the full month):
- each branch: month sales, days reported, target, achievement, month-end at this pace (from the sales flash)
- the people ranking (e.g. DSRs) when the report type has a person field
- reporting discipline: on time, late, missing, sent back
Same rules as the other reports: accepted files only, a missing day is never 0, every figure traceable to its file.
"""
import datetime as dt
import html
import io
from decimal import Decimal

import xlsxwriter

from .ranking import branch_ranking, people_ranking
from .reports import PDF_CSS, sales_flash

TOP = 10


def monthly_pack(cur, report_type: str, business_date: dt.date, amount_field: str = "amount") -> dict:
    flash = sales_flash(cur, report_type, business_date, amount_field)
    s = flash["summary"]
    month_start = business_date.replace(day=1)
    people = people_ranking(cur, business_date, business_date.day)
    ranked = people["people"] if people and people["report_type"] == report_type else []
    discipline = [r for r in branch_ranking(cur, month_start, business_date) if r["expected"]]
    t = s["total"]
    summary = {
        "title": f"{s['title'].split(' — ')[0]} — monthly MIS pack", "report_type": report_type,
        "business_date": business_date.isoformat(), "month": business_date.strftime("%B %Y"),
        "days_elapsed": s["days_elapsed"], "days_in_month": s["days_in_month"],
        "rows": s["rows"], "total": t,
        "people": ranked[:TOP], "people_bottom": ranked[TOP:][-TOP:], "people_count": len(ranked),
        "discipline": [{k: r[k] for k in ("code", "name", "expected", "on_time", "late", "missing", "rejected_files",
                                         "on_time_pct")} for r in discipline],
        "headline": (f"{business_date:%B %Y} to day {s['days_elapsed']}: {t['mtd']}"
                     f"   Achievement: {t['achievement_pct'] or '—'}%   Month-end at this pace: {t['projected'] or '—'}"),
    }
    return {"summary": summary, "inputs": flash["inputs"]}


def _num(v) -> float | None:
    return None if v is None else float(Decimal(str(v)))


def pack_xlsx(summary: dict, inputs: list, version: int, generated_at: dt.datetime) -> bytes:
    """All text goes through write_string, so a name starting with '=' is never a formula."""
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    title = wb.add_format({"bold": True, "font_size": 14})
    head = wb.add_format({"bold": True, "bg_color": "#E3F0F1", "border": 1, "text_wrap": True})
    cell = wb.add_format({"border": 1})
    money = wb.add_format({"num_format": "#,##0.00", "border": 1})
    pct = wb.add_format({"num_format": "0.0", "border": 1})
    note = wb.add_format({"italic": True, "font_color": "#5F6B76"})

    def table(ws, top, headers, rows):
        ws.write_row(top, 0, headers, head)
        for i, row in enumerate(rows, start=top + 1):
            for j, (v, fmt) in enumerate(row):
                if v is None:
                    ws.write_string(i, j, "—", cell)
                elif isinstance(v, str) and fmt is None:
                    ws.write_string(i, j, v, cell)
                else:
                    ws.write_number(i, j, _num(v), fmt or cell)
        ws.set_column(0, 0, 14)
        ws.set_column(1, 1, 24)
        ws.set_column(2, len(headers), 15)

    ws = wb.add_worksheet("Branches")
    ws.write_string(0, 0, summary["title"], title)
    ws.write_string(1, 0, f"{summary['month']}, day {summary['days_elapsed']} of {summary['days_in_month']}   "
                          f"Report version {version}   Generated {generated_at:%Y-%m-%d %H:%M} UTC")
    t = summary["total"]
    table(ws, 3, ["Branch code", "Branch", "Month to date", "Days reported", "Monthly target", "Achievement %",
                  "Month-end at this pace", "Needed per day"],
          [[(r["branch_code"], None), (r["branch_name"], None), (r["mtd"], money), (r["days_reported"], cell),
            (r["target"], money), (r["achievement_pct"], pct), (r.get("projected"), money), (r.get("need_per_day"), money)]
           for r in summary["rows"]]
          + [[("TOTAL", None), ("", None), (t["mtd"], money), ("", None), (t["target"], money),
              (t["achievement_pct"], pct), (t.get("projected"), money), (t.get("need_per_day"), money)]])
    ws.write_string(len(summary["rows"]) + 6, 0, "Accepted files only; a day without one is not counted as zero. "
                    "Achievement = month to date against the pro-rata target.", note)

    if summary["people"]:
        ws = wb.add_worksheet("People")
        rows = summary["people"] + summary["people_bottom"]
        table(ws, 0, ["Rank", "Name", "Branch", "Sales", "Days", "Strike rate %", "Lines per call"],
              [[(p["rank"], cell), (p["name"], None), (p["branch"], None), (p["amount"], money), (p["days"], cell),
                (p["strike_rate"], pct), (p["lines_per_call"], pct)] for p in rows])

    ws = wb.add_worksheet("Discipline")
    table(ws, 0, ["Code", "Branch", "Expected files", "On time", "Late", "Missing", "Sent back", "On time %"],
          [[(r["code"], None), (r["name"], None), (r["expected"], cell), (r["on_time"], cell), (r["late"], cell),
            (r["missing"], cell), (r["rejected_files"], cell), (r["on_time_pct"], pct)] for r in summary["discipline"]])

    src = wb.add_worksheet("Sources")
    table(src, 0, ["Branch", "Date", "File", "Received at", "Rows", "Mapping version", "SHA-256", "Submission ID"],
          [[(s["branch"] or "", None), (s["date"], None), (s["file"], None), (s["received_at"], None), (s["rows"], cell),
            (s["mapping_version"], cell), (s["sha256"], None), (s["submission_id"], None)] for s in inputs])
    wb.close()
    return buf.getvalue()


def pack_html(summary: dict, inputs: list, version: int, generated_at: dt.datetime, xlsx_sha256: str) -> str:
    e = html.escape  # every value from data is escaped: names can contain anything

    def fmt(v):
        return "—" if v is None else f"{Decimal(str(v)):,.2f}"

    def pc(v):
        return "—" if v is None else f"{e(str(v))}%"
    t = summary["total"]
    branches = "".join(
        f'<tr><td>{e(r["branch_code"])}</td><td>{e(r["branch_name"])}</td><td class="n">{fmt(r["mtd"])}</td>'
        f'<td class="n">{r["days_reported"]}</td><td class="n">{fmt(r["target"])}</td><td class="n">{pc(r["achievement_pct"])}</td>'
        f'<td class="n">{fmt(r.get("projected"))}</td><td class="n">{fmt(r.get("need_per_day"))}</td></tr>' for r in summary["rows"])
    people = "".join(
        f'<tr><td class="n">{p["rank"]}</td><td>{e(p["name"])}</td><td>{e(p["branch"])}</td><td class="n">{fmt(p["amount"])}</td>'
        f'<td class="n">{p["days"]}</td><td class="n">{pc(p["strike_rate"])}</td><td class="n">{p["lines_per_call"] or "—"}</td></tr>'
        for p in summary["people"] + summary["people_bottom"])
    if summary["people_bottom"] and summary["people_bottom"][0]["rank"] > len(summary["people"]) + 1:
        top_rows = len(summary["people"])  # mark the ranks left out between the top and bottom lists
        cut = people.split("</tr>")
        people = "</tr>".join(cut[:top_rows]) + '</tr><tr><td class="n">…</td><td colspan="6"></td></tr>' + "</tr>".join(cut[top_rows:])
    discipline = "".join(
        f'<tr><td>{e(r["code"])}</td><td>{e(r["name"])}</td><td class="n">{r["expected"]}</td><td class="n">{r["on_time"]}</td>'
        f'<td class="n">{r["late"]}</td><td class="n">{r["missing"]}</td><td class="n">{r["rejected_files"]}</td>'
        f'<td class="n">{pc(r["on_time_pct"])}</td></tr>' for r in summary["discipline"])
    footer = (f'{summary["report_type"]} {summary["business_date"]} v{version} · generated '
              f'{generated_at:%Y-%m-%d %H:%M} UTC · Excel SHA-256 {xlsx_sha256[:16]}…')
    css = PDF_CSS.replace("FOOTER", footer.replace("\\", "").replace('"', ""))
    people_part = (f"""<h2>People ({summary["people_count"]}; top and bottom {TOP})</h2>
<table><thead><tr><th class="n">#</th><th>Name</th><th>Branch</th><th class="n">Sales</th><th class="n">Days</th>
<th class="n">Strike rate</th><th class="n">Lines per call</th></tr></thead><tbody>{people}</tbody></table>"""
                   if people else "")
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head>
<body>
<h1>{e(summary["title"])}</h1>
<p class="meta">{e(summary["month"])} · day {summary["days_elapsed"]} of {summary["days_in_month"]} · version {version}</p>
<div class="kpis">
  <div class="kpi">Month to date<b>{fmt(t["mtd"])}</b></div>
  <div class="kpi">Monthly target<b>{fmt(t["target"])}</b></div>
  <div class="kpi">Achievement<b>{pc(t["achievement_pct"])}</b></div>
  <div class="kpi">Month-end at this pace<b>{fmt(t.get("projected"))}</b></div>
</div>
<h2>Branches</h2>
<table><thead><tr><th>Code</th><th>Branch</th><th class="n">Month to date</th><th class="n">Days reported</th>
<th class="n">Monthly target</th><th class="n">Achievement</th><th class="n">Month-end at this pace</th><th class="n">Needed per day</th></tr></thead>
<tbody>{branches}<tr class="total"><td>TOTAL</td><td></td><td class="n">{fmt(t["mtd"])}</td><td></td><td class="n">{fmt(t["target"])}</td>
<td class="n">{pc(t["achievement_pct"])}</td><td class="n">{fmt(t.get("projected"))}</td><td class="n">{fmt(t.get("need_per_day"))}</td></tr></tbody></table>
{people_part}
<h2>Reporting discipline</h2>
<table><thead><tr><th>Code</th><th>Branch</th><th class="n">Expected</th><th class="n">On time</th><th class="n">Late</th>
<th class="n">Missing</th><th class="n">Sent back</th><th class="n">On time</th></tr></thead><tbody>{discipline}</tbody></table>
<p class="note">Accepted files only; a day without one is not counted as zero. Achievement = month to date against the
pro-rata target. Month-end at this pace = month to date ÷ days elapsed × days in month (calendar days).
Every figure traces to the files on the Sources sheet of the Excel file.</p>
</body></html>"""
