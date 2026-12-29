"""Party dues ageing: from each branch's latest accepted 'party_dues' file (unpaid invoices that evening), how much is
owed and for how long, per party and per DSR. Pure arithmetic over accepted rows, nothing estimated."""
import datetime as dt
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query

from .db import tx
from .deps import User, require

router = APIRouter(prefix="/dues")

REPORT_TYPE = "party_dues"
BUCKETS = ("d0_30", "d31_60", "d61_90", "d90_plus")
# shortcut: one credit period for everyone; per-party credit days would need a party master, add it when asked
OVERDUE_AFTER = 30
SNAPSHOT_DAYS = 7  # a branch whose newest dues file is older than this is listed as stale, not silently used


def bucket(age: int) -> str:
    return "d0_30" if age <= 30 else "d31_60" if age <= 60 else "d61_90" if age <= 90 else "d90_plus"


def _money(v: Decimal) -> str:
    return str(v.quantize(Decimal("0.01")))


def ageing(cur, as_of: dt.date) -> dict:
    cur.execute("SELECT id FROM report_types WHERE code = %s", (REPORT_TYPE,))
    rt = cur.fetchone()
    if not rt:
        raise ValueError("The party dues report is not set up (apply the distributor model in Setup)")
    # each branch's newest accepted dues file on or before as_of (dues are a snapshot, not a daily flow)
    cur.execute("""SELECT DISTINCT ON (s.branch_id) s.id, s.business_date, b.code
                     FROM submissions s JOIN branches b ON b.id = s.branch_id
                    WHERE s.report_type_id = %s AND s.processing = 'accepted' AND s.business_date <= %s
                    ORDER BY s.branch_id, s.business_date DESC, s.received_at DESC""", (rt["id"], as_of))
    files = cur.fetchall()
    stale = [{"branch": f["code"], "as_of": str(f["business_date"])} for f in files
             if (as_of - f["business_date"]).days > SNAPSHOT_DAYS]
    used = {f["id"]: f for f in files if (as_of - f["business_date"]).days <= SNAPSHOT_DAYS}
    cur.execute("SELECT submission_id, data FROM submission_rows WHERE submission_id = ANY(%s)", (list(used),))
    zero = lambda: {b: Decimal(0) for b in BUCKETS}
    total, parties, dsrs = zero(), {}, {}
    for r in cur.fetchall():
        d = r["data"]
        amount = Decimal(str(d.get("due_amount") or 0))
        if amount <= 0:
            continue
        age = max((as_of - dt.date.fromisoformat(str(d["invoice_date"])[:10])).days, 0)
        b = bucket(age)
        branch = used[r["submission_id"]]["code"]
        total[b] += amount
        p = parties.setdefault((branch, d["party"]), {"branch": branch, "party": d["party"], **zero(),
                                                       "oldest_days": 0, "invoices": 0, "dsr": set()})
        p[b] += amount
        p["oldest_days"] = max(p["oldest_days"], age)
        p["invoices"] += 1
        if d.get("dsr"):
            p["dsr"].add(d["dsr"])
        if age > OVERDUE_AFTER:
            key = d.get("dsr") or "(no DSR)"
            x = dsrs.setdefault(key, {"dsr": key, "overdue": Decimal(0), "invoices": 0, "oldest_days": 0, "items": []})
            x["overdue"] += amount
            x["invoices"] += 1
            x["oldest_days"] = max(x["oldest_days"], age)
            x["items"].append({"branch": branch, "party": d["party"], "invoice_no": d["invoice_no"],
                               "invoice_date": str(d["invoice_date"])[:10], "days": age, "due": amount})
    out_parties = []
    for p in sorted(parties.values(), key=lambda p: (-p["d90_plus"], -sum(p[b] for b in BUCKETS), p["party"])):
        out_parties.append({**{k: p[k] for k in ("branch", "party", "oldest_days", "invoices")},
                            **{b: _money(p[b]) for b in BUCKETS}, "total": _money(sum(p[b] for b in BUCKETS)),
                            "dsr": sorted(p["dsr"])})
    out_dsrs = []
    for x in sorted(dsrs.values(), key=lambda x: -x["overdue"]):
        items = sorted(x["items"], key=lambda i: -i["days"])
        out_dsrs.append({"dsr": x["dsr"], "overdue": _money(x["overdue"]), "invoices": x["invoices"],
                         "oldest_days": x["oldest_days"], "items": [{**i, "due": _money(i["due"])} for i in items]})
    return {"as_of": str(as_of), "overdue_after_days": OVERDUE_AFTER,
            "branches": sorted(({"branch": f["code"], "as_of": str(f["business_date"])} for f in used.values()),
                               key=lambda b: b["branch"]),
            "stale": stale, "total": {**{b: _money(total[b]) for b in BUCKETS}, "total": _money(sum(total.values()))},
            "parties": out_parties, "dsrs": out_dsrs}


@router.get("/ageing")
def get_ageing(as_of: dt.date | None = Query(None), user: User = Depends(require("admin", "mis_officer", "approver", "viewer"))):
    with tx(user.tenant_id, user.id) as cur:
        if as_of is None:
            cur.execute("SELECT (now() AT TIME ZONE 'Asia/Dhaka')::date AS d")
            as_of = cur.fetchone()["d"]
        try:
            return ageing(cur, as_of)
        except ValueError as e:
            raise HTTPException(422, str(e))
