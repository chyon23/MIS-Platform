"""Branch discipline ranking and the owner's morning summary email.

Ranking: for every branch and every expected report over a period, was the file on time, late, or missing,
and how many files were sent back. A branch is counted from the day it was added (or from its first file,
whichever is earlier), so a new branch is not marked missing for days before it existed.
"""
import datetime as dt
import re
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import audit
from .db import tx
from .kpi import HISTORY_DAYS, anomaly
from .deps import EMAIL, User, require
from .notify import send_email
from .portal import STAFF, status_rows

router = APIRouter()


def branch_ranking(cur, start: dt.date, end: dt.date) -> list[dict]:
    """Best first: highest on-time share, then fewest missing, then fewest rejected files.
    Only days past their cut-off count."""
    cur.execute("""
        WITH sub AS (
            SELECT branch_id, report_type_id, business_date, min(received_at) AS first_at,
                   count(*) FILTER (WHERE processing = 'rejected') AS rejected
              FROM submissions WHERE business_date BETWEEN %(s)s AND %(e)s
             GROUP BY 1, 2, 3),
        first_file AS (
            SELECT branch_id, report_type_id, min(business_date) AS d FROM submissions GROUP BY 1, 2),
        cells AS (
            SELECT b.id, b.code, b.name, s.first_at, s.rejected,
                   ((d.d + rt.cutoff) AT TIME ZONE rt.timezone) AS deadline
              FROM branches b
              JOIN report_types rt ON rt.expected_branches IS NULL OR b.id = ANY(rt.expected_branches)
              LEFT JOIN first_file f ON f.branch_id = b.id AND f.report_type_id = rt.id
              CROSS JOIN (SELECT g::date AS d FROM generate_series(%(s)s::date, %(e)s::date, interval '1 day') g) d
              LEFT JOIN sub s ON s.branch_id = b.id AND s.report_type_id = rt.id AND s.business_date = d.d
             WHERE now() > ((d.d + rt.cutoff) AT TIME ZONE rt.timezone)
               -- least() skips NULL: with no file yet, count from the day the branch / report type was added
               AND d.d >= least((b.created_at AT TIME ZONE rt.timezone)::date, f.d)
               AND d.d >= least((rt.created_at AT TIME ZONE rt.timezone)::date, f.d))
        SELECT code, name, count(*) AS expected,
               count(*) FILTER (WHERE first_at <= deadline) AS on_time,
               count(*) FILTER (WHERE first_at > deadline) AS late,
               count(*) FILTER (WHERE first_at IS NULL) AS missing,
               coalesce(sum(rejected), 0)::int AS rejected_files
          FROM cells GROUP BY id, code, name""", {"s": start, "e": end})
    rows = cur.fetchall()
    for r in rows:
        r["on_time_pct"] = round(100 * r["on_time"] / r["expected"], 1) if r["expected"] else None
    rows.sort(key=lambda r: (-(r["on_time_pct"] or 0), r["missing"], r["rejected_files"], r["code"]))
    for i, r in enumerate(rows, start=1):
        r["rank"] = i
    return rows


def _today(cur) -> dt.date:
    cur.execute("SELECT (now() AT TIME ZONE 'Asia/Dhaka')::date AS d")
    return cur.fetchone()["d"]


@router.get("/ranking")
def ranking(days: int = Query(30, ge=7, le=365), user: User = Depends(require(*STAFF, "viewer"))):
    with tx(user.tenant_id, user.id) as cur:
        end = _today(cur)
        start = end - dt.timedelta(days=days - 1)
        return {"from": str(start), "to": str(end), "branches": branch_ranking(cur, start, end)}


# ---------- people ranking (e.g. DSRs) ----------

PERSON_FIELD = "dsr"  # a report type with this text field gets a per-person ranking (distributor model: DSR sales)


def _plain(d: Decimal) -> str:
    return format(d.normalize(), "f")  # 100, not 100.0 or 1E+2


def people_ranking(cur, end: dt.date, days: int) -> dict | None:
    """Per person (branch + name) over `days` ending `end`: sales, days reported, strike rate and lines per call
    (when the report has visits / orders / lines), best sales first. The latest day is compared with the person's
    own last 8 weeks (same robust test as the KPI signals). None when no report type has a person field."""
    # the report keyed by the person (DSR daily sales) first; collections and memos also name a DSR, but per row
    cur.execute("SELECT id, code, name, fields FROM report_types WHERE fields @> %s::jsonb"
                " ORDER BY NOT (%s = ANY(key_fields)), code LIMIT 1", (f'[{{"name": "{PERSON_FIELD}"}}]', PERSON_FIELD))
    rt = cur.fetchone()
    if not rt:
        return None
    names = {f["name"] for f in rt["fields"]}
    amount = "amount" if "amount" in names else None
    start = end - dt.timedelta(days=days - 1)
    cur.execute("""
        WITH latest AS (
            SELECT DISTINCT ON (s.branch_id, s.business_date) s.id, s.branch_id, s.business_date, s.processing
              FROM submissions s WHERE s.report_type_id = %(rt)s AND s.business_date BETWEEN %(h)s AND %(e)s
             ORDER BY s.branch_id, s.business_date, s.received_at DESC)
        SELECT b.code, l.business_date AS d, r.data FROM latest l JOIN branches b ON b.id = l.branch_id
          JOIN submission_rows r ON r.submission_id = l.id WHERE l.processing = 'accepted'""",
                {"rt": rt["id"], "h": min(start, end - dt.timedelta(days=HISTORY_DAYS)), "e": end})
    people: dict[tuple, dict] = {}
    for row in cur.fetchall():
        d, data = row["d"], row["data"]
        who = str(data.get(PERSON_FIELD) or "").strip()
        if not who:
            continue
        p = people.setdefault((row["code"], who), {"branch": row["code"], "name": who, "daily": {}, "days": 0,
                                                   "amount": Decimal(0), "visits": 0, "orders": 0, "lines": 0})
        value = Decimal(str(data.get(amount) or 0)) if amount else Decimal(0)
        p["daily"][d] = p["daily"].get(d, Decimal(0)) + value
        if d >= start:
            p["days"] += 1
            p["amount"] += value
            for f in ("visits", "orders", "lines"):
                p[f] += int(data.get(f) or 0)
    out = []
    for p in people.values():
        if not p["days"]:
            continue
        last = p["daily"].get(end)
        past = {d: v for d, v in p["daily"].items() if d < end}
        out.append({"branch": p["branch"], "name": p["name"], "days": p["days"], "amount": _plain(p["amount"]),
                    "strike_rate": round(100 * p["orders"] / p["visits"], 1) if p["visits"] else None,
                    "lines_per_call": round(p["lines"] / p["orders"], 2) if p["orders"] else None,
                    "last_day": None if last is None else _plain(last),
                    "signal": anomaly(last, past, end) if last is not None else None})
    out.sort(key=lambda r: (-Decimal(r["amount"]), r["branch"], r["name"]))
    for i, r in enumerate(out, start=1):
        r["rank"] = i
    return {"report_type": rt["code"], "report_name": rt["name"], "from": str(start), "to": str(end), "people": out}


@router.get("/ranking/people")
def ranking_people(end: dt.date | None = None, days: int = Query(30, ge=7, le=92),
                   user: User = Depends(require(*STAFF, "viewer", "approver"))):
    with tx(user.tenant_id, user.id) as cur:
        return people_ranking(cur, end or _today(cur), days) or {"people": []}


# ---------- morning summary ----------

def field_lines(cur, day: dt.date) -> tuple[list[str], list[str]]:
    """Distributor lines: dues over 90 days, shops that stopped ordering, stock about to run out. Empty without data."""
    from . import dues, insights
    en, bn = [], []
    try:
        a = dues.ageing(cur, day)
        if Decimal(a["total"]["d90_plus"]) > 0:
            top = a["dsrs"][0] if a["dsrs"] else None
            en += [f"Dues over 90 days: Tk {a['total']['d90_plus']}"
                   + (f"; most overdue: {top['dsr']} (Tk {top['overdue']})" if top else ""), ""]
            bn += [f"৯০ দিনের বেশি বকেয়া: {a['total']['d90_plus']} টাকা"
                   + (f"; সবচেয়ে বেশি: {top['dsr']} ({top['overdue']} টাকা)" if top else ""), ""]
    except ValueError:
        pass  # no party dues report in this company
    lost = insights.lost_shops(cur, day)
    if lost:
        names = ", ".join(f"{x['party']} ({x['days_since']}d)" for x in lost[:3])
        en += [f"Regular shops not ordering: {len(lost)} ({names})", ""]
        bn += [f"নিয়মিত দোকান অর্ডার দিচ্ছে না: {len(lost)}টি ({names})", ""]
    from . import field_ops
    missing = field_ops.missing_dsrs(cur, day)
    if missing:
        names = ", ".join(f"{m['dsr']} ({m['branch']})" for m in missing[:8]) + (" ..." if len(missing) > 8 else "")
        en += [f"DSRs who did not report: {len(missing)} ({names})", ""]
        bn += [f"রিপোর্ট দেননি এমন DSR: {len(missing)} জন ({names})", ""]
    alerts = field_ops.exceptions(cur, day)
    if alerts:
        text = {"sales_drop": "sales down", "returns_high": "returns high", "shop_risk": "dues up, orders down"}
        names = ", ".join(f"{a['who']} ({text[a['kind']]})" for a in alerts[:6])
        en += [f"Exceptions: {len(alerts)} ({names})", ""]
        bn += [f"ব্যতিক্রম: {len(alerts)}টি ({names})", ""]
    held = [c for c in field_ops.cash_in_hand(cur, day) if c["days_held"] >= 3]
    if held:
        names = ", ".join(f"{c['dsr']} Tk {c['in_hand']} ({c['days_held']}d)" for c in held[:5])
        en += [f"Cash held 3+ days: {len(held)} DSR ({names})", ""]
        bn += [f"৩ দিনের বেশি হাতে টাকা: {len(held)} জন DSR ({names})", ""]
    soon = [x for x in field_ops.expiry(cur, day) if x["days_left"] <= 30]
    if soon:
        names = ", ".join(f"{x['sku']}/{x['batch']} {x['days_left']}d" for x in soon[:5])
        en += [f"Expiring within 30 days: {len(soon)} batch(es) ({names})", ""]
        bn += [f"৩০ দিনের মধ্যে মেয়াদ শেষ: {len(soon)}টি ব্যাচ ({names})", ""]
    low = insights.stock_cover(cur, day)
    if low:
        names = ", ".join(f"{x['sku']} @{x['branch']} {x['days_left']}d" for x in low[:3])
        en += [f"Stock running out within {insights.WARN_DAYS_LEFT} days: {len(low)} ({names})", ""]
        bn += [f"{insights.WARN_DAYS_LEFT} দিনের মধ্যে স্টক শেষ হবে: {len(low)}টি ({names})", ""]
    return en, bn


def summary_text(cur, day: dt.date) -> tuple[str, str]:
    """(subject, body) for one company and one business day. English first, Bangla below, like the other emails.
    No company name: the app role cannot read tenant names (by design)."""
    lines_en, lines_bn = [], []
    cur.execute("SELECT code, name FROM report_types ORDER BY code")
    for rt in cur.fetchall():
        board = status_rows(cur, rt["code"], day)
        if not board.get("expected"):
            continue
        missing = [b["branch_name"] for b in board["branches"] if b["status"] in ("missing", "rejected", "pending")]
        late = sum(b["status"] == "late" for b in board["branches"])
        lines_en.append(f"- {rt['name']}: {board['received']}/{board['expected']} received"
                        + (f", {late} late" if late else "") + (f"; not in: {', '.join(missing)}" if missing else ""))
        lines_bn.append(f"- {rt['name']}: {board['expected']}টির মধ্যে {board['received']}টি এসেছে"
                        + (f", {late}টি দেরিতে" if late else "") + (f"; আসেনি: {', '.join(missing)}" if missing else ""))
    cur.execute("""SELECT k.name, a.branch_code, a.value FROM kpi_alerts a JOIN kpis k ON k.id = a.kpi_id
                    WHERE a.business_date = %s ORDER BY k.name, a.branch_code""", (day,))
    alerts = cur.fetchall()
    alert_en = [f"- {a['name']} ({a['branch_code']}): {float(a['value']):,.2f}" for a in alerts[:15]]
    if len(alerts) > 15:
        alert_en.append(f"- ... and {len(alerts) - 15} more in the KPI tab")
    worst = [r for r in branch_ranking(cur, day - dt.timedelta(days=29), day) if r["expected"]][-3:]
    worst_en = [f"- {r['name']}: {r['on_time_pct']}% on time, {r['missing']} missing, {r['rejected_files']} sent back"
                for r in reversed(worst)]
    field_en, field_bn = field_lines(cur, day)
    subject = f"MIS summary for {day} / {day} তারিখের সারাংশ"
    body = "\n".join([
        f"MIS summary for {day}", "",
        "Files", *(lines_en or ["- no reports expected"]), "",
        f"KPI alerts ({len(alerts)})", *(alert_en or ["- none"]), "",
        "Least punctual branches, last 30 days", *(worst_en or ["- not enough data yet"]), "",
        *field_en,
        "Figures are only from accepted files. Details are in the portal.", "",
        "---", f"{day} তারিখের MIS সারাংশ", "",
        "ফাইল", *(lines_bn or ["- কোনো রিপোর্ট প্রত্যাশিত ছিল না"]), "",
        f"KPI সতর্কতা: {len(alerts)}টি (বিস্তারিত উপরে ও KPI ট্যাবে)", "",
        *field_bn,
        "শুধু গৃহীত ফাইলের সংখ্যা ধরা হয়েছে। বিস্তারিত পোর্টালে।"])
    return subject, body


def morning_summaries(day: dt.date | None = None) -> list[dict]:
    """Email yesterday's summary to each company's chosen recipients, once per day."""
    from .jobs import _tenant_ids
    out = []
    for tenant_id in _tenant_ids():
        with tx(tenant_id) as cur:
            cur.execute("SELECT summary_to FROM tenant_settings")
            row = cur.fetchone()
            to = row["summary_to"] if row else []
            if not to:
                continue
            d = day or _today(cur) - dt.timedelta(days=1)
            target = f"summary:{d}"
            cur.execute("SELECT 1 FROM audit_log WHERE action = 'summary.sent' AND target = %s", (target,))
            if cur.fetchone():
                continue
            subject, body = summary_text(cur, d)
            delivered = send_email(to, subject, body)
            audit.record(cur, tenant_id, None, "summary.sent", target, {"to": to, "delivered": delivered})
            out.append({"tenant_id": str(tenant_id), "date": str(d), "to": to, "delivered": delivered})
    return out


class SummaryIn(BaseModel):
    summary_to: list[str] = Field(max_length=20)


@router.get("/setup/summary")
def get_summary(user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT coalesce((SELECT summary_to FROM tenant_settings), '{}') AS summary_to")
        return cur.fetchone()


@router.get("/setup/summary/preview")
def preview_summary(user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        subject, body = summary_text(cur, _today(cur) - dt.timedelta(days=1))
    return {"subject": subject, "body": body}


@router.put("/setup/summary")
def set_summary(body: SummaryIn, user: User = Depends(require("admin"))):
    emails = sorted({e.strip().lower() for e in body.summary_to if e.strip()})
    if any(not EMAIL.match(e) or re.search(r"[\r\n,;]", e) for e in emails):
        raise HTTPException(422, "Invalid email address")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("INSERT INTO tenant_settings (tenant_id, summary_to) VALUES (%s, %s) ON CONFLICT (tenant_id)"
                    " DO UPDATE SET summary_to = EXCLUDED.summary_to, updated_at = now()", (user.tenant_id, emails))
        audit.record(cur, user.tenant_id, user.id, "summary.recipients_set", None, {"summary_to": emails})
    return {"summary_to": emails}
