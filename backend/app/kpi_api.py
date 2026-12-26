"""KPI dictionary, thresholds and alerts."""
import datetime as dt
import re
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import audit
from .db import tx
from .deps import EMAIL, User, require
from .kpi import anomaly, breaches, check, current_kpis, history, kpi_values, series
from .portal import STAFF, as_uuid

router = APIRouter(prefix="/kpis")
READERS = ("admin", "mis_officer", "approver", "viewer")


def _plain(d: Decimal | None) -> str | None:
    return None if d is None else format(d.normalize(), "f")


class KpiIn(BaseModel):
    code: str = Field(pattern=r"^[a-z0-9_]{1,40}$")
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=1000)
    report_type: str
    field: str | None = None
    agg: Literal["sum", "count", "avg", "achievement", "ratio", "per", "distinct", "per_distinct", "returns"]
    denominator: str | None = None  # ratio: sum(field) / sum(denominator) x 100; per: without x 100
    unit: str | None = Field(None, max_length=20)


@router.get("")
def list_kpis(user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        return current_kpis(cur)


@router.post("", status_code=201)
def save_kpi(body: KpiIn, user: User = Depends(require(*STAFF))):
    """Creates the KPI, or a new version of it. Earlier versions stay, so old alerts keep their meaning."""
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT fields FROM report_types WHERE code = %s", (body.report_type,))
        rt = cur.fetchone()
        if not rt:
            raise HTTPException(422, "Unknown report type")
        numeric = {f["name"] for f in rt["fields"] if f.get("type") in ("number", "integer")}
        every = {f["name"] for f in rt["fields"]}
        if body.agg not in ("count", "distinct") and body.field not in numeric:
            raise HTTPException(422, f"'{body.field}' is not a number field of '{body.report_type}'")
        if body.agg == "distinct" and body.field not in every:
            raise HTTPException(422, f"'{body.field}' is not a field of '{body.report_type}'")
        if body.agg in ("ratio", "per") and body.denominator not in numeric:
            raise HTTPException(422, f"'{body.denominator}' is not a number field of '{body.report_type}'")
        if body.agg == "per_distinct" and body.denominator not in every:
            raise HTTPException(422, f"'{body.denominator}' is not a field of '{body.report_type}'")
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"kpi:{body.code}",))
        cur.execute("SELECT coalesce(max(version), 0) + 1 AS v FROM kpis WHERE code = %s", (body.code,))
        version = cur.fetchone()["v"]
        cur.execute("INSERT INTO kpis (tenant_id, code, version, name, description, report_type, field, agg, unit,"
                    " denominator, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (user.tenant_id, body.code, version, body.name, body.description, body.report_type,
                     None if body.agg == "count" else body.field, body.agg, body.unit,
                     body.denominator if body.agg in ("ratio", "per", "per_distinct") else None, user.id))
        audit.record(cur, user.tenant_id, user.id, "kpi.saved", f"kpi:{body.code}:v{version}", body.model_dump())
    return {"code": body.code, "version": version}


@router.get("/{code}/versions")
def versions(code: str, user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT k.version, k.name, k.report_type, k.field, k.agg, k.unit, k.created_at, u.email AS created_by"
                    " FROM kpis k LEFT JOIN users u ON u.id = k.created_by WHERE k.code = %s ORDER BY k.version DESC",
                    (code,))
        return cur.fetchall()


class ThresholdIn(BaseModel):
    kpi_code: str
    op: Literal["<", "<=", ">", ">="]
    value: Decimal
    scope: Literal["branch", "total"] = "branch"
    severity: Literal["warn", "critical"] = "warn"
    notify: list[str] = Field(default_factory=list, max_length=50)


@router.get("/thresholds")
def list_thresholds(user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT * FROM kpi_thresholds ORDER BY kpi_code, active DESC, value")
        return cur.fetchall()


@router.post("/thresholds", status_code=201)
def add_threshold(body: ThresholdIn, user: User = Depends(require(*STAFF))):
    emails = sorted({e.strip().lower() for e in body.notify if e.strip()})
    if any(not EMAIL.match(e) or re.search(r"[\r\n,;]", e) for e in emails):
        raise HTTPException(422, "Invalid email in the alert list")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT 1 FROM kpis WHERE code = %s", (body.kpi_code,))
        if not cur.fetchone():
            raise HTTPException(422, "Unknown KPI")
        cur.execute("INSERT INTO kpi_thresholds (tenant_id, kpi_code, op, value, scope, severity, notify)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    (user.tenant_id, body.kpi_code, body.op, body.value, body.scope, body.severity, emails))
        tid = cur.fetchone()["id"]
        audit.record(cur, user.tenant_id, user.id, "kpi.threshold_added", f"kpi_threshold:{tid}",
                     body.model_dump(mode="json") | {"notify": emails})
    return {"id": str(tid)}


class ThresholdPatch(BaseModel):
    active: bool


@router.patch("/thresholds/{threshold_id}")
def toggle_threshold(threshold_id: str, body: ThresholdPatch, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("UPDATE kpi_thresholds SET active = %s WHERE id = %s RETURNING id",
                    (body.active, as_uuid(threshold_id, "report")))
        if not cur.fetchone():
            raise HTTPException(404, "Not found")
        audit.record(cur, user.tenant_id, user.id, "kpi.threshold_toggled", f"kpi_threshold:{threshold_id}",
                     {"active": body.active})
    return {"id": threshold_id, "active": body.active}


@router.get("/trend")
def trend(end: dt.date, days: int = 30, user: User = Depends(require(*READERS))):
    """Daily values of every current KPI for the dashboard. None = no accepted file that day (a gap, never 0)."""
    start = end - dt.timedelta(days=days - 1)
    with tx(user.tenant_id, user.id) as cur:
        out = []
        for k in current_kpis(cur):
            try:
                points = series(cur, k, start, end)
            except ValueError as e:
                raise HTTPException(422, str(e))
            branches = sorted({b for _, v in points for b in v["branches"]})
            out.append({"code": k["code"], "version": k["version"], "name": k["name"], "unit": k["unit"], "agg": k["agg"],
                        "dates": [d.isoformat() for d, _ in points],
                        "total": [_plain(v["total"]) for _, v in points],
                        "branches": {b: [_plain(v["branches"].get(b)) for _, v in points] for b in branches}})
        return out


@router.get("/values")
def values(business_date: dt.date, user: User = Depends(require(*READERS))):
    """Every current KPI for one date: value per branch and in total, with the thresholds each one crosses."""
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT * FROM kpi_thresholds WHERE active")
        thresholds = cur.fetchall()
        out = []
        for k in current_kpis(cur):
            v = kpi_values(cur, k, business_date)
            past = history(cur, k, business_date)
            crossed = {}
            for th in (t for t in thresholds if t["kpi_code"] == k["code"]):
                for branch, _ in breaches(th, v):
                    level = crossed.get(branch)
                    if level != "critical":
                        crossed[branch] = th["severity"]
            out.append({"code": k["code"], "version": k["version"], "name": k["name"], "unit": k["unit"], "agg": k["agg"],
                        "report_type": k["report_type"], "field": k["field"], "denominator": k.get("denominator"),
                        "total": _plain(v["total"]),
                        "branches": [{"branch_code": b, "value": _plain(val), "status": v["status"].get(b),
                                      "alert": crossed.get(b),
                                      # statistical signal: worth a look, not a conclusion
                                      "anomaly": anomaly(val, past.get(b, {}), business_date) if val is not None else None}
                                     for b, val in v["branches"].items()],
                        "total_alert": crossed.get("TOTAL"), "pacing": v.get("pacing")})
        return out


class CheckIn(BaseModel):
    business_date: dt.date


@router.post("/check")
def run_check(body: CheckIn, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        new = check(cur, user.tenant_id, body.business_date, user.id)
    return {"new_alerts": len(new)}


@router.get("/alerts")
def alerts(business_date: dt.date, user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT a.id, a.branch_code, a.value, a.notified, a.created_at, k.code AS kpi, k.name, k.version,"
                    " k.unit, t.op, t.value AS limit_value, t.severity FROM kpi_alerts a JOIN kpis k ON k.id = a.kpi_id"
                    " JOIN kpi_thresholds t ON t.id = a.threshold_id WHERE a.business_date = %s"
                    " ORDER BY (t.severity = 'critical') DESC, k.code, a.branch_code", (business_date,))
        return cur.fetchall()
