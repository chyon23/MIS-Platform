"""KPI values and threshold alerts. Deterministic: Decimal arithmetic over accepted rows only.

A branch whose file is missing or not accepted has no value (None), never 0, and never triggers a threshold:
missing data is the status board's job, not a fake "sales below target" alert.
"""
import datetime as dt
import operator
from decimal import Decimal

from . import audit
from .notify import send_email
from .reports import sales_flash

OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
Q = Decimal("0.0001")


def current_kpis(cur) -> list[dict]:
    cur.execute("SELECT DISTINCT ON (code) * FROM kpis ORDER BY code, version DESC")
    return cur.fetchall()


def _accepted_rows(cur, report_type: str, business_date: dt.date) -> tuple[dict, dict]:
    """({branch_code: [row data, ...]} for accepted files, {branch_code: day_status} for every expected branch)."""
    cur.execute("""SELECT b.code, s.id, s.processing FROM branches b
                     JOIN report_types rt ON rt.code = %s
                     LEFT JOIN LATERAL (SELECT x.id, x.processing FROM submissions x
                                         WHERE x.branch_id = b.id AND x.report_type_id = rt.id AND x.business_date = %s
                                         ORDER BY x.received_at DESC LIMIT 1) s ON true
                    WHERE rt.expected_branches IS NULL OR b.id = ANY(rt.expected_branches)
                    ORDER BY b.code""", (report_type, business_date))
    latest = cur.fetchall()
    status = {r["code"]: ("accepted" if r["processing"] == "accepted" else "not_accepted" if r["id"] else "missing")
              for r in latest}
    ids = {r["id"]: r["code"] for r in latest if r["processing"] == "accepted"}
    rows = {code: [] for code in ids.values()}
    if ids:
        cur.execute("SELECT submission_id, data FROM submission_rows WHERE submission_id = ANY(%s)", (list(ids),))
        for r in cur.fetchall():
            rows[ids[r["submission_id"]]].append(r["data"])
    return rows, status


def kpi_values(cur, kpi: dict, business_date: dt.date) -> dict:
    """{"branches": {code: Decimal | None}, "total": Decimal | None, "status": {code: day_status}}"""
    if kpi["agg"] == "achievement":
        flash = sales_flash(cur, kpi["report_type"], business_date, kpi["field"])["summary"]
        branches = {r["branch_code"]: (Decimal(r["achievement_pct"]) if r["achievement_pct"] and r["day_status"] == "accepted"
                                       else None) for r in flash["rows"]}
        total = flash["total"]["achievement_pct"]
        return {"branches": branches, "total": Decimal(total) if total else None,
                "status": {r["branch_code"]: r["day_status"] for r in flash["rows"]}}

    rows, status = _accepted_rows(cur, kpi["report_type"], business_date)

    def numbers(data_rows):
        return [Decimal(str(d[kpi["field"]])) for d in data_rows if d.get(kpi["field"]) is not None]

    branches, all_sum, all_count = {}, Decimal(0), 0
    for code, st in status.items():
        if st != "accepted":
            branches[code] = None
            continue
        if kpi["agg"] == "count":
            branches[code] = Decimal(len(rows[code]))
            all_count += len(rows[code])
            continue
        nums = numbers(rows[code])
        all_sum += sum(nums, Decimal(0))
        all_count += len(nums)
        if kpi["agg"] == "sum":
            branches[code] = sum(nums, Decimal(0))
        else:  # avg
            branches[code] = (sum(nums, Decimal(0)) / len(nums)).quantize(Q) if nums else None
    reported = any(st == "accepted" for st in status.values())
    if not reported:
        total = None
    elif kpi["agg"] == "count":
        total = Decimal(all_count)
    elif kpi["agg"] == "sum":
        total = all_sum
    else:
        total = (all_sum / all_count).quantize(Q) if all_count else None
    return {"branches": branches, "total": total, "status": status}


def breaches(threshold: dict, values: dict) -> list[tuple[str, Decimal]]:
    test, limit = OPS[threshold["op"]], threshold["value"]
    if threshold["scope"] == "total":
        return [("TOTAL", values["total"])] if values["total"] is not None and test(values["total"], limit) else []
    return [(code, v) for code, v in values["branches"].items() if v is not None and test(v, limit)]


def check(cur, tenant_id, business_date: dt.date, actor_id=None) -> list[dict]:
    """Record and email new breaches. Re-checking the same day only adds what is new."""
    kpis = {k["code"]: k for k in current_kpis(cur)}
    cur.execute("SELECT * FROM kpi_thresholds WHERE active ORDER BY kpi_code, value")
    cache, new = {}, []
    for th in cur.fetchall():
        kpi = kpis.get(th["kpi_code"])
        if not kpi:
            continue
        if kpi["code"] not in cache:
            cache[kpi["code"]] = kpi_values(cur, kpi, business_date)
        found = []
        for branch, value in breaches(th, cache[kpi["code"]]):
            cur.execute("INSERT INTO kpi_alerts (tenant_id, threshold_id, kpi_id, business_date, branch_code, value)"
                        " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING id",
                        (tenant_id, th["id"], kpi["id"], business_date, branch, value))
            row = cur.fetchone()
            if row:
                found.append({"id": row["id"], "kpi": kpi["code"], "branch": branch, "value": value,
                              "op": th["op"], "limit": th["value"], "severity": th["severity"]})
        if found and th["notify"]:
            unit = f" {kpi['unit']}" if kpi["unit"] else ""
            lines = "\n".join(f"- {a['branch']}: {a['value'].normalize():f}{unit} ({th['op']} {th['value'].normalize():f})"
                              for a in found)
            sent = send_email(list(th["notify"]),
                              f"{'CRITICAL' if th['severity'] == 'critical' else 'Alert'}: {kpi['name']} {business_date}",
                              f"{kpi['name']} crossed its threshold on {business_date}:\n{lines}\n\n"
                              f"{kpi['name']} {business_date} তারিখে সীমা অতিক্রম করেছে।\n")
            cur.execute("UPDATE kpi_alerts SET notified = %s WHERE id = ANY(%s)", (sent, [a["id"] for a in found]))
        for a in found:
            audit.record(cur, tenant_id, actor_id, "kpi.alert", f"kpi_alert:{a['id']}",
                         {"kpi": a["kpi"], "branch": a["branch"], "value": str(a["value"]), "op": a["op"],
                          "limit": str(a["limit"]), "date": str(business_date)})
        new += found
    return new
