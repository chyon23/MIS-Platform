"""Stock position report: closing stock per branch, value, low/zero/negative stock, change since last closing.

Same rules as the sales flash: Decimal arithmetic, a branch without an accepted file is MISSING (never zero stock),
and every figure is traceable to its submission. Negative stock is reported as a data problem, never hidden.
"""
import datetime as dt
import html
import io
from collections import defaultdict
from decimal import Decimal

import xlsxwriter

from .parse import code_norm
from .reports import DAY_LABEL, PDF_CSS, _fmt, _money

PREVIOUS_WINDOW_DAYS = 7  # how far back to look for a branch's previous closing
MAX_LIST = 300            # alert rows kept in the summary (the Excel lists them all)


def _latest(cur, rt_id, date_from, date_to):
    cur.execute("""SELECT DISTINCT ON (s.branch_id, s.business_date)
                          s.id, s.branch_id, s.business_date, s.processing, s.original_name, s.sha256,
                          s.received_at, m.version AS mapping_version
                     FROM submissions s LEFT JOIN mappings m ON m.id = s.mapping_id
                    WHERE s.report_type_id = %s AND s.business_date BETWEEN %s AND %s
                    ORDER BY s.branch_id, s.business_date, s.received_at DESC""", (rt_id, date_from, date_to))
    return cur.fetchall()


def _stock_by_sku(cur, submission_ids, sku_field, qty_field) -> dict:
    """{submission_id: {sku_norm: (display code, qty)}}; duplicate lines of one SKU are added together."""
    cur.execute("SELECT submission_id, data->>%s AS sku, (data->>%s)::numeric AS qty FROM submission_rows"
                " WHERE submission_id = ANY(%s)", (sku_field, qty_field, list(submission_ids)))
    out = defaultdict(dict)
    for r in cur.fetchall():
        if r["sku"] is None or r["qty"] is None:
            continue
        key = code_norm(r["sku"])
        code, qty = out[r["submission_id"]].get(key, (r["sku"], Decimal(0)))
        out[r["submission_id"]][key] = (code, qty + r["qty"])
    return out


def stock_position(cur, report_type: str, business_date: dt.date, sku_field: str = "sku", qty_field: str = "qty") -> dict:
    cur.execute("SELECT id, name, fields FROM report_types WHERE code = %s", (report_type,))
    rt = cur.fetchone()
    if not rt:
        raise ValueError("Unknown report type")
    names = {f["name"]: f for f in rt["fields"]}
    if sku_field not in names or names.get(qty_field, {}).get("type") not in ("number", "integer"):
        raise ValueError(f"Report type needs a '{sku_field}' field and a numeric '{qty_field}' field")

    latest = _latest(cur, rt["id"], business_date - dt.timedelta(days=PREVIOUS_WINDOW_DAYS), business_date)
    today = {r["branch_id"]: r for r in latest if r["business_date"] == business_date}
    previous = {}
    for r in sorted((r for r in latest if r["business_date"] < business_date and r["processing"] == "accepted"),
                    key=lambda r: r["business_date"]):
        previous[r["branch_id"]] = r  # the most recent accepted earlier closing wins
    used = [r for r in today.values() if r["processing"] == "accepted"] + list(previous.values())
    stock = _stock_by_sku(cur, [r["id"] for r in used], sku_field, qty_field)

    cur.execute("SELECT code_norm, name, unit_price, reorder_level FROM skus WHERE active")
    master = {r["code_norm"]: r for r in cur.fetchall()}
    cur.execute("SELECT id, code, name FROM branches b WHERE (SELECT expected_branches IS NULL"
                " OR b.id = ANY(expected_branches) FROM report_types WHERE id = %s) ORDER BY code", (rt["id"],))
    branches = cur.fetchall()

    def value_of(items: dict) -> tuple[Decimal, int]:
        total, unpriced = Decimal(0), 0
        for key, (_, qty) in items.items():
            price = (master.get(key) or {}).get("unit_price")
            if price is None:
                unpriced += 1
            else:
                total += qty * price
        return total, unpriced

    rows, alerts = [], []
    totals = {"qty": Decimal(0), "value": Decimal(0), "low": 0, "zero": 0, "negative": 0, "unknown": 0}
    reported = 0
    for b in branches:
        sub = today.get(b["id"])
        if not sub or sub["processing"] != "accepted":
            rows.append({"branch_code": b["code"], "branch_name": b["name"],
                         "day_status": "not_accepted" if sub else "missing"})
            continue
        reported += 1
        items = stock.get(sub["id"], {})
        value, unpriced = value_of(items)
        counts = {"low": 0, "zero": 0, "negative": 0, "unknown": 0}
        for key, (code, qty) in sorted(items.items()):
            m = master.get(key)
            level = m["reorder_level"] if m else None
            kind = ("negative" if qty < 0 else "zero" if qty == 0
                    else "low" if level is not None and qty <= level else None)
            if not m:
                counts["unknown"] += 1
            if kind:
                counts[kind] += 1
                alerts.append({"branch_code": b["code"], "sku": code, "name": m["name"] if m else None,
                               "qty": _money(qty), "reorder_level": _money(level), "kind": kind})
        prev = previous.get(b["id"])
        prev_value = value_of(stock.get(prev["id"], {}))[0] if prev else None
        qty_total = sum((q for _, q in items.values()), Decimal(0))
        rows.append({"branch_code": b["code"], "branch_name": b["name"], "day_status": "accepted",
                     "sku_count": len(items), "qty": _money(qty_total), "value": _money(value), "unpriced": unpriced,
                     **counts, "prev_date": prev["business_date"].isoformat() if prev else None,
                     "value_change": _money(value - prev_value) if prev_value is not None else None})
        totals["qty"] += qty_total
        totals["value"] += value
        for k in counts:
            totals[k] += counts[k]

    order = {"negative": 0, "zero": 1, "low": 2}
    alerts.sort(key=lambda a: (order[a["kind"]], a["branch_code"], a["sku"]))
    summary = {
        "template": "stock_position", "title": f"{rt['name']} — stock position", "report_type": report_type,
        "business_date": business_date.isoformat(), "branches_reported": reported, "branches_total": len(branches),
        "rows": rows, "alerts": alerts[:MAX_LIST], "alerts_total": len(alerts),
        "total": {"qty": _money(totals["qty"]), "value": _money(totals["value"]), "low": totals["low"],
                  "zero": totals["zero"], "negative": totals["negative"], "unknown": totals["unknown"]},
        "headline": (f"Stock value: {_money(totals['value'])}   Low: {totals['low']}   Out of stock: {totals['zero']}   "
                     f"Negative (check data): {totals['negative']}"),
        "all_alerts": alerts,  # removed before storing; used for the files only
    }
    code = {b["id"]: b["code"] for b in branches}
    inputs = [{"submission_id": str(r["id"]), "branch": code.get(r["branch_id"]), "date": r["business_date"].isoformat(),
               "file": r["original_name"], "sha256": r["sha256"], "received_at": r["received_at"].isoformat(),
               "mapping_version": r["mapping_version"], "rows": len(stock.get(r["id"], {}))}
              for r in sorted(used, key=lambda r: (code.get(r["branch_id"]) or "", r["business_date"]))]
    return {"summary": summary, "inputs": inputs}


KIND_LABEL = {"negative": "NEGATIVE (check data)", "zero": "OUT OF STOCK", "low": "LOW"}


def stock_xlsx(summary: dict, inputs: list, version: int, generated_at: dt.datetime) -> bytes:
    """All text through write_string: SKU or branch names starting with '=' are never formulas."""
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    head = wb.add_format({"bold": True, "bg_color": "#E3F0F1", "border": 1, "text_wrap": True})
    cell = wb.add_format({"border": 1})
    num = wb.add_format({"num_format": "#,##0.00", "border": 1})
    num_b = wb.add_format({"num_format": "#,##0.00", "border": 1, "bold": True})
    alert = wb.add_format({"border": 1, "bold": True, "font_color": "#B42318", "bg_color": "#FDECEA"})
    title = wb.add_format({"bold": True, "font_size": 14})
    note = wb.add_format({"italic": True, "font_color": "#5F6B76"})

    def put(ws, r, c, v, fmt=num):
        if v is None:
            ws.write_string(r, c, "—", cell)
        elif isinstance(v, int):
            ws.write_number(r, c, v, cell)
        else:
            ws.write_number(r, c, float(Decimal(v)), fmt)

    ws = wb.add_worksheet("Stock")
    ws.write_string(0, 0, summary["title"], title)
    ws.write_string(1, 0, f"Business date: {summary['business_date']}   Report version {version}   "
                          f"Generated {generated_at:%Y-%m-%d %H:%M} UTC")
    ws.write_string(2, 0, f"Branches reported: {summary['branches_reported']} of {summary['branches_total']}")
    cols = ["Branch code", "Branch", "SKUs", "Total qty", "Stock value", "Unpriced SKUs", "Low", "Out of stock",
            "Negative", "Not in SKU list", "Previous closing", "Value change"]
    ws.write_row(4, 0, cols, head)
    r = 5
    for row in summary["rows"]:
        ws.write_string(r, 0, row["branch_code"], cell)
        ws.write_string(r, 1, row["branch_name"], cell)
        if row["day_status"] != "accepted":
            ws.write_string(r, 2, DAY_LABEL[row["day_status"]], alert)
            for c in range(3, len(cols)):
                ws.write_string(r, c, "", cell)
        else:
            for c, key in enumerate(["sku_count", "qty", "value", "unpriced", "low", "zero", "negative", "unknown"], start=2):
                put(ws, r, c, row[key])
            ws.write_string(r, 10, row["prev_date"] or "—", cell)
            put(ws, r, 11, row["value_change"])
        r += 1
    t = summary["total"]
    ws.write_string(r, 0, "TOTAL", head)
    ws.write_string(r, 1, f"{summary['branches_reported']} of {summary['branches_total']} branches", head)
    ws.write_string(r, 2, "", head)
    put(ws, r, 3, t["qty"], num_b)
    put(ws, r, 4, t["value"], num_b)
    ws.write_string(r, 5, "", head)
    for c, key in enumerate(["low", "zero", "negative", "unknown"], start=6):
        put(ws, r, c, t[key])
    ws.write_string(r + 2, 0, "MISSING / NOT ACCEPTED branches are not counted as zero stock. Stock value uses SKU master "
                              "unit prices; SKUs without a price are counted under Unpriced.", note)
    ws.set_column(0, 0, 12)
    ws.set_column(1, 1, 24)
    ws.set_column(2, 11, 13)
    ws.freeze_panes(5, 2)

    al = wb.add_worksheet("Alerts")
    al.write_row(0, 0, ["Branch", "SKU", "Name", "Closing qty", "Reorder level", "Alert"], head)
    for i, a in enumerate(summary["all_alerts"], start=1):
        al.write_string(i, 0, a["branch_code"], cell)
        al.write_string(i, 1, a["sku"], cell)
        al.write_string(i, 2, a["name"] or "(not in SKU list)", cell)
        put(al, i, 3, a["qty"])
        put(al, i, 4, a["reorder_level"])
        al.write_string(i, 5, KIND_LABEL[a["kind"]], alert if a["kind"] != "low" else cell)
    al.set_column(0, 5, 16)

    src = wb.add_worksheet("Sources")
    src.write_row(0, 0, ["Branch", "Date", "File", "Received at", "SKUs", "Mapping version", "SHA-256", "Submission ID"], head)
    for i, s in enumerate(inputs, start=1):
        for j, v in enumerate([s["branch"], s["date"], s["file"], s["received_at"], s["rows"], s["mapping_version"],
                               s["sha256"], s["submission_id"]]):
            if isinstance(v, int):
                src.write_number(i, j, v, cell)
            else:
                src.write_string(i, j, "" if v is None else str(v), cell)
    src.set_column(0, 7, 18)
    wb.close()
    return buf.getvalue()


def stock_html(summary: dict, inputs: list, version: int, generated_at: dt.datetime, xlsx_sha256: str) -> str:
    e = html.escape
    t = summary["total"]
    rows = []
    for r in summary["rows"]:
        if r["day_status"] != "accepted":
            rows.append(f'<tr><td>{e(r["branch_code"])}</td><td>{e(r["branch_name"])}</td>'
                        f'<td class="flag" colspan="7">{DAY_LABEL[r["day_status"]]}</td></tr>')
            continue
        change = _fmt(r["value_change"]) if r["value_change"] is not None else "—"
        rows.append(f'<tr><td>{e(r["branch_code"])}</td><td>{e(r["branch_name"])}</td><td class="n">{r["sku_count"]}</td>'
                    f'<td class="n">{_fmt(r["value"])}</td><td class="n">{r["low"]}</td><td class="n">{r["zero"]}</td>'
                    f'<td class="n{" flag" if r["negative"] else ""}">{r["negative"]}</td><td class="n">{r["unknown"]}</td>'
                    f'<td class="n">{change}</td></tr>')
    alerts = "".join(
        f'<tr><td>{e(a["branch_code"])}</td><td>{e(a["sku"])}</td><td>{e(a["name"] or "(not in SKU list)")}</td>'
        f'<td class="n">{_fmt(a["qty"])}</td><td class="n">{_fmt(a["reorder_level"])}</td>'
        f'<td class="{"flag" if a["kind"] != "low" else ""}">{KIND_LABEL[a["kind"]]}</td></tr>' for a in summary["alerts"])
    more = (f'<p class="note">{summary["alerts_total"] - len(summary["alerts"])} more alerts are in the Excel file.</p>'
            if summary["alerts_total"] > len(summary["alerts"]) else "")
    sources = "".join(f'<tr><td>{e(s["branch"] or "")}</td><td>{e(s["date"])}</td><td>{e(s["file"])}</td>'
                      f'<td class="hash">{e(s["sha256"])}</td></tr>' for s in inputs)
    footer = (f'{summary["report_type"]} {summary["business_date"]} v{version} · generated '
              f'{generated_at:%Y-%m-%d %H:%M} UTC · Excel SHA-256 {xlsx_sha256[:16]}…')
    css = PDF_CSS.replace("FOOTER", footer.replace("\\", "").replace('"', ""))
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head><body>
<h1>{e(summary["title"])}</h1>
<p class="meta">Business date {e(summary["business_date"])} · version {version}</p>
<div class="kpis">
  <div class="kpi">Branches reported<b>{summary["branches_reported"]} of {summary["branches_total"]}</b></div>
  <div class="kpi">Stock value<b>{_fmt(t["value"])}</b></div>
  <div class="kpi">Low<b>{t["low"]}</b></div>
  <div class="kpi">Out of stock<b>{t["zero"]}</b></div>
  <div class="kpi">Negative (check data)<b>{t["negative"]}</b></div>
</div>
<table><thead><tr><th>Code</th><th>Branch</th><th class="n">SKUs</th><th class="n">Stock value</th><th class="n">Low</th>
<th class="n">Out of stock</th><th class="n">Negative</th><th class="n">Not in SKU list</th><th class="n">Value change</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>
<p class="note">MISSING / NOT ACCEPTED branches are not counted as zero stock. Stock value uses SKU master unit prices.
Value change compares with the branch's previous accepted closing (up to {PREVIOUS_WINDOW_DAYS} days back).</p>
<h2>Alerts</h2>
<table class="src"><thead><tr><th>Branch</th><th>SKU</th><th>Name</th><th class="n">Closing qty</th><th class="n">Reorder level</th><th>Alert</th></tr></thead>
<tbody>{alerts}</tbody></table>{more}
<h2>Sources</h2>
<table class="src"><thead><tr><th>Branch</th><th>Date</th><th>File</th><th>SHA-256</th></tr></thead><tbody>{sources}</tbody></table>
</body></html>"""
