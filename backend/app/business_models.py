"""Ready MIS models per kind of business (docs/MIS_MODELS.md): report types with their checks, KPIs, reports and
reconciliations. A company applies one or more in Setup; the intake, validation and approval engine is shared.

Applying is idempotent and never overwrites: a report type, KPI or reconciliation that already exists (same code)
is left as it is. Headcount is totals per department only: no names, IDs or punch times.
"""
import json

from fastapi import APIRouter, Depends, HTTPException

from . import audit
from .db import tx
from .deps import User, require
from .portal import STAFF


def _f(name, label, type="number", required=False, **extra):
    return {"name": name, "label": label, "type": type, "required": required,
            **({"min": 0} if type in ("number", "integer") else {}), **extra}


def _rt(code, name, cutoff, fields, key_fields=(), rules=(), head_office=False, optional=False):
    """head_office: one sender, picked in Setup. optional: only the branches picked in Setup send it."""
    return {"code": code, "name": name, "cutoff": cutoff, "fields": fields, "key_fields": list(key_fields),
            "rules": list(rules), "head_office": head_office, "optional": optional}


def _lte(small, big, severity="warn"):
    return {"type": "lte", "fields": [small], "equals": big, "severity": severity}


# Negative stock is not refused: the stock report lists it as a data problem for the branch to check.
STOCK = _rt("stock", "Closing stock", "23:00",
            [_f("sku", "SKU", "text", True, lookup="sku"),
             {"name": "qty", "label": "Closing qty", "type": "number", "required": True}], ["sku"])

# POS export: one row per bill line. The same item twice on a bill is normal (scanned twice), so only bill + line
# number is a duplicate; without a line number that check is off. Returns are negative lines (qty and amount both
# negative: qty x price = amount still holds, so a sign mix-up is caught by the same rule).
POS = _rt("pos_lines", "POS sales lines", "23:30",
          [_f("bill_no", "Bill no", "text", True), _f("line_no", "Line no", "integer"),
           _f("sku", "SKU", "text", True, lookup="sku", severity="warn"),
           {"name": "qty", "label": "Qty", "type": "number", "required": True}, _f("price", "Price"),
           {"name": "amount", "label": "Amount", "type": "number", "required": True}],
          ["bill_no", "line_no"], [{"type": "product", "fields": ["qty", "price"], "equals": "amount", "severity": "warn"}],
          optional=True)

# KPI: (code, name, report type, field, calculation, denominator, unit)
MODELS = {
    "retail": {
        "name": "Retail chain / supershop",
        "report_types": [
            _rt("store_day", "Daily store closing", "10:00",
                [_f("bills", "Bills", "integer", True), _f("net_sales", "Net sales", required=True), _f("discount", "Discount"),
                 _f("returns", "Returns"), _f("cash", "Cash"), _f("card", "Card"), _f("mfs", "bKash/Nagad")],
                rules=[{"type": "sum", "fields": ["cash", "card", "mfs"], "equals": "net_sales", "severity": "warn"}]),
            STOCK,
            _rt("bank", "Bank deposits", "18:00",
                [_f("branch", "Branch", "text", True), _f("ref", "Reference", "text"), _f("amount", "Amount", required=True)],
                head_office=True),
            POS,
        ],
        "kpis": [("store_sales", "Net sales", "store_day", "net_sales", "sum", None, "Tk"),
                 ("store_bills", "Bills", "store_day", "bills", "sum", None, "bills"),
                 ("store_avg_bill", "Average bill", "store_day", "net_sales", "per", "bills", "Tk"),
                 ("store_return_pct", "Returns", "store_day", "returns", "ratio", "net_sales", "%"),
                 ("store_discount_pct", "Discount", "store_day", "discount", "ratio", "net_sales", "%"),
                 ("store_target", "MTD target achievement", "store_day", "net_sales", "achievement", None, "%"),
                 ("pos_sales", "POS net sales", "pos_lines", "amount", "sum", None, "Tk"),
                 ("pos_bills", "POS bills", "pos_lines", "bill_no", "distinct", None, "bills"),
                 ("pos_avg_bill", "POS average bill", "pos_lines", "amount", "per_distinct", "bill_no", "Tk"),
                 ("pos_returns", "POS returns", "pos_lines", "amount", "returns", None, "Tk")],
        "masters": ["skus", "targets"],
        "reports": [("sales_flash", "store_day", "net_sales"), ("stock_position", "stock", None),
                    ("daily_summary", "store_day", None), ("daily_summary", "pos_lines", None)],
        "recons": [("store_cash_vs_bank", "Store cash vs bank deposits",
                    {"report_type": "store_day", "amount_field": "cash", "branch_field": None, "label": "Store cash"},
                    {"report_type": "bank", "amount_field": "amount", "branch_field": "branch", "label": "Bank deposits"})],
    },
    "distributor": {
        "name": "FMCG distributor",
        "report_types": [
            _rt("dsr_sales", "DSR daily sales", "21:00",
                [_f("dsr", "DSR", "text", True), _f("route", "Route", "text"), _f("visits", "Outlets visited", "integer"),
                 _f("orders", "Orders", "integer"), _f("lines", "Order lines", "integer"),
                 _f("amount", "Sales amount", required=True), _f("returns", "Returns")],
                ["dsr"], [_lte("orders", "visits"), _lte("orders", "lines")]),
            _rt("collections", "Daily collections", "21:00",
                [_f("party", "Party", "text", True), _f("invoice_no", "Invoice no", "text"),
                 _f("amount", "Amount", required=True), _f("mode", "Mode (cash/bank/bKash)", "text"),
                 _f("dsr", "DSR", "text")]),
            # What each DSR paid in (bank, bKash, Nagad, cash to the office): set against collections = cash in hand.
            _rt("deposits", "DSR cash deposits", "21:00",
                [_f("dsr", "DSR", "text", True), _f("amount", "Amount", required=True),
                 _f("mode", "Mode (bank/bKash/Nagad/office)", "text"), _f("ref", "Reference", "text")], optional=True),
            # Damage and expiry returns from shops (photo as evidence when sent as a message): the return-to-company list.
            _rt("returns", "Damage and expiry returns", "21:00",
                [_f("party", "Shop / party", "text"), _f("sku", "SKU", "text", True, lookup="sku", severity="warn"),
                 _f("batch", "Batch", "text"), _f("qty", "Qty", required=True),
                 _f("reason", "Reason (damage/expiry/other)", "text", True), _f("dsr", "DSR", "text")], optional=True),
            # Closing stock by batch, for expiry alerts (the plain closing stock stays as it is).
            _rt("stock_batches", "Stock by batch and expiry", "23:00",
                [_f("sku", "SKU", "text", True, lookup="sku"), _f("batch", "Batch", "text", True),
                 _f("expiry", "Expiry date", "date", True), _f("qty", "Qty", required=True)],
                ["sku", "batch"], optional=True),
            # Shop order memo, usually sent as a photo: one row per memo line. The reader fills line_no in order.
            _rt("order_memo", "Shop order memos", "21:00",
                [_f("memo_no", "Memo no", "text", True), _f("line_no", "Line no", "integer", True),
                 _f("dsr", "DSR", "text"), _f("party", "Shop / party", "text", True),
                 _f("sku", "SKU", "text", True, lookup="sku", severity="warn"),
                 _f("qty", "Qty", required=True), _f("rate", "Rate"), _f("amount", "Amount", required=True),
                 _f("memo_total", "Memo total (as written)"), _f("free_qty", "Free qty (scheme)")],
                ["memo_no", "line_no"], [{"type": "product", "fields": ["qty", "rate"], "equals": "amount",
                                          "severity": "warn"},
                                         {"type": "group_total", "fields": ["amount", "memo_no"], "equals": "memo_total",
                                          "severity": "warn"},
                                         # the same memo number on another day or depot: a copy or a re-sent memo
                                         {"type": "not_seen_before", "fields": ["memo_no"], "equals": "memo_no",
                                          "severity": "warn"}], optional=True),
            # Unpaid invoices as they stand that evening (from Tally or the depot's ledger): one row per invoice.
            # Gives the dues ageing (0-30 / 31-60 / 61-90 / 90+ days) and each DSR's overdue list.
            _rt("party_dues", "Party dues (unpaid invoices)", "21:00",
                [_f("party", "Party", "text", True), _f("invoice_no", "Invoice no", "text", True),
                 _f("invoice_date", "Invoice date", "date", True), _f("dsr", "DSR", "text"),
                 _f("due_amount", "Amount still due", required=True)],
                ["invoice_no"], optional=True),
            STOCK,
        ],
        "kpis": [("dsr_sales", "Sales", "dsr_sales", "amount", "sum", None, "Tk"),
                 ("memo_value", "Order memo value", "order_memo", "amount", "sum", None, "Tk"),
                 ("memo_count", "Order memos", "order_memo", "memo_no", "distinct", None, "memos"),
                 ("dsr_strike_rate", "Strike rate", "dsr_sales", "orders", "ratio", "visits", "%"),
                 ("dsr_lpc", "Lines per call", "dsr_sales", "lines", "per", "orders", "lines"),
                 ("dsr_return_pct", "Returns", "dsr_sales", "returns", "ratio", "amount", "%"),
                 ("dsr_collection", "Collections", "collections", "amount", "sum", None, "Tk"),
                 ("dsr_target", "MTD target achievement", "dsr_sales", "amount", "achievement", None, "%")],
        "masters": ["skus", "targets"],
        "reports": [("sales_flash", "dsr_sales", "amount"), ("stock_position", "stock", None),
                    ("daily_summary", "dsr_sales", None)],
        "recons": [],
    },
    "garments": {
        "name": "Garments factory",
        "report_types": [
            _rt("production", "Daily production", "11:00",
                [_f("line", "Line", "text", True), _f("style", "Style / product", "text"),
                 _f("target_qty", "Target qty", "integer"), _f("produced_qty", "Produced qty", "integer", True),
                 _f("checked_qty", "QC checked qty", "integer"), _f("defects", "Defects found", "integer"),
                 _f("rejected_qty", "Rejected qty", "integer"), _f("operators", "Operators", "integer")],
                ["line", "style"], [_lte("rejected_qty", "produced_qty", "block"), _lte("checked_qty", "produced_qty")]),
            _rt("headcount", "Daily headcount", "11:00",
                [_f("department", "Department", "text", True), _f("on_roll", "On roll", "integer", True),
                 _f("present", "Present", "integer", True), _f("absent", "Absent", "integer"), _f("leave", "On leave", "integer"),
                 _f("late", "Late", "integer")],
                ["department"], [{"type": "sum", "fields": ["present", "absent", "leave"], "equals": "on_roll", "severity": "warn"},
                                 _lte("late", "present")]),
        ],
        "kpis": [("prod_achievement", "Production vs target", "production", "produced_qty", "ratio", "target_qty", "%"),
                 ("prod_dhu", "DHU (defects per 100 checked)", "production", "defects", "ratio", "checked_qty", "%"),
                 ("prod_rejection", "Rejection rate", "production", "rejected_qty", "ratio", "produced_qty", "%"),
                 ("prod_output", "Pieces produced", "production", "produced_qty", "sum", None, "pcs"),
                 ("attendance_rate", "Attendance rate", "headcount", "present", "ratio", "on_roll", "%"),
                 ("absent_total", "People absent", "headcount", "absent", "sum", None, "people")],
        "masters": [],
        "reports": [("daily_summary", "production", None), ("daily_summary", "headcount", None)],
        "recons": [],
    },
    "restaurant": {
        "name": "Restaurant chain",
        "report_types": [
            _rt("outlet_day", "Daily outlet closing", "11:00",
                [_f("bills", "Bills", "integer", True), _f("covers", "Covers (guests)", "integer"),
                 _f("net_sales", "Net sales", required=True), _f("discount", "Discount"),
                 _f("food_cost", "Food cost (ingredients used)"), _f("wastage", "Wastage value")]),
        ],
        "kpis": [("outlet_sales", "Net sales", "outlet_day", "net_sales", "sum", None, "Tk"),
                 ("outlet_avg_check", "Average check", "outlet_day", "net_sales", "per", "bills", "Tk"),
                 ("outlet_covers", "Covers", "outlet_day", "covers", "sum", None, "guests"),
                 ("outlet_food_cost_pct", "Food cost", "outlet_day", "food_cost", "ratio", "net_sales", "%"),
                 ("outlet_wastage_pct", "Wastage", "outlet_day", "wastage", "ratio", "food_cost", "%"),
                 ("outlet_target", "MTD target achievement", "outlet_day", "net_sales", "achievement", None, "%")],
        "masters": ["targets"],
        "reports": [("sales_flash", "outlet_day", "net_sales"), ("daily_summary", "outlet_day", None)],
        "recons": [],
    },
}

router = APIRouter(prefix="/models")


@router.get("")
def list_models(user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT code FROM report_types")
        have = {r["code"] for r in cur.fetchall()}
    return [{"key": k, "name": m["name"],
             "applied": all(rt["code"] in have for rt in m["report_types"]),
             "report_types": [{"code": rt["code"], "name": rt["name"], "cutoff": rt["cutoff"],
                               "fields": [f["label"] for f in rt["fields"]], "head_office": rt["head_office"],
                               "optional": rt["optional"]}
                              for rt in m["report_types"]],
             "kpis": [{"code": k[0], "name": k[1], "unit": k[6]} for k in m["kpis"]],
             "masters": m["masters"], "reports": list(dict.fromkeys(r[0] for r in m["reports"])),
             "recons": [r[1] for r in m["recons"]]} for k, m in MODELS.items()]


@router.post("/{key}")
def apply_model(key: str, user: User = Depends(require(*STAFF))):
    m = MODELS.get(key)
    if not m:
        raise HTTPException(404, "Unknown model")
    created = []
    with tx(user.tenant_id, user.id) as cur:
        for rt in m["report_types"]:
            # head-office and optional reports: nobody is expected until the admin picks who sends them in Setup
            cur.execute("INSERT INTO report_types (tenant_id, code, name, cutoff, fields, key_fields, rules, expected_branches)"
                        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s::uuid[]) ON CONFLICT (tenant_id, code) DO NOTHING RETURNING id",
                        (user.tenant_id, rt["code"], rt["name"], rt["cutoff"], json.dumps(rt["fields"]), rt["key_fields"],
                         json.dumps(rt["rules"]), [] if rt["head_office"] or rt["optional"] else None))
            if cur.fetchone():
                created.append(f"report_type:{rt['code']}")
                continue
            # already there: add the model's newer optional fields (e.g. collections.dsr); never change existing ones
            cur.execute("SELECT fields FROM report_types WHERE code = %s", (rt["code"],))
            have = {f["name"] for f in cur.fetchone()["fields"]}
            extra = [f for f in rt["fields"] if f["name"] not in have and not f.get("required")]
            if extra:
                cur.execute("UPDATE report_types SET fields = fields || %s::jsonb WHERE code = %s",
                            (json.dumps(extra), rt["code"]))
                created += [f"field:{rt['code']}.{f['name']}" for f in extra]
        for code, name, rt_code, field, agg, denominator, unit in m["kpis"]:
            cur.execute("INSERT INTO kpis (tenant_id, code, version, name, report_type, field, agg, denominator, unit,"
                        " created_by) SELECT %s, %s, 1, %s, %s, %s, %s, %s, %s, %s"
                        " WHERE NOT EXISTS (SELECT 1 FROM kpis WHERE code = %s) RETURNING id",
                        (user.tenant_id, code, name, rt_code, field, agg, denominator, unit, user.id, code))
            if cur.fetchone():
                created.append(f"kpi:{code}")
        for code, name, left, right in m["recons"]:
            cur.execute("INSERT INTO recon_defs (tenant_id, code, name, left_side, right_side, tolerance_abs)"
                        " VALUES (%s, %s, %s, %s, %s, 1) ON CONFLICT (tenant_id, code) DO NOTHING RETURNING id",
                        (user.tenant_id, code, name, json.dumps(left), json.dumps(right)))
            if cur.fetchone():
                created.append(f"recon:{code}")
        audit.record(cur, user.tenant_id, user.id, "model.applied", f"model:{key}", {"created": created})
    return {"model": key, "created": created}
