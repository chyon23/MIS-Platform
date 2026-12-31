"""Distributor field operations, all fixed rules over accepted rows (no AI):

1. missing DSRs: who of a branch's DSRs has not reported the day (for the reminder and the morning list)
2. beat plan vs visits: shops planned for the weekday, check-ins the DSR made, and which of those ordered
3. cash in hand: each DSR's cash collections minus deposits, oldest money first, and for how many days it is held
4. exceptions: a DSR's sales far below the same weekday of the last 4 weeks, returns suddenly high, shops whose
   dues grow while their orders shrink
5. scheme claim: free goods given against each company offer, what the offer allows, and the claim to the company
6. expiry and returns: batches near expiry, and damage/expiry returns to send back to the company

Like every other report, only each branch's latest accepted file of a day counts.
"""
import datetime as dt
import io
import math
from collections import defaultdict
from decimal import Decimal

import xlsxwriter
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import audit
from .db import tx
from .deps import User, require
from .insights import MEMO, READERS, _money, _num, _rows, _scope, _today
from .masters import XLSX, name_norm, parse_month
from .parse import code_norm
from .portal import STAFF

router = APIRouter(prefix="/field")
ROSTER_DAYS = 14         # a DSR who reported in the last 14 days (or has a target this month) is expected
CASH_DAYS = 60           # cash in hand looks this far back
CASH_MODES = {"", "cash", "নগদ", "hand"}  # a collection in these modes is cash the DSR holds
DROP = Decimal("0.7")    # sales below 70% of the same weekday's average
RETURN_JUMP = 2          # returns share at least twice the usual, and 3 points more
EXPIRY_DAYS = 60
FIELD_ROLES = ("submitter", *READERS)


def _branch_codes(cur) -> dict:
    cur.execute("SELECT id, code, name FROM branches")
    return {str(b["id"]): b for b in cur.fetchall()}


# ---------- 1. missing DSRs ----------

def missing_dsrs(cur, day: dt.date) -> list[dict]:
    """Per branch: the DSRs expected (reported in the last 14 days, or have a target this month) who have not
    reported on `day`, in either the DSR sales report or an order memo."""
    expected: dict[str, dict[str, str]] = defaultdict(dict)  # branch code -> dsr_norm -> as written
    for rt in ("dsr_sales", MEMO):
        for r in _rows(cur, rt, day - dt.timedelta(days=ROSTER_DAYS), day - dt.timedelta(days=1)):
            if (d := (r["data"].get("dsr") or "").strip()):
                expected[r["branch"]].setdefault(name_norm(d), d)
    cur.execute("SELECT b.code, t.dsr, t.dsr_norm FROM dsr_targets t JOIN branches b ON b.id = t.branch_id"
                " WHERE t.month = %s", (day.replace(day=1),))
    for t in cur.fetchall():
        expected[t["code"]].setdefault(t["dsr_norm"], t["dsr"])
    came = {(r["branch"], name_norm(r["data"].get("dsr"))) for rt in ("dsr_sales", MEMO) for r in _rows(cur, rt, day, day)}
    return [{"branch": b, "dsr": name} for b, names in sorted(expected.items())
            for n, name in sorted(names.items()) if (b, n) not in came]


@router.get("/missing-dsrs")
def get_missing(day: dt.date | None = None, user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        return {"date": str(day or _today(cur)), "missing": missing_dsrs(cur, day or _today(cur))}


# ---------- 2. beat plan vs visits ----------

class CheckIn(BaseModel):
    dsr: str = Field(min_length=1, max_length=100)
    party: str = Field(min_length=1, max_length=200)
    branch_id: str | None = None
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    accuracy_m: int | None = Field(None, ge=0, le=100000)


@router.post("/checkin", status_code=201)
def check_in(body: CheckIn, user: User = Depends(require("submitter", *STAFF))):
    """The DSR presses 'check in' at a shop. Location only if the phone shares it; nothing is tracked in between."""
    branch = _scope(user, body.branch_id)
    if not branch:
        raise HTTPException(422, "branch_id is required")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("INSERT INTO visits (tenant_id, branch_id, user_id, dsr, dsr_norm, party, party_norm, lat, lon, accuracy_m)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, at",
                    (user.tenant_id, branch, user.id, " ".join(body.dsr.split()), name_norm(body.dsr),
                     " ".join(body.party.split()), name_norm(body.party), body.lat, body.lon, body.accuracy_m))
        v = cur.fetchone()
        audit.record(cur, user.tenant_id, user.id, "visit.checkin", f"visit:{v['id']}",
                     {"dsr": body.dsr, "party": body.party, "located": body.lat is not None})
        return {"id": str(v["id"]), "at": v["at"].isoformat()}


def beat_report(cur, day: dt.date, scope: str | None = None) -> list[dict]:
    """Per branch and DSR: planned shops for the weekday, visited (checked in), ordered, and the lists behind them."""
    branches = _branch_codes(cur)
    plan: dict[tuple, dict] = {}
    cur.execute("SELECT branch_id, dsr, dsr_norm, party, party_norm FROM beat_plans WHERE weekday = %s"
                " AND (%s::uuid IS NULL OR branch_id = %s::uuid)", (day.isoweekday(), scope, scope))
    for p in cur.fetchall():
        key = (branches[str(p["branch_id"])]["code"], p["dsr_norm"])
        plan.setdefault(key, {"dsr": p["dsr"], "planned": {}})["planned"][p["party_norm"]] = p["party"]
    cur.execute("SELECT branch_id, dsr, dsr_norm, party, party_norm, at, lat IS NOT NULL AS located FROM visits"
                " WHERE (at AT TIME ZONE 'Asia/Dhaka')::date = %s AND (%s::uuid IS NULL OR branch_id = %s::uuid)",
                (day, scope, scope))
    visits = defaultdict(dict)
    for v in cur.fetchall():
        key = (branches[str(v["branch_id"])]["code"], v["dsr_norm"])
        plan.setdefault(key, {"dsr": v["dsr"], "planned": {}})
        visits[key].setdefault(v["party_norm"], {"party": v["party"], "at": v["at"].isoformat(), "located": v["located"]})
    orders = defaultdict(dict)
    for r in _rows(cur, MEMO, day, day, scope):
        party = (r["data"].get("party") or "").strip()
        key = (r["branch"], name_norm(r["data"].get("dsr")))
        if party and key in plan:
            orders[key][name_norm(party)] = party
    out = []
    for (branch, _), p in sorted(plan.items()):
        key = (branch, _)
        planned, seen, ordered = p["planned"], visits[key], orders[key]
        out.append({"branch": branch, "dsr": p["dsr"], "planned": len(planned), "visited": len(set(seen) & set(planned)),
                    "visited_no_order": sorted(seen[n]["party"] for n in seen if n not in ordered),
                    "not_visited": sorted(planned[n] for n in planned if n not in seen and n not in ordered),
                    "outside_plan": sorted(seen[n]["party"] for n in seen if n not in planned),
                    "ordered": len(ordered), "not_located": sum(1 for v in seen.values() if not v["located"])})
    return out


@router.get("/beat")
def get_beat(day: dt.date | None = None, branch_id: str | None = None, user: User = Depends(require(*FIELD_ROLES))):
    with tx(user.tenant_id, user.id) as cur:
        d = day or _today(cur)
        return {"date": str(d), "weekday": d.isoweekday(), "dsrs": beat_report(cur, d, _scope(user, branch_id))}


@router.get("/beat/today")
def beat_today(dsr: str = Query(min_length=1, max_length=100), branch_id: str | None = None,
               user: User = Depends(require("submitter", *STAFF))):
    """The DSR's shops for today, for the check-in list on the phone."""
    with tx(user.tenant_id, user.id) as cur:
        d, scope = _today(cur), _scope(user, branch_id)
        cur.execute("SELECT party FROM beat_plans WHERE weekday = %s AND dsr_norm = %s"
                    " AND (%s::uuid IS NULL OR branch_id = %s::uuid) ORDER BY party_norm",
                    (d.isoweekday(), name_norm(dsr), scope, scope))
        planned = [r["party"] for r in cur.fetchall()]
        cur.execute("SELECT DISTINCT party_norm FROM visits WHERE dsr_norm = %s AND (at AT TIME ZONE 'Asia/Dhaka')::date = %s"
                    " AND (%s::uuid IS NULL OR branch_id = %s::uuid)", (name_norm(dsr), d, scope, scope))
        done = {r["party_norm"] for r in cur.fetchall()}
        return {"date": str(d), "shops": [{"party": p, "visited": name_norm(p) in done} for p in planned]}


# ---------- 3. cash in hand ----------

def cash_in_hand(cur, as_of: dt.date, scope: str | None = None) -> list[dict]:
    """Per branch and DSR: cash collected minus deposited over the last 60 days. Deposits pay off the oldest
    collections first, so `oldest_day` is the day of the oldest money still held."""
    start = as_of - dt.timedelta(days=CASH_DAYS)
    got: dict[tuple, list] = defaultdict(list)
    names: dict[tuple, str] = {}
    for r in _rows(cur, "collections", start, as_of, scope):
        d = r["data"]
        if (d.get("dsr") or "").strip() and str(d.get("mode") or "").strip().casefold() in CASH_MODES:
            key = (r["branch"], name_norm(d["dsr"]))
            names.setdefault(key, d["dsr"].strip())
            got[key].append([r["day"], _num(d.get("amount"))])
    paid: dict[tuple, Decimal] = defaultdict(Decimal)
    for r in _rows(cur, "deposits", start, as_of, scope):
        key = (r["branch"], name_norm(r["data"].get("dsr")))
        paid[key] += _num(r["data"].get("amount"))
    out = []
    for key in sorted(set(got) | set(paid)):
        left, deposit = sorted(got[key]), paid[key]
        collected = sum((a for _, a in left), Decimal(0))
        for item in left:  # oldest money first
            take = min(item[1], deposit)
            item[1] -= take
            deposit -= take
        held = [(day, amt) for day, amt in left if amt > 0]
        out.append({"branch": key[0], "dsr": names.get(key, key[1]), "collected": _money(collected),
                    "deposited": _money(paid[key]), "in_hand": _money(sum((a for _, a in held), Decimal(0))),
                    "oldest_day": str(held[0][0]) if held else None,
                    "days_held": (as_of - held[0][0]).days if held else 0,
                    "deposited_more": _money(deposit) if deposit > 0 else None})  # more paid in than collected: check
    return sorted(out, key=lambda x: (-x["days_held"], -Decimal(x["in_hand"])))


@router.get("/cash")
def get_cash(user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        d = _today(cur)
        return {"date": str(d), "window_days": CASH_DAYS, "dsrs": cash_in_hand(cur, d)}


# ---------- 4. exceptions ----------

def _same_weekdays(day: dt.date) -> list[dt.date]:
    return [day - dt.timedelta(weeks=w) for w in range(1, 5)]


def exceptions(cur, day: dt.date) -> list[dict]:
    """Rule-based alerts for one day. kind: sales_drop, returns_high, shop_risk."""
    out = []
    weeks = _same_weekdays(day)
    per: dict[tuple, dict[dt.date, list]] = defaultdict(dict)  # (branch, dsr) -> day -> [amount, returns]
    names = {}
    for r in _rows(cur, "dsr_sales", weeks[-1], day):
        if r["day"] not in weeks + [day] or not (r["data"].get("dsr") or "").strip():
            continue
        key = (r["branch"], name_norm(r["data"]["dsr"]))
        names.setdefault(key, r["data"]["dsr"].strip())
        x = per[key].setdefault(r["day"], [Decimal(0), Decimal(0)])
        x[0] += _num(r["data"].get("amount"))
        x[1] += _num(r["data"].get("returns"))
    for key, days in per.items():
        past = [days[w] for w in weeks if w in days]
        if day not in days or len(past) < 3:  # a DSR who sent nothing is in the missing list, not here
            continue
        amount, returns = days[day]
        usual = sum(p[0] for p in past) / len(past)
        if usual > 0 and amount < usual * DROP:
            out.append({"kind": "sales_drop", "branch": key[0], "who": names[key], "today": _money(amount),
                        "usual": _money(usual), "change_pct": float(round((amount / usual - 1) * 100, 1))})
        usual_share = sum(p[1] for p in past) / max(sum(p[0] for p in past), Decimal(1))
        share = returns / amount if amount > 0 else Decimal(0)
        if share >= usual_share * RETURN_JUMP and share - usual_share >= Decimal("0.03"):
            out.append({"kind": "returns_high", "branch": key[0], "who": names[key],
                        "today_pct": float(round(share * 100, 1)), "usual_pct": float(round(usual_share * 100, 1))})
    out += _shop_risk(cur, day)
    return out


def _dues_by_shop(cur, as_of: dt.date) -> dict[tuple, Decimal]:
    from .dues import ageing
    try:
        return {(p["branch"], name_norm(p["party"])): Decimal(p["total"]) for p in ageing(cur, as_of)["parties"]}
    except ValueError:
        return {}


def _shop_risk(cur, day: dt.date) -> list[dict]:
    """Shops whose dues grew over 30 days while their orders in the last 30 days fell by a third or more."""
    now, before = _dues_by_shop(cur, day), _dues_by_shop(cur, day - dt.timedelta(days=30))
    if not now or not before:
        return []
    value: dict[tuple, list] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    names = {}
    for r in _rows(cur, MEMO, day - dt.timedelta(days=59), day):
        party = (r["data"].get("party") or "").strip()
        if party:
            key = (r["branch"], name_norm(party))
            names.setdefault(key, party)
            value[key][0 if r["day"] > day - dt.timedelta(days=30) else 1] += _num(r["data"].get("amount"))
    out = []
    for key, due in now.items():
        recent, earlier = value[key] if key in value else (Decimal(0), Decimal(0))
        if due > before.get(key, Decimal(0)) and earlier > 0 and recent <= earlier * Decimal("0.67"):
            out.append({"kind": "shop_risk", "branch": key[0], "who": names.get(key, key[1]), "due_now": _money(due),
                        "due_30_days_ago": _money(before.get(key, Decimal(0))), "orders_30d": _money(recent),
                        "orders_prev_30d": _money(earlier)})
    return out


@router.get("/exceptions")
def get_exceptions(day: dt.date | None = None, user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        d = day or _today(cur)
        return {"date": str(d), "items": exceptions(cur, d)}


# ---------- 5. scheme claim ----------

def scheme_claim(cur, month: dt.date) -> dict:
    """Per scheme active in the month: per memo line of its SKU, the free quantity the offer allows
    (whole multiples of buy_qty) against the free quantity written on the memo. The claim is the free goods
    actually given, but never more than the offer allows, at the claim rate (or the SKU's unit price)."""
    end = (month.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    cur.execute("SELECT s.*, k.unit_price FROM schemes s LEFT JOIN skus k ON k.code_norm = s.sku_norm"
                " WHERE s.starts <= %s AND s.ends >= %s ORDER BY s.code", (end, month))
    schemes = cur.fetchall()
    rows = _rows(cur, MEMO, month, end) if schemes else []
    out, lines = [], []
    for sc in schemes:
        rate = sc["claim_rate"] if sc["claim_rate"] is not None else sc["unit_price"]
        sold = allowed = given = over = Decimal(0)
        for r in rows:
            d = r["data"]
            if code_norm(d.get("sku") or "") != sc["sku_norm"] or not sc["starts"] <= r["day"] <= sc["ends"]:
                continue
            qty, free = _num(d.get("qty")), _num(d.get("free_qty"))
            ok = Decimal(math.floor(qty / sc["buy_qty"])) * sc["free_qty"]
            sold, allowed, given, over = sold + qty, allowed + ok, given + free, over + max(free - ok, Decimal(0))
            if free or ok:
                lines.append({"scheme": sc["code"], "date": str(r["day"]), "branch": r["branch"],
                              "memo_no": str(d.get("memo_no") or ""), "party": d.get("party") or "",
                              "dsr": d.get("dsr") or "", "qty": str(qty.normalize()), "allowed": str(ok.normalize()),
                              "given": str(free.normalize()), "over": str(max(free - ok, Decimal(0)).normalize())})
        claimable = given - over
        out.append({"code": sc["code"], "name": sc["name"], "sku": sc["sku"], "rule": f"{sc['buy_qty'].normalize()}+"
                    f"{sc['free_qty'].normalize()}", "sold": str(sold.normalize()), "allowed": str(allowed.normalize()),
                    "given": str(given.normalize()), "over_given": str(over.normalize()),
                    "not_given": str(max(allowed - given + over, Decimal(0)).normalize()),
                    "claim_rate": _money(rate) if rate is not None else None,
                    "claim": _money(claimable * rate) if rate is not None else None})
    return {"month": month.isoformat()[:7], "schemes": out, "lines": lines}


@router.get("/scheme-claim")
def get_scheme_claim(month: str | None = None, user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        return scheme_claim(cur, _month(cur, month))


@router.get("/scheme-claim.xlsx")
def scheme_claim_xlsx(month: str | None = None, user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        data = scheme_claim(cur, _month(cur, month))
    return _xlsx(f"scheme_claim_{data['month']}.xlsx", [
        ("Claim", ["Scheme", "Name", "SKU", "Offer", "Sold", "Free allowed", "Free given", "Over-given", "Rate", "Claim"],
         [[s["code"], s["name"], s["sku"], s["rule"], s["sold"], s["allowed"], s["given"], s["over_given"],
           s["claim_rate"], s["claim"]] for s in data["schemes"]]),
        ("Memo lines", ["Scheme", "Date", "Branch", "Memo", "Party", "DSR", "Qty", "Free allowed", "Free given", "Over"],
         [[x["scheme"], x["date"], x["branch"], x["memo_no"], x["party"], x["dsr"], x["qty"], x["allowed"], x["given"],
           x["over"]] for x in data["lines"]])])


def _month(cur, text: str | None) -> dt.date:
    try:
        return parse_month(text) if text else _today(cur).replace(day=1)
    except ValueError:
        raise HTTPException(422, "Month must look like 2027-01")


def _xlsx(name: str, sheets: list) -> Response:
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    bold = wb.add_format({"bold": True})
    for title, head, rows in sheets:
        ws = wb.add_worksheet(title)
        ws.write_row(0, 0, head, bold)
        for i, row in enumerate(rows, 1):
            ws.write_row(i, 0, [float(v) if isinstance(v, str) and _isnum(v) else v for v in row])
        ws.set_column(0, len(head), 14)
    wb.close()
    return Response(buf.getvalue(), media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _isnum(v: str) -> bool:
    try:
        float(v)
        return True
    except ValueError:
        return False


# ---------- 6. expiry and returns ----------

def expiry(cur, as_of: dt.date) -> list[dict]:
    """Batches in each branch's newest batch stock file (last 7 days) expiring within 60 days, or already expired."""
    latest: dict[str, dt.date] = {}
    rows = _rows(cur, "stock_batches", as_of - dt.timedelta(days=7), as_of)
    for r in rows:
        latest[r["branch"]] = max(latest.get(r["branch"], r["day"]), r["day"])
    out = []
    for r in rows:
        d = r["data"]
        if r["day"] != latest[r["branch"]] or _num(d.get("qty")) <= 0 or not d.get("expiry"):
            continue
        left = (dt.date.fromisoformat(str(d["expiry"])[:10]) - as_of).days
        if left <= EXPIRY_DAYS:
            out.append({"branch": r["branch"], "sku": d.get("sku"), "batch": d.get("batch"), "expiry": str(d["expiry"])[:10],
                        "days_left": left, "qty": str(_num(d.get("qty")).normalize())})
    return sorted(out, key=lambda x: x["days_left"])


def returns_list(cur, month: dt.date) -> list[dict]:
    """Damage and expiry returns of the month, added up per branch, SKU, batch and reason: what to send back."""
    end = (month.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    total: dict[tuple, Decimal] = defaultdict(Decimal)
    shops: dict[tuple, set] = defaultdict(set)
    for r in _rows(cur, "returns", month, end):
        d = r["data"]
        key = (r["branch"], d.get("sku") or "", d.get("batch") or "", (d.get("reason") or "").strip().casefold())
        total[key] += _num(d.get("qty"))
        if d.get("party"):
            shops[key].add(d["party"])
    cur.execute("SELECT code, name FROM skus")
    sku_names = {code_norm(s["code"]): s["name"] for s in cur.fetchall()}
    return [{"branch": k[0], "sku": k[1], "name": sku_names.get(code_norm(k[1]), ""), "batch": k[2], "reason": k[3],
             "qty": str(q.normalize()), "shops": len(shops[k])} for k, q in sorted(total.items())]


@router.get("/expiry")
def get_expiry(user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        d = _today(cur)
        return {"date": str(d), "within_days": EXPIRY_DAYS, "items": expiry(cur, d)}


@router.get("/returns")
def get_returns(month: str | None = None, user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        m = _month(cur, month)
        return {"month": m.isoformat()[:7], "items": returns_list(cur, m)}


@router.get("/returns.xlsx")
def returns_xlsx(month: str | None = None, user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        m = _month(cur, month)
        items = returns_list(cur, m)
    return _xlsx(f"returns_{m.isoformat()[:7]}.xlsx", [
        ("Return to company", ["Branch", "SKU", "Name", "Batch", "Reason", "Qty", "Shops"],
         [[x["branch"], x["sku"], x["name"], x["batch"], x["reason"], x["qty"], x["shops"]] for x in items])])
