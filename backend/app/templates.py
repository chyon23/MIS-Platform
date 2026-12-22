"""Ready-made report types with their checks and KPIs: production (RMG and factories) and daily headcount.

Headcount is deliberately totals per department: no names, employee IDs or punch times, so the platform never
holds personal attendance data. Anything already there (same code) is left unchanged.
"""
import json

from fastapi import APIRouter, Depends, HTTPException

from . import audit
from .db import tx
from .deps import User, require
from .portal import STAFF


def _f(name, label, type="integer", required=False, **extra):
    return {"name": name, "label": label, "type": type, "required": required, **({"min": 0} if type == "integer" else {}),
            **extra}


TEMPLATES = {
    "production": {
        "code": "production", "name": "Daily production", "cutoff": "11:00",
        "description": "Per line and style: target, produced and rejected pieces.",
        "fields": [_f("line", "Line", "text", True), _f("style", "Style / product", "text"),
                   _f("target_qty", "Target qty"), _f("produced_qty", "Produced qty", required=True),
                   _f("rejected_qty", "Rejected qty"), _f("operators", "Operators")],
        "key_fields": ["line", "style"],
        "rules": [{"type": "lte", "fields": ["rejected_qty"], "equals": "produced_qty", "severity": "block"}],
        "kpis": [("prod_achievement", "Production vs target", "ratio", "produced_qty", "target_qty", "%"),
                 ("prod_rejection", "Rejection rate", "ratio", "rejected_qty", "produced_qty", "%"),
                 ("prod_output", "Pieces produced", "sum", "produced_qty", None, "pcs")],
    },
    "headcount": {
        "code": "headcount", "name": "Daily headcount", "cutoff": "11:00",
        "description": "Totals per department only (no names or IDs): on roll, present, absent, leave, late.",
        "fields": [_f("department", "Department", "text", True), _f("on_roll", "On roll", required=True),
                   _f("present", "Present", required=True), _f("absent", "Absent"), _f("leave", "On leave"),
                   _f("late", "Late")],
        "key_fields": ["department"],
        "rules": [{"type": "sum", "fields": ["present", "absent", "leave"], "equals": "on_roll", "severity": "warn"},
                  {"type": "lte", "fields": ["late"], "equals": "present", "severity": "warn"}],
        "kpis": [("attendance_rate", "Attendance rate", "ratio", "present", "on_roll", "%"),
                 ("absent_total", "People absent", "sum", "absent", None, "people")],
    },
}

router = APIRouter(prefix="/templates")


@router.get("")
def list_templates(user: User = Depends(require(*STAFF))):
    return [{"key": k, "name": t["name"], "description": t["description"], "report_type": t["code"],
             "kpis": [x[0] for x in t["kpis"]]} for k, t in TEMPLATES.items()]


@router.post("/{key}")
def apply_template(key: str, user: User = Depends(require(*STAFF))):
    t = TEMPLATES.get(key)
    if not t:
        raise HTTPException(404, "Unknown template")
    created = []
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("INSERT INTO report_types (tenant_id, code, name, cutoff, fields, key_fields, rules)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, code) DO NOTHING RETURNING id",
                    (user.tenant_id, t["code"], t["name"], t["cutoff"], json.dumps(t["fields"]), t["key_fields"],
                     json.dumps(t["rules"])))
        if cur.fetchone():
            created.append(f"report_type:{t['code']}")
        for code, name, agg, field, denominator, unit in t["kpis"]:
            cur.execute("INSERT INTO kpis (tenant_id, code, version, name, report_type, field, agg, denominator, unit,"
                        " created_by) SELECT %s, %s, 1, %s, %s, %s, %s, %s, %s, %s"
                        " WHERE NOT EXISTS (SELECT 1 FROM kpis WHERE code = %s) RETURNING id",
                        (user.tenant_id, code, name, t["code"], field, agg, denominator, unit, user.id, code))
            if cur.fetchone():
                created.append(f"kpi:{code}")
        audit.record(cur, user.tenant_id, user.id, "template.applied", f"template:{key}", {"created": created})
    return {"template": key, "created": created}
