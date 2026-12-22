"""Reconciliation: compare two sources per branch for one business date. Rule-based and deterministic.

Matching per branch (left side is summed, right side kept as separate records, e.g. several bank deposits):
  exact       one right record equal to the left total
  tolerance   one right record within the tolerance
  group       several right records whose sum is within the tolerance (many-to-one)
  difference  both sides present, outside the tolerance          -> exception
  left_only   left present, nothing on the right                  -> exception
  right_only  right present, nothing on the left (or left missing) -> exception
Exceptions need a written explanation before a second person can sign off. Nothing is ever written back to a source.
"""
from collections import defaultdict
from decimal import Decimal

from .parse import code_norm

EXCEPTIONS = ("difference", "left_only", "right_only")
CENT = Decimal("0.01")


def match(left: dict[str, list[tuple[Decimal, dict]]], right: dict[str, list[tuple[Decimal, dict]]],
          tol_abs: Decimal, tol_pct: Decimal) -> list[dict]:
    """left/right: {branch_code: [(amount, source), ...]}. Returns one item per branch."""
    items = []
    for key in sorted(set(left) | set(right)):
        ls, rs = left.get(key, []), right.get(key, [])
        l_total = sum((a for a, _ in ls), Decimal(0)) if ls else None
        r_total = sum((a for a, _ in rs), Decimal(0)) if rs else None
        if l_total is None:
            kind = "right_only"
        elif r_total is None:
            kind = "left_only"
        else:
            tolerance = max(tol_abs, abs(l_total) * tol_pct / 100)
            diff = abs(r_total - l_total)
            if diff > tolerance:
                kind = "difference"
            elif len(rs) > 1:
                kind = "group"
            else:
                kind = "exact" if diff == 0 else "tolerance"
        items.append({
            "branch_code": key, "kind": kind,
            "left_amount": l_total, "right_amount": r_total,
            "difference": (r_total or Decimal(0)) - (l_total or Decimal(0)),
            "sources": {"left": [s for _, s in ls], "right": [s for _, s in rs]},
        })
    return items


def load_side(cur, side: dict, business_date) -> dict[str, list[tuple[Decimal, dict]]]:
    """Accepted rows of the latest file per branch for that date, keyed by branch code."""
    cur.execute("""SELECT DISTINCT ON (s.branch_id) s.id, s.processing, s.original_name, b.code AS branch_code
                     FROM submissions s JOIN branches b ON b.id = s.branch_id
                     JOIN report_types rt ON rt.id = s.report_type_id
                    WHERE rt.code = %s AND s.business_date = %s
                    ORDER BY s.branch_id, s.received_at DESC""", (side["report_type"], business_date))
    subs = [s for s in cur.fetchall() if s["processing"] == "accepted"]
    if not subs:
        return {}
    cur.execute("SELECT submission_id, source_row, data FROM submission_rows WHERE submission_id = ANY(%s)"
                " ORDER BY submission_id, source_row", ([s["id"] for s in subs],))
    by_sub = {s["id"]: s for s in subs}
    out = defaultdict(list)
    for r in cur.fetchall():
        amount = r["data"].get(side["amount_field"])
        if amount is None:
            continue
        sub = by_sub[r["submission_id"]]
        field = side.get("branch_field")
        key = code_norm(r["data"].get(field) or "") if field else code_norm(sub["branch_code"])
        if not key:
            continue
        out[key].append((Decimal(str(amount)).quantize(CENT),
                         {"submission_id": str(sub["id"]), "file": sub["original_name"], "row": r["source_row"]}))
    return out


def summarise(items: list[dict]) -> dict:
    counts = {k: 0 for k in ("exact", "tolerance", "group", *EXCEPTIONS)}
    for i in items:
        counts[i["kind"]] += 1
    left = sum((i["left_amount"] for i in items if i["left_amount"] is not None), Decimal(0))
    right = sum((i["right_amount"] for i in items if i["right_amount"] is not None), Decimal(0))
    return {"counts": counts, "exceptions": sum(counts[k] for k in EXCEPTIONS), "branches": len(items),
            "left_total": str(left.quantize(CENT)), "right_total": str(right.quantize(CENT)),
            "net_difference": str((right - left).quantize(CENT))}
