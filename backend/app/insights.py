"""Field insights from the shop order memos (distributor model), all plain arithmetic over accepted rows:

- last order of a shop, as a draft to send again with new quantities ("same as last time")
- a DSR's own page: orders today, sales this month, overdue invoices to collect
- lost shops: regular shops that have not ordered for much longer than usual
- stock cover: how many days the closing stock lasts at the recent order rate, and how much to reorder
- credit check: before an order is sent, the shop's dues against its credit limit, and dues older than 60 days
- a DSR's target for the month, and per shop the popular products it has never bought (what to offer next)

Like the other reports, only each branch's latest accepted file of a day counts.
"""
import calendar
import datetime as dt
import math
import statistics
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import dues
from .chat import _check
from .masters import name_norm
from .reports import selling_days
from .db import tx
from .deps import User, require
from .parse import code_norm
from .portal import STAFF, as_uuid

router = APIRouter(prefix="/insights")
MEMO = "order_memo"
LOOKBACK_DAYS = 90
REGULAR_ORDER_DAYS = 3   # a shop with fewer order days is not "regular" yet
LOST_MIN_DAYS = 10       # never call a shop lost before this many days without an order
RATE_DAYS = 14           # stock cover uses the average daily order quantity of the last 14 days
COVER_DAYS = 14          # reorder enough for this many days
WARN_DAYS_LEFT = 7
OLD_DUE_DAYS = 60        # dues older than this are a warning on a new order, limit or not
POPULAR = 5              # cross-sell: the branch's most widely bought products
CROSS_SELL_SHOPS = 10
READERS = ("admin", "mis_officer", "approver", "viewer")


def _today(cur) -> dt.date:
    cur.execute("SELECT (now() AT TIME ZONE 'Asia/Dhaka')::date AS d")
    return cur.fetchone()["d"]


def _rows(cur, report_type: str, start: dt.date, end: dt.date, branch: str | None = None) -> list[dict]:
    """Rows of each branch's latest accepted file per day: [{branch, branch_id, day, data}]."""
    cur.execute("""WITH latest AS (
                     SELECT DISTINCT ON (s.branch_id, s.business_date) s.id, s.branch_id, s.business_date, s.processing
                       FROM submissions s JOIN report_types rt ON rt.id = s.report_type_id
                      WHERE rt.code = %s AND s.business_date BETWEEN %s AND %s
                        AND (%s::uuid IS NULL OR s.branch_id = %s::uuid)
                      ORDER BY s.branch_id, s.business_date, s.received_at DESC)
                   SELECT b.code AS branch, l.branch_id, l.business_date AS day, r.data
                     FROM latest l JOIN branches b ON b.id = l.branch_id
                     JOIN submission_rows r ON r.submission_id = l.id
                    WHERE l.processing = 'accepted'""", (report_type, start, end, branch, branch))
    return cur.fetchall()


def _num(v) -> Decimal:
    try:
        return Decimal(str(v)) if v not in (None, "") else Decimal(0)
    except InvalidOperation:
        return Decimal(0)


def _cell(v) -> str:
    """Stored numbers come back as floats: 4.0 is shown and sent again as 4."""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return "" if v is None else str(v)


def _money(v: Decimal) -> str:
    return str(v.quantize(Decimal("0.01")))


def _scope(user: User, branch_id: str | None) -> str | None:
    """Submitters see their own branch only; staff may pick one or see all."""
    if user.role == "submitter":
        return user.branch_id
    return as_uuid(branch_id, "branch") if branch_id else None


# ---------- same as last time ----------

@router.get("/parties")
def parties(branch_id: str | None = None, user: User = Depends(require("submitter", *STAFF))):
    """Shops that ordered in the last 90 days, most recent first: the list to pick from."""
    with tx(user.tenant_id, user.id) as cur:
        today = _today(cur)
        last: dict[str, dt.date] = {}
        for r in _rows(cur, MEMO, today - dt.timedelta(days=LOOKBACK_DAYS), today, _scope(user, branch_id)):
            p = (r["data"].get("party") or "").strip()
            if p and r["day"] >= last.get(p, dt.date.min):
                last[p] = r["day"]
        return [{"party": p, "last_order": str(d)} for p, d in sorted(last.items(), key=lambda x: x[1], reverse=True)]


@router.get("/last-order")
def last_order(party: str = Query(min_length=1, max_length=200), branch_id: str | None = None,
               user: User = Depends(require("submitter", *STAFF))):
    """The shop's latest memo as a draft: same products and rates, new memo number; quantities to check."""
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT code, name, fields, key_fields, rules FROM report_types WHERE code = %s", (MEMO,))
        rt = cur.fetchone()
        if not rt:
            raise HTTPException(422, "The order memo is not set up (apply the distributor model in Setup)")
        today = _today(cur)
        mine = [r for r in _rows(cur, MEMO, today - dt.timedelta(days=LOOKBACK_DAYS), today, _scope(user, branch_id))
                if (r["data"].get("party") or "").strip().casefold() == party.strip().casefold()]
        if not mine:
            raise HTTPException(404, "No earlier order from this shop in the last 90 days")
        day = max(r["day"] for r in mine)
        on_day = [r for r in mine if r["day"] == day]
        memo = max((str(r["data"].get("memo_no") or "") for r in on_day), key=lambda m: (len(m), m))
        names = [f["name"] for f in rt["fields"]]
        keep = ("dsr", "party", "sku", "qty", "rate", "amount")
        rows = [{n: (_cell(r["data"].get(n)) if n in keep else "") for n in names}
                for r in on_day if str(r["data"].get("memo_no") or "") == memo]
        return {"report_type": rt["code"], "report_name": rt["name"], "business_date": str(today),
                "fields": rt["fields"], "rows": rows, "issues": _check(rt, rows, cur),
                "check": [{"row": i + 1, "field": "qty"} for i in range(len(rows))],
                "question": "", "photos": [], "repeat_of": {"memo_no": memo, "date": str(day)}}


# ---------- a DSR's own page ----------

@router.get("/dsrs")
def dsrs(branch_id: str | None = None, user: User = Depends(require("submitter", *READERS))):
    with tx(user.tenant_id, user.id) as cur:
        today = _today(cur)
        scope = _scope(user, branch_id)
        names = {(r["data"].get("dsr") or "").strip() for rt in (MEMO, "dsr_sales")
                 for r in _rows(cur, rt, today - dt.timedelta(days=60), today, scope)}
        cur.execute("SELECT DISTINCT dsr FROM beat_plans WHERE %s::uuid IS NULL OR branch_id = %s::uuid", (scope, scope))
        names |= {r["dsr"] for r in cur.fetchall()}  # a new DSR can check in before their first report
        return sorted(n for n in names if n)


@router.get("/dsr")
def dsr_page(dsr: str = Query(min_length=1, max_length=100), branch_id: str | None = None,
             user: User = Depends(require("submitter", *READERS))):
    who = dsr.strip().casefold()
    mine = lambda r: (r["data"].get("dsr") or "").strip().casefold() == who
    with tx(user.tenant_id, user.id) as cur:
        today = _today(cur)
        scope = _scope(user, branch_id)
        month = today.replace(day=1)
        memos = [r for r in _rows(cur, MEMO, today, today, scope) if mine(r)]
        sales = [r for r in _rows(cur, "dsr_sales", month, today, scope) if mine(r)]
        code = None
        if scope:
            cur.execute("SELECT code FROM branches WHERE id = %s", (scope,))
            code = (cur.fetchone() or {}).get("code")
        overdue = None
        try:
            for x in dues.ageing(cur, today)["dsrs"]:
                if x["dsr"].strip().casefold() == who:
                    items = [i for i in x["items"] if not scope or i["branch"] == code]
                    overdue = {"total": _money(sum((Decimal(i["due"]) for i in items), Decimal(0))), "items": items}
        except ValueError:
            pass  # no party dues report: the page simply has no collection list
        # the month's target: this DSR's rows in the branches the user can see (one branch for a submitter)
        cur.execute("SELECT sum(amount) AS t FROM dsr_targets WHERE month = %s AND dsr_norm = %s"
                    " AND (%s::uuid IS NULL OR branch_id = %s::uuid)", (month, name_norm(dsr), scope, scope))
        target = cur.fetchone()["t"]
        sold = sum((_num(r["data"].get("amount")) for r in sales), Decimal(0))
        plan = None
        if target:
            selling = selling_days(cur, month, calendar.monthrange(today.year, today.month)[1])
            left = sum(1 for d in selling if d > today)  # today's sales may still come in, so today is not "left"
            plan = {"target": _money(target), "achieved_pct": float(round(sold / target * 100, 1)),
                    "selling_days_left": left,
                    "need_per_day": _money(max(target - sold, Decimal(0)) / left) if left else None}
        return {"dsr": dsr.strip(), "date": str(today), "target": plan,
                "cross_sell": cross_sell(cur, today, scope, who),
                "today": {"memos": len({str(r["data"].get("memo_no")) for r in memos}),
                          "shops": len({(r["data"].get("party") or "").strip().casefold() for r in memos}),
                          "amount": _money(sum((_num(r["data"].get("amount")) for r in memos), Decimal(0)))},
                "month": {"days_reported": len({r["day"] for r in sales}),
                          "sales": _money(sum((_num(r["data"].get("amount")) for r in sales), Decimal(0))),
                          "returns": _money(sum((_num(r["data"].get("returns")) for r in sales), Decimal(0)))},
                "overdue": overdue}


# ---------- lost shops ----------

def lost_shops(cur, as_of: dt.date) -> list[dict]:
    shops: dict[tuple, dict] = {}
    for r in _rows(cur, MEMO, as_of - dt.timedelta(days=LOOKBACK_DAYS), as_of):
        p = (r["data"].get("party") or "").strip()
        if not p:
            continue
        s = shops.setdefault((r["branch"], p.casefold()), {"branch": r["branch"], "party": p, "days": {}, "dsr": ""})
        s["days"].setdefault(r["day"], Decimal(0))
        s["days"][r["day"]] += _num(r["data"].get("amount"))
        if r["day"] == max(s["days"]) and r["data"].get("dsr"):
            s["dsr"] = r["data"]["dsr"]
    out = []
    for s in shops.values():
        days = sorted(s["days"])
        if len(days) < REGULAR_ORDER_DAYS:
            continue
        gap = statistics.median((b - a).days for a, b in zip(days, days[1:]))
        since = (as_of - days[-1]).days
        if since >= max(LOST_MIN_DAYS, 2 * gap):
            out.append({"branch": s["branch"], "party": s["party"], "dsr": s["dsr"], "last_order": str(days[-1]),
                        "days_since": since, "usual_gap_days": round(gap, 1), "order_days": len(days),
                        "avg_order": _money(sum(s["days"].values()) / len(days))})
    return sorted(out, key=lambda x: -x["days_since"])


@router.get("/lost-shops")
def get_lost_shops(user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        today = _today(cur)
        return {"as_of": str(today), "min_days": LOST_MIN_DAYS, "shops": lost_shops(cur, today)}


# ---------- stock cover ----------

def stock_cover(cur, as_of: dt.date) -> list[dict]:
    """Per branch and SKU: closing stock / average daily ordered quantity. shortcut: assumes the memo quantity and
    the stock quantity use the same unit (cases or pieces); add a unit factor per SKU if a company mixes them."""
    sold: dict[tuple, Decimal] = {}
    for r in _rows(cur, MEMO, as_of - dt.timedelta(days=RATE_DAYS - 1), as_of):
        if r["data"].get("sku"):
            key = (r["branch"], code_norm(r["data"]["sku"]))
            sold[key] = sold.get(key, Decimal(0)) + _num(r["data"].get("qty"))
    stock: dict[tuple, tuple] = {}
    for r in sorted(_rows(cur, "stock", as_of - dt.timedelta(days=7), as_of), key=lambda r: r["day"]):
        if r["data"].get("sku"):  # the newest closing of each branch wins (rows are sorted by day)
            key = (r["branch"], code_norm(r["data"]["sku"]))
            stock[key] = (r["data"]["sku"], _num(r["data"].get("qty")), r["day"])
    out = []
    for key, (sku, qty, day) in stock.items():
        per_day = sold.get(key, Decimal(0)) / RATE_DAYS
        if per_day <= 0:
            continue
        left = qty / per_day
        if left <= WARN_DAYS_LEFT:
            out.append({"branch": key[0], "sku": sku, "stock": format(qty.normalize(), "f"), "stock_date": str(day),
                        "per_day": str(per_day.quantize(Decimal("0.1"))), "days_left": float(round(left, 1)),
                        "reorder": max(0, math.ceil(per_day * COVER_DAYS - qty))})
    return sorted(out, key=lambda x: x["days_left"])


@router.get("/stock-cover")
def get_stock_cover(user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        today = _today(cur)
        return {"as_of": str(today), "rate_days": RATE_DAYS, "cover_days": COVER_DAYS, "warn_days": WARN_DAYS_LEFT,
                "items": stock_cover(cur, today)}


# ---------- cross-sell ----------

def cross_sell(cur, as_of: dt.date, scope: str | None, dsr_norm: str) -> list[dict]:
    """For the DSR's shops (by order value, last 90 days): the branch's most widely bought products this shop
    has never ordered. Popular = bought by the most shops in the same branch."""
    rows = _rows(cur, MEMO, as_of - dt.timedelta(days=LOOKBACK_DAYS), as_of, scope)
    shops_of: dict[str, dict[str, set]] = {}  # branch -> sku -> shops
    shop: dict[tuple, dict] = {}
    for r in rows:
        d = r["data"]
        party, sku = name_norm(d.get("party")), code_norm(d.get("sku") or "")
        if not party or not sku:
            continue
        shops_of.setdefault(r["branch"], {}).setdefault(sku, set()).add(party)
        if name_norm(d.get("dsr")) == dsr_norm:
            x = shop.setdefault((r["branch"], party), {"branch": r["branch"], "party": (d.get("party") or "").strip(),
                                                        "value": Decimal(0), "skus": set()})
            x["value"] += _num(d.get("amount"))
            x["skus"].add(sku)
    cur.execute("SELECT code_norm, code, name FROM skus WHERE active")
    names = {s["code_norm"]: (s["code"], s["name"]) for s in cur.fetchall()}
    out = []
    for x in sorted(shop.values(), key=lambda x: -x["value"]):
        by_shops = shops_of.get(x["branch"], {})
        popular = sorted(by_shops, key=lambda k: (-len(by_shops[k]), k))[:POPULAR]
        missing = [k for k in popular if k not in x["skus"]]
        if missing:
            out.append({"branch": x["branch"], "party": x["party"],
                        "offer": [{"sku": names.get(k, (k, ""))[0], "name": names.get(k, (k, ""))[1],
                                   "shops": len(by_shops[k])} for k in missing]})
        if len(out) >= CROSS_SELL_SHOPS:
            break
    return out


# ---------- credit check ----------

def credit_check(cur, branch_id: str, orders: dict[str, Decimal], as_of: dt.date) -> list[dict]:
    """orders: {party as written: this order's value}. A warning per party that is over its limit with this order,
    or has dues older than 60 days. Warns only: whether to deliver is the depot's decision."""
    cur.execute("SELECT code FROM branches WHERE id = %s", (branch_id,))
    b = cur.fetchone()
    if not b or not orders:
        return []
    cur.execute("SELECT name_norm, credit_limit FROM parties WHERE branch_id = %s AND name_norm = ANY(%s)",
                (branch_id, [name_norm(p) for p in orders]))
    limits = {r["name_norm"]: r["credit_limit"] for r in cur.fetchall()}
    try:
        owed = {name_norm(p["party"]): p for p in dues.ageing(cur, as_of)["parties"] if p["branch"] == b["code"]}
    except ValueError:
        owed = {}  # no party dues report: only a limit with nothing owed, so nothing to warn about
    out = []
    for party, value in orders.items():
        key = name_norm(party)
        p = owed.get(key)
        due = Decimal(p["total"]) if p else Decimal(0)
        old = Decimal(p["d61_90"]) + Decimal(p["d90_plus"]) if p else Decimal(0)
        limit = limits.get(key)
        over = limit is not None and due + value > limit
        if over or old > 0:
            out.append({"party": party, "due": _money(due), "order": _money(value), "old_due": _money(old),
                        "old_days": OLD_DUE_DAYS, "limit": _money(limit) if limit is not None else None,
                        "over_limit": over, "after_order": _money(due + value)})
    return out


def order_values(rows: list[dict]) -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for r in rows:
        party = (r.get("party") or "").strip()
        if party:
            out[party] = out.get(party, Decimal(0)) + _num(r.get("amount"))
    return out


class CreditIn(BaseModel):
    branch_id: str | None = None
    rows: list[dict[str, str | None]] = Field(max_length=200)


@router.post("/credit")
def post_credit(body: CreditIn, user: User = Depends(require("submitter", *STAFF))):
    """The confirm screen asks this as the sender edits an order memo draft."""
    branch = _scope(user, body.branch_id)
    if not branch:
        raise HTTPException(422, "branch_id is required")
    with tx(user.tenant_id, user.id) as cur:
        return credit_check(cur, branch, order_values(body.rows), _today(cur))
