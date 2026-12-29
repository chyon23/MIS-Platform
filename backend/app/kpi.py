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
        if not any(r["day_status"] == "accepted" for r in flash["rows"]):
            total = None  # no accepted file that day: a gap, not a 0% day
        t = flash["total"]
        return {"branches": branches, "total": Decimal(total) if total else None,
                "status": {r["branch_code"]: r["day_status"] for r in flash["rows"]},
                "pacing": {"projected": t["projected_targeted"], "target": t["target"], "need_per_day": t["need_per_day"],
                           "days_left": flash["selling_days"] - flash["selling_days_elapsed"]} if total else None}

    rows, status = _accepted_rows(cur, kpi["report_type"], business_date)

    def numbers(data_rows, field=None):
        field = field or kpi["field"]
        return [Decimal(str(d[field])) for d in data_rows if d.get(field) is not None]

    if kpi["agg"] in ("distinct", "per_distinct"):
        # line files (POS): distinct = how many different values (bills); per_distinct = sum(field) / that count
        branches, num_all, den_all = {}, Decimal(0), 0
        for code, st in status.items():
            if st != "accepted":
                branches[code] = None
                continue
            key = kpi["field"] if kpi["agg"] == "distinct" else kpi["denominator"]
            count = len({str(d[key]) for d in rows[code] if d.get(key) is not None})
            num = Decimal(count) if kpi["agg"] == "distinct" else sum(numbers(rows[code]), Decimal(0))
            branches[code] = num if kpi["agg"] == "distinct" else ((num / count).quantize(Q) if count else None)
            num_all += num
            den_all += count  # bill numbers are per branch, so branch counts add up
        if not any(st == "accepted" for st in status.values()):
            total = None
        else:
            total = num_all if kpi["agg"] == "distinct" else ((num_all / den_all).quantize(Q) if den_all else None)
        return {"branches": branches, "total": total, "status": status}

    if kpi["agg"] in ("ratio", "per"):  # sum(field) / sum(denominator) (x 100 for ratio), weighted the same for the total
        scale = 100 if kpi["agg"] == "ratio" else 1
        branches, num_all, den_all = {}, Decimal(0), Decimal(0)
        for code, st in status.items():
            if st != "accepted":
                branches[code] = None
                continue
            num = sum(numbers(rows[code]), Decimal(0))
            den = sum(numbers(rows[code], kpi["denominator"]), Decimal(0))
            branches[code] = (num * scale / den).quantize(Q) if den else None
            num_all += num
            den_all += den
        total = (num_all * scale / den_all).quantize(Q) if den_all else None
        return {"branches": branches, "total": total, "status": status}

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
        if kpi["agg"] == "returns":  # returned amount: the negative lines, shown as a positive figure
            nums = [-n for n in nums if n < 0]
        all_sum += sum(nums, Decimal(0))
        all_count += len(nums)
        if kpi["agg"] in ("sum", "returns"):
            branches[code] = sum(nums, Decimal(0))
        else:  # avg
            branches[code] = (sum(nums, Decimal(0)) / len(nums)).quantize(Q) if nums else None
    reported = any(st == "accepted" for st in status.values())
    if not reported:
        total = None
    elif kpi["agg"] == "count":
        total = Decimal(all_count)
    elif kpi["agg"] in ("sum", "returns"):
        total = all_sum
    else:
        total = (all_sum / all_count).quantize(Q) if all_count else None
    return {"branches": branches, "total": total, "status": status}


MAX_SERIES_DAYS = 92


def series(cur, kpi: dict, start: dt.date, end: dt.date) -> list[tuple[dt.date, dict]]:
    """kpi_values for every day from start to end (inclusive). Missing days stay None, never 0."""
    # shortcut: one kpi_values call per day (a few queries each), fine up to ~92 days; batch it if feeds get slow.
    days = (end - start).days + 1
    if not 0 < days <= MAX_SERIES_DAYS:
        raise ValueError(f"date range must be 1 to {MAX_SERIES_DAYS} days")
    return [(d, kpi_values(cur, kpi, d)) for d in (start + dt.timedelta(n) for n in range(days))]


# ---------- statistical signals (Phase 3, no AI) ----------
# Modified z-score (Iglewicz & Hoaglin): robust to the odd outlier in the history, and easy to explain.
Z_LIMIT = Decimal("3.5")
HISTORY_DAYS = 56
MIN_SAME_WEEKDAY, MIN_ANY_DAY = 4, 7


def _median(xs: list[Decimal]) -> Decimal:
    xs = sorted(xs)
    mid = len(xs) // 2
    return xs[mid] if len(xs) % 2 else (xs[mid - 1] + xs[mid]) / 2


def anomaly(value: Decimal, history: dict[dt.date, Decimal], day: dt.date) -> dict | None:
    """Compare a branch's value with its own past. Same weekday if there are enough of them (shops have weekly
    rhythms), else all recent days. Returns None when normal or when there is too little history to judge."""
    same = [v for d, v in history.items() if d.weekday() == day.weekday()]
    basis, pool = ("same_weekday", same) if len(same) >= MIN_SAME_WEEKDAY else ("recent_days", list(history.values()))
    if len(pool) < (MIN_SAME_WEEKDAY if basis == "same_weekday" else MIN_ANY_DAY):
        return None
    med = _median(pool)
    mad = _median([abs(v - med) for v in pool])
    if mad == 0:
        return None  # history is flat: no spread to measure against
    z = (Decimal("0.6745") * (value - med) / mad).quantize(Decimal("0.1"))
    if abs(z) <= Z_LIMIT:
        return None
    return {"direction": "high" if z > 0 else "low", "z": str(z), "usual": format(med.normalize(), "f"),
            "basis": basis, "points": len(pool)}


def history(cur, kpi: dict, end: dt.date, days: int = HISTORY_DAYS) -> dict[str, dict[dt.date, Decimal]]:
    """{branch_code: {date: value}} for accepted files in the days before `end` (sum, count and avg only)."""
    if kpi["agg"] not in ("sum", "count", "avg"):
        return {}
    cur.execute("""
        WITH latest AS (
            SELECT DISTINCT ON (s.branch_id, s.business_date) s.id, s.branch_id, s.business_date, s.processing
              FROM submissions s JOIN report_types rt ON rt.id = s.report_type_id
             WHERE rt.code = %(rt)s AND s.business_date >= %(start)s AND s.business_date < %(end)s
             ORDER BY s.branch_id, s.business_date, s.received_at DESC)
        SELECT b.code, l.business_date AS d, count(*) AS rows,
               sum((r.data->>%(field)s)::numeric) AS total, count(r.data->>%(field)s) AS n
          FROM latest l JOIN branches b ON b.id = l.branch_id JOIN submission_rows r ON r.submission_id = l.id
         WHERE l.processing = 'accepted'
         GROUP BY b.code, l.business_date""",
                {"rt": kpi["report_type"], "start": end - dt.timedelta(days=days), "end": end,
                 "field": kpi["field"] or ""})
    out: dict[str, dict] = {}
    for r in cur.fetchall():
        if kpi["agg"] == "count":
            v = Decimal(r["rows"])
        elif kpi["agg"] == "sum":
            v = r["total"] if r["total"] is not None else None
        else:
            v = (r["total"] / r["n"]) if r["n"] else None
        if v is not None:
            out.setdefault(r["code"], {})[r["d"]] = v
    return out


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
