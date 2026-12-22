"""Report calculations and Excel output. Deterministic: Decimal arithmetic, no AI, no rounding until display.

Rules that matter to management:
- A branch without an accepted file for the day is MISSING, never 0.
- Month-to-date sums only accepted days, and shows how many days each branch reported.
- Every figure is traceable to its submission (file, sha256, mapping version) on the Sources sheet.
"""
import calendar
import datetime as dt
import io
from decimal import ROUND_HALF_UP, Decimal

import xlsxwriter

CENT, TENTH = Decimal("0.01"), Decimal("0.1")


def _money(x: Decimal | None) -> str | None:
    return None if x is None else str(x.quantize(CENT, ROUND_HALF_UP))


def sales_flash(cur, report_type: str, business_date: dt.date, amount_field: str = "amount") -> dict:
    cur.execute("SELECT id, name, fields FROM report_types WHERE code = %s", (report_type,))
    rt = cur.fetchone()
    if not rt:
        raise ValueError("Unknown report type")
    if not any(f["name"] == amount_field and f.get("type") in ("number", "integer") for f in rt["fields"]):
        raise ValueError(f"Report type has no numeric field '{amount_field}'")
    month_start = business_date.replace(day=1)
    days_in_month = calendar.monthrange(business_date.year, business_date.month)[1]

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
    cur.execute("SELECT id, code, name FROM branches ORDER BY code")
    branches = cur.fetchall()
    cur.execute("SELECT branch_id, amount FROM targets WHERE month = %s", (month_start,))
    targets = {r["branch_id"]: r["amount"] for r in cur.fetchall()}

    rows, sum_today, sum_mtd, sum_target, sum_mtd_target, reported = [], Decimal(0), Decimal(0), Decimal(0), Decimal(0), 0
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
        mtd_target = (target * business_date.day / days_in_month) if target is not None else None
        achievement = (mtd / mtd_target * 100).quantize(TENTH, ROUND_HALF_UP) if mtd_target else None
        sum_mtd += mtd
        if target is not None:
            sum_target += target
            sum_mtd_target += mtd_target
        rows.append({"branch_code": b["code"], "branch_name": b["name"], "day_status": day_status,
                     "today": _money(day_amount), "mtd": _money(mtd), "days_reported": len(days),
                     "target": _money(target), "mtd_target": _money(mtd_target),
                     "achievement_pct": None if achievement is None else str(achievement)})

    total_ach = (sum_mtd / sum_mtd_target * 100).quantize(TENTH, ROUND_HALF_UP) if sum_mtd_target else None
    summary = {
        "title": f"{rt['name']} — flash report", "report_type": report_type, "business_date": business_date.isoformat(),
        "amount_field": amount_field, "days_elapsed": business_date.day, "days_in_month": days_in_month,
        "branches_reported": reported, "branches_total": len(branches), "rows": rows,
        "total": {"today": _money(sum_today), "mtd": _money(sum_mtd), "target": _money(sum_target),
                  "mtd_target": _money(sum_mtd_target), "achievement_pct": None if total_ach is None else str(total_ach)},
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
               "Achievement %"]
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
    ws.write_string(r + 2, 0, "MISSING = no file received; NOT ACCEPTED = file has errors or its format is not set up. "
                              "Neither is counted as zero. MTD target = monthly target × days elapsed ÷ days in month.", note)
    ws.set_column(0, 0, 12)
    ws.set_column(1, 1, 24)
    ws.set_column(2, 7, 15)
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
