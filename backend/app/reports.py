"""Report calculations and Excel output. Deterministic: Decimal arithmetic, no AI, no rounding until display.

Rules that matter to management:
- A branch without an accepted file for the day is MISSING, never 0.
- Month-to-date sums only accepted days, and shows how many days each branch reported.
- Every figure is traceable to its submission (file, sha256, mapping version) on the Sources sheet.
"""
import calendar
import datetime as dt
import html
import io
import os
from decimal import ROUND_HALF_UP, Decimal

import httpx
import xlsxwriter

CENT, TENTH = Decimal("0.01"), Decimal("0.1")


def _money(x: Decimal | None) -> str | None:
    return None if x is None else str(x.quantize(CENT, ROUND_HALF_UP))


def pace(mtd: Decimal, target: Decimal | None, day: int, days_in_month: int) -> tuple[Decimal | None, Decimal | None]:
    """(month-end amount at the pace so far, amount needed per remaining day to reach the target).
    day and days_in_month are selling days: the company's weekly days off and holidays are left out."""
    projected = mtd * days_in_month / day if day else mtd
    if target is None:
        return projected, None
    left = days_in_month - day
    return projected, (max(target - mtd, Decimal(0)) / left if left else None)


def selling_days(cur, month_start: dt.date, days_in_month: int) -> list[dt.date]:
    """The month's days minus the company's weekly days off and holidays. A month with none left counts every day."""
    cur.execute("SELECT weekly_off FROM tenant_settings")
    off = set((cur.fetchone() or {}).get("weekly_off") or [])
    month_end = month_start + dt.timedelta(days=days_in_month - 1)
    cur.execute("SELECT day FROM holidays WHERE day BETWEEN %s AND %s", (month_start, month_end))
    closed = {r["day"] for r in cur.fetchall()}
    days = [month_start + dt.timedelta(days=i) for i in range(days_in_month)]
    return [d for d in days if d.isoweekday() not in off and d not in closed] or days


def sales_flash(cur, report_type: str, business_date: dt.date, amount_field: str = "amount") -> dict:
    cur.execute("SELECT id, name, fields FROM report_types WHERE code = %s", (report_type,))
    rt = cur.fetchone()
    if not rt:
        raise ValueError("Unknown report type")
    if not any(f["name"] == amount_field and f.get("type") in ("number", "integer") for f in rt["fields"]):
        raise ValueError(f"Report type has no numeric field '{amount_field}'")
    month_start = business_date.replace(day=1)
    days_in_month = calendar.monthrange(business_date.year, business_date.month)[1]
    selling = selling_days(cur, month_start, days_in_month)
    sold_days = sum(1 for d in selling if d <= business_date)  # selling days so far, today included

    # The latest file per branch and day decides that day: if it was rejected, the day has no accepted data.
    cur.execute("""SELECT DISTINCT ON (s.branch_id, s.business_date)
                          s.id, s.branch_id, s.business_date, s.processing, s.original_name, s.sha256,
                          s.received_at, m.version AS mapping_version
                     FROM submissions s LEFT JOIN mappings m ON m.id = s.mapping_id
                    WHERE s.report_type_id = %s AND s.business_date BETWEEN %s AND %s
                    ORDER BY s.branch_id, s.business_date, s.received_at DESC""",
                (rt["id"], month_start, business_date))
    latest = {(r["branch_id"], r["business_date"]): r for r in cur.fetchall()}
    accepted = [r for r in latest.values() if r["processing"] == "accepted"]
    cur.execute("SELECT submission_id, coalesce(sum((data->>%s)::numeric), 0) AS total, count(*) AS rows"
                " FROM submission_rows WHERE submission_id = ANY(%s) GROUP BY submission_id",
                (amount_field, [r["id"] for r in accepted]))
    totals = {r["submission_id"]: r for r in cur.fetchall()}
    cur.execute("SELECT id, code, name FROM branches b WHERE (SELECT expected_branches IS NULL"
                " OR b.id = ANY(expected_branches) FROM report_types WHERE id = %s) ORDER BY code", (rt["id"],))
    branches = cur.fetchall()
    cur.execute("SELECT branch_id, amount FROM targets WHERE month = %s", (month_start,))
    targets = {r["branch_id"]: r["amount"] for r in cur.fetchall()}

    rows, sum_today, sum_mtd, sum_target, sum_mtd_target, reported = [], Decimal(0), Decimal(0), Decimal(0), Decimal(0), 0
    sum_mtd_targeted = Decimal(0)  # sales of branches that have a target: the only fair numerator for the total %
    for b in branches:
        today = latest.get((b["id"], business_date))
        if today and today["processing"] == "accepted":
            day_status, day_amount = "accepted", totals.get(today["id"], {"total": Decimal(0)})["total"]
            sum_today += day_amount
            reported += 1
        else:
            day_status, day_amount = ("not_accepted" if today else "missing"), None
        days = [r for r in accepted if r["branch_id"] == b["id"]]
        mtd = sum((totals[r["id"]]["total"] for r in days if r["id"] in totals), Decimal(0))
        target = targets.get(b["id"])
        mtd_target = (target * sold_days / len(selling)) if target is not None else None
        achievement = (mtd / mtd_target * 100).quantize(TENTH, ROUND_HALF_UP) if mtd_target else None
        projected, need = pace(mtd, target, sold_days, len(selling))
        sum_mtd += mtd
        if target is not None:
            sum_target += target
            sum_mtd_target += mtd_target
            sum_mtd_targeted += mtd
        rows.append({"branch_code": b["code"], "branch_name": b["name"], "day_status": day_status,
                     "today": _money(day_amount), "mtd": _money(mtd), "days_reported": len(days),
                     "target": _money(target), "mtd_target": _money(mtd_target),
                     "achievement_pct": None if achievement is None else str(achievement),
                     "projected": _money(projected), "need_per_day": _money(need)})

    t_projected = pace(sum_mtd, None, sold_days, len(selling))[0]  # month-end sales: every branch
    t_need = pace(sum_mtd_targeted, sum_target, sold_days, len(selling))[1] if sum_mtd_target else None
    total_ach = (sum_mtd_targeted / sum_mtd_target * 100).quantize(TENTH, ROUND_HALF_UP) if sum_mtd_target else None
    summary = {
        "title": f"{rt['name']} — flash report", "report_type": report_type, "business_date": business_date.isoformat(),
        "amount_field": amount_field, "days_elapsed": business_date.day, "days_in_month": days_in_month,
        "selling_days_elapsed": sold_days, "selling_days": len(selling),
        "branches_reported": reported, "branches_total": len(branches), "rows": rows,
        "total": {"today": _money(sum_today), "mtd": _money(sum_mtd), "target": _money(sum_target),
                  "mtd_target": _money(sum_mtd_target), "achievement_pct": None if total_ach is None else str(total_ach),
                  "projected": _money(t_projected), "need_per_day": _money(t_need),
                  # the same pace over the branches that have a target, to set against the total target
                  "projected_targeted": _money(pace(sum_mtd_targeted, None, sold_days, len(selling))[0])
                  if sum_mtd_target else None},
        "headline": (f"Today: {_money(sum_today)}   MTD: {_money(sum_mtd)}   "
                     f"Achievement: {'—' if total_ach is None else total_ach}%"),
    }
    code = {b["id"]: b["code"] for b in branches}
    inputs = [{"submission_id": str(r["id"]), "branch": code.get(r["branch_id"]), "date": r["business_date"].isoformat(),
               "file": r["original_name"], "sha256": r["sha256"], "received_at": r["received_at"].isoformat(),
               "mapping_version": r["mapping_version"], "rows": totals.get(r["id"], {"rows": 0})["rows"]}
              for r in sorted(accepted, key=lambda r: (code.get(r["branch_id"]) or "", r["business_date"]))]
    return {"summary": summary, "inputs": inputs}


DAY_LABEL = {"missing": "MISSING", "not_accepted": "NOT ACCEPTED"}


def flash_xlsx(summary: dict, inputs: list, version: int, generated_at: dt.datetime) -> bytes:
    """All text goes through write_string, so a branch or file name starting with '=' is never a formula."""
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    bold = wb.add_format({"bold": True})
    title = wb.add_format({"bold": True, "font_size": 14})
    head = wb.add_format({"bold": True, "bg_color": "#E3F0F1", "border": 1, "text_wrap": True})
    money = wb.add_format({"num_format": "#,##0.00", "border": 1})
    money_b = wb.add_format({"num_format": "#,##0.00", "border": 1, "bold": True})
    pct = wb.add_format({"num_format": "0.0\"%\"", "border": 1})
    cell = wb.add_format({"border": 1})
    alert = wb.add_format({"border": 1, "bold": True, "font_color": "#B42318", "bg_color": "#FDECEA"})
    note = wb.add_format({"italic": True, "font_color": "#5F6B76"})

    def num(ws, r, c, value, fmt=money):
        if value is None:
            ws.write_string(r, c, "—", cell)
        else:
            ws.write_number(r, c, float(Decimal(value)), fmt)

    ws = wb.add_worksheet("Flash")
    ws.write_string(0, 0, summary["title"], title)
    ws.write_string(1, 0, f"Business date: {summary['business_date']}   Day {summary['days_elapsed']} of "
                          f"{summary['days_in_month']}   Report version {version}   Generated "
                          f"{generated_at:%Y-%m-%d %H:%M} UTC")
    ws.write_string(2, 0, f"Branches reported today: {summary['branches_reported']} of {summary['branches_total']}", bold)
    headers = ["Branch code", "Branch", "Today", "MTD actual", "Days reported", "Monthly target", "MTD target",
               "Achievement %", "Month-end at this pace", "Needed per day to reach target"]
    ws.write_row(4, 0, headers, head)
    r = 5
    for row in summary["rows"]:
        ws.write_string(r, 0, row["branch_code"], cell)
        ws.write_string(r, 1, row["branch_name"], cell)
        if row["day_status"] == "accepted":
            num(ws, r, 2, row["today"])
        else:
            ws.write_string(r, 2, DAY_LABEL[row["day_status"]], alert)
        num(ws, r, 3, row["mtd"])
        ws.write_number(r, 4, row["days_reported"], cell)
        num(ws, r, 5, row["target"])
        num(ws, r, 6, row["mtd_target"])
        num(ws, r, 7, row["achievement_pct"], pct)
        num(ws, r, 8, row.get("projected"))
        num(ws, r, 9, row.get("need_per_day"))
        r += 1
    t = summary["total"]
    ws.write_string(r, 0, "TOTAL", head)
    ws.write_string(r, 1, f"{summary['branches_reported']} of {summary['branches_total']} branches today", head)
    num(ws, r, 2, t["today"], money_b)
    num(ws, r, 3, t["mtd"], money_b)
    ws.write_string(r, 4, "", head)
    num(ws, r, 5, t["target"], money_b)
    num(ws, r, 6, t["mtd_target"], money_b)
    num(ws, r, 7, t["achievement_pct"], pct)
    num(ws, r, 8, t.get("projected"), money_b)
    num(ws, r, 9, t.get("need_per_day"), money_b)
    ws.write_string(r + 2, 0, "MISSING = no file received; NOT ACCEPTED = file has errors or its format is not set up. "
                              "Neither is counted as zero. MTD target = monthly target × days elapsed ÷ days in month. "
                              "Month-end at this pace = MTD ÷ days elapsed × days in month (calendar days).", note)
    ws.set_column(0, 0, 12)
    ws.set_column(1, 1, 24)
    ws.set_column(2, 9, 15)
    ws.freeze_panes(5, 2)

    src = wb.add_worksheet("Sources")
    cols = ["Branch", "Date", "File", "Received at", "Rows", "Mapping version", "SHA-256", "Submission ID"]
    src.write_row(0, 0, cols, head)
    for i, s in enumerate(inputs, start=1):
        for j, v in enumerate([s["branch"], s["date"], s["file"], s["received_at"], s["rows"], s["mapping_version"],
                               s["sha256"], s["submission_id"]]):
            if isinstance(v, int):
                src.write_number(i, j, v, cell)
            else:
                src.write_string(i, j, "" if v is None else str(v), cell)
    src.set_column(0, 1, 12)
    src.set_column(2, 3, 26)
    src.set_column(6, 7, 40)
    wb.close()
    return buf.getvalue()


# ---------- PDF (rendered by the WeasyPrint container from this HTML) ----------

class RendererUnavailable(RuntimeError):
    pass


def _fmt(value: str | None) -> str:
    if value is None:
        return "—"
    whole, _, frac = f"{Decimal(value):,.2f}".partition(".")
    return f"{whole}.{frac}"


PDF_CSS = """
@page { size: A4 landscape; margin: 14mm 12mm 16mm;
        @bottom-left { content: "FOOTER"; font: 7.5pt "Noto Sans", sans-serif; color: #5f6b76; }
        @bottom-right { content: "Page " counter(page) " of " counter(pages); font: 7.5pt "Noto Sans", sans-serif;
                        color: #5f6b76; } }
body { font-family: "Noto Sans", "Noto Sans Bengali", sans-serif; font-size: 9pt; color: #1d232a; }
h1 { font-size: 15pt; margin: 0 0 2mm; } .meta { color: #5f6b76; margin: 0 0 4mm; }
.kpis { display: flex; gap: 8mm; margin: 0 0 5mm; } .kpi b { display: block; font-size: 13pt; }
table { width: 100%; border-collapse: collapse; } th, td { border-bottom: 0.4pt solid #dde2e6; padding: 1.6mm 2mm; }
th { background: #e3f0f1; text-align: left; font-size: 8pt; } td.n, th.n { text-align: right; font-variant-numeric: tabular-nums; }
tr.total td { font-weight: bold; border-top: 1pt solid #1d232a; }
.flag { color: #b42318; font-weight: bold; } .note { color: #5f6b76; font-size: 7.5pt; margin-top: 3mm; }
h2 { font-size: 10pt; margin: 6mm 0 2mm; } .src td { font-size: 7pt; } .hash { font-family: monospace; font-size: 6.5pt; }
"""


def flash_html(summary: dict, inputs: list, version: int, generated_at: dt.datetime, xlsx_sha256: str) -> str:
    e = html.escape  # every value from data is escaped: names can contain anything
    t = summary["total"]
    rows = []
    for r in summary["rows"]:
        today = (f'<td class="n">{_fmt(r["today"])}</td>' if r["day_status"] == "accepted"
                 else f'<td class="n flag">{DAY_LABEL[r["day_status"]]}</td>')
        ach = f'{e(r["achievement_pct"])}%' if r["achievement_pct"] else "—"
        rows.append(f'<tr><td>{e(r["branch_code"])}</td><td>{e(r["branch_name"])}</td>{today}'
                    f'<td class="n">{_fmt(r["mtd"])}</td><td class="n">{r["days_reported"]}</td>'
                    f'<td class="n">{_fmt(r["target"])}</td><td class="n">{_fmt(r["mtd_target"])}</td><td class="n">{ach}</td>'
                    f'<td class="n">{_fmt(r.get("projected"))}</td><td class="n">{_fmt(r.get("need_per_day"))}</td></tr>')
    sources = "".join(
        f'<tr><td>{e(s["branch"] or "")}</td><td>{e(s["date"])}</td><td>{e(s["file"])}</td><td class="n">{s["rows"]}</td>'
        f'<td class="n">{s["mapping_version"] or "—"}</td><td class="hash">{e(s["sha256"])}</td></tr>' for s in inputs)
    total_ach = f'{e(t["achievement_pct"])}%' if t["achievement_pct"] else "—"
    # CSS string, not HTML: built only from a validated code, an ISO date, numbers and a hex hash.
    footer = (f'{summary["report_type"]} {summary["business_date"]} v{version} · generated '
              f'{generated_at:%Y-%m-%d %H:%M} UTC · Excel SHA-256 {xlsx_sha256[:16]}…')
    css = PDF_CSS.replace("FOOTER", footer.replace("\\", "").replace('"', ""))
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head>
<body>
<h1>{e(summary["title"])}</h1>
<p class="meta">Business date {e(summary["business_date"])} · day {summary["days_elapsed"]} of {summary["days_in_month"]} · version {version}</p>
<div class="kpis">
  <div class="kpi">Branches reported<b>{summary["branches_reported"]} of {summary["branches_total"]}</b></div>
  <div class="kpi">Today<b>{_fmt(t["today"])}</b></div>
  <div class="kpi">Month to date<b>{_fmt(t["mtd"])}</b></div>
  <div class="kpi">MTD target<b>{_fmt(t["mtd_target"])}</b></div>
  <div class="kpi">Achievement<b>{total_ach}</b></div>
  <div class="kpi">Month-end at this pace<b>{_fmt(t.get("projected"))}</b></div>
</div>
<table>
<thead><tr><th>Code</th><th>Branch</th><th class="n">Today</th><th class="n">MTD actual</th><th class="n">Days reported</th>
<th class="n">Monthly target</th><th class="n">MTD target</th><th class="n">Achievement</th>
<th class="n">Month-end at this pace</th><th class="n">Needed per day</th></tr></thead>
<tbody>{"".join(rows)}
<tr class="total"><td>TOTAL</td><td>{summary["branches_reported"]} of {summary["branches_total"]} branches today</td>
<td class="n">{_fmt(t["today"])}</td><td class="n">{_fmt(t["mtd"])}</td><td></td><td class="n">{_fmt(t["target"])}</td>
<td class="n">{_fmt(t["mtd_target"])}</td><td class="n">{total_ach}</td><td class="n">{_fmt(t.get("projected"))}</td>
<td class="n">{_fmt(t.get("need_per_day"))}</td></tr></tbody></table>
<p class="note">MISSING = no file received; NOT ACCEPTED = file has errors or its format is not set up. Neither is counted as zero.
MTD target = monthly target × days elapsed ÷ days in month. Month-end at this pace = MTD ÷ days elapsed × days in month.</p>
<h2>Sources</h2>
<table class="src"><thead><tr><th>Branch</th><th>Date</th><th>File</th><th class="n">Rows</th><th class="n">Mapping</th><th>SHA-256</th></tr></thead>
<tbody>{sources}</tbody></table>
</body></html>"""


def render_pdf(html_text: str) -> bytes | None:
    """None when no renderer is configured (PDF is optional); an error when it is configured but down."""
    url = os.environ.get("PDF_RENDERER_URL")
    if not url:
        return None
    try:
        r = httpx.post(f"{url.rstrip('/')}/pdf", content=html_text.encode("utf-8"), timeout=60)
    except httpx.HTTPError as e:
        raise RendererUnavailable(f"PDF renderer not reachable: {e}") from e
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        raise RendererUnavailable(f"PDF renderer failed ({r.status_code}): {r.text[:200]}")
    return r.content
