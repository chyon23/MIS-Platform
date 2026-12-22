"""Read-only data feed for Power BI, Excel Power Query or Looker Studio: CSV over HTTPS with a feed key.

A feed key reads only the report types it lists (and KPIs built on them); it can never upload or change anything.
Only accepted files are in the feed, and a missing day is an empty value with its status, never 0.
"""
import csv
import datetime as dt
import hmac
import io
import secrets
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import audit
from .connector import _hash
from .db import tx
from .deps import User, require
from .kpi import MAX_SERIES_DAYS, current_kpis, series
from .portal import as_uuid

router = APIRouter(prefix="/feed")
MAX_ROW_DAYS = 366


def feed_key(x_api_key: str = Header(default="")) -> dict:
    """Key format: misfeed_<key id>_<secret>. Only the secret's hash is stored."""
    try:
        prefix, key_id, secret = x_api_key.split("_", 2)
        key_uuid = uuid.UUID(hex=key_id)
    except ValueError:
        raise HTTPException(401, "Invalid feed key")
    with tx() as cur:
        cur.execute("SELECT * FROM feed_key_lookup(%s)", (str(key_uuid),))
        key = cur.fetchone()
    if prefix != "misfeed" or not key or not hmac.compare_digest(key["secret_hash"], _hash(secret)):
        raise HTTPException(401, "Invalid feed key")
    return key


def _range(date_from: dt.date, date_to: dt.date, limit: int) -> None:
    if not 0 <= (date_to - date_from).days < limit:
        raise HTTPException(422, f"date_to must be on or after date_from, at most {limit} days")


def _cell(v):
    if isinstance(v, Decimal):
        return format(v.normalize(), "f")
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v  # a text cell must not run as a formula when opened in Excel
    return "" if v is None else v


def _csv(header: list[str], rows, filename: str) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows([_cell(v) for v in r] for r in rows)
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",  # BOM: Excel reads Bangla right
                    headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})


def _used(cur, key: dict, what: str, details: dict) -> None:
    cur.execute("UPDATE feed_keys SET last_used_at = now() WHERE id = %s", (key["id"],))
    audit.record(cur, key["tenant_id"], None, "feed.read", f"feed_key:{key['id']}", {"what": what, **details})


@router.get("/rows.csv")
def rows_csv(report_type: str, date_from: dt.date, date_to: dt.date, key: dict = Depends(feed_key)):
    """One line per accepted row, from the latest file per branch and day."""
    _range(date_from, date_to, MAX_ROW_DAYS)
    if report_type not in key["report_types"]:
        raise HTTPException(403, "This feed key cannot read that report type")
    with tx(key["tenant_id"]) as cur:
        cur.execute("SELECT id, fields FROM report_types WHERE code = %s", (report_type,))
        rt = cur.fetchone()
        if not rt:
            raise HTTPException(404, "Unknown report type")
        names = [f["name"] for f in rt["fields"]]
        cur.execute("""
            WITH latest AS (
                SELECT DISTINCT ON (branch_id, business_date) id, branch_id, business_date, processing
                  FROM submissions WHERE report_type_id = %s AND business_date BETWEEN %s AND %s
                 ORDER BY branch_id, business_date, received_at DESC)
            SELECT l.business_date, b.code, b.name, r.source_row, r.data
              FROM latest l JOIN branches b ON b.id = l.branch_id JOIN submission_rows r ON r.submission_id = l.id
             WHERE l.processing = 'accepted'
             ORDER BY l.business_date, b.code, r.source_row""", (rt["id"], date_from, date_to))
        data = cur.fetchall()
        _used(cur, key, "rows", {"report_type": report_type, "from": str(date_from), "to": str(date_to), "rows": len(data)})
    return _csv(["business_date", "branch_code", "branch_name", "source_row", *names],
                ([r["business_date"].isoformat(), r["code"], r["name"], r["source_row"],
                  *(r["data"].get(n) for n in names)] for r in data),
                f"{report_type}_{date_from}_{date_to}.csv")


@router.get("/kpis.csv")
def kpis_csv(date_from: dt.date, date_to: dt.date, key: dict = Depends(feed_key)):
    """Daily KPI values per branch plus a TOTAL line. status says why a value is empty (missing / not_accepted)."""
    _range(date_from, date_to, MAX_SERIES_DAYS)
    out = []
    with tx(key["tenant_id"]) as cur:
        for k in current_kpis(cur):
            if k["report_type"] not in key["report_types"]:
                continue
            for day, v in series(cur, k, date_from, date_to):
                base = [day.isoformat(), k["code"], k["version"], k["name"], k["unit"]]
                for b, val in v["branches"].items():
                    out.append([*base, b, val, v["status"].get(b)])
                out.append([*base, "TOTAL", v["total"], ""])
        _used(cur, key, "kpis", {"from": str(date_from), "to": str(date_to), "rows": len(out)})
    return _csv(["date", "kpi_code", "kpi_version", "kpi_name", "unit", "branch_code", "value", "status"], out,
                f"kpis_{date_from}_{date_to}.csv")


# ---------- key management (admin) ----------

class FeedKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    report_types: list[str] = Field(min_length=1, max_length=50)


@router.get("/keys")
def list_keys(user: User = Depends(require("admin"))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT k.id, k.name, k.report_types, k.created_at, k.last_used_at, k.revoked_at,"
                    " u.email AS created_by FROM feed_keys k LEFT JOIN users u ON u.id = k.created_by"
                    " ORDER BY k.revoked_at IS NOT NULL, k.created_at DESC")
        return cur.fetchall()


@router.post("/keys", status_code=201)
def create_key(body: FeedKeyIn, user: User = Depends(require("admin"))):
    secret = secrets.token_urlsafe(32)
    types = sorted(set(body.report_types))
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT count(*) AS n FROM report_types WHERE code = ANY(%s)", (types,))
        if cur.fetchone()["n"] != len(types):
            raise HTTPException(422, "Unknown report type in the list")
        cur.execute("INSERT INTO feed_keys (tenant_id, name, report_types, secret_hash, created_by)"
                    " VALUES (%s, %s, %s, %s, %s) RETURNING id", (user.tenant_id, body.name, types, _hash(secret), user.id))
        key_id = cur.fetchone()["id"]
        audit.record(cur, user.tenant_id, user.id, "feed.key_created", f"feed_key:{key_id}",
                     {"name": body.name, "report_types": types})
    return {"id": str(key_id), "key": f"misfeed_{uuid.UUID(str(key_id)).hex}_{secret}"}  # shown once, never stored


@router.post("/keys/{key_id}/revoke")
def revoke_key(key_id: str, user: User = Depends(require("admin"))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("UPDATE feed_keys SET revoked_at = now() WHERE id = %s AND revoked_at IS NULL RETURNING id",
                    (as_uuid(key_id, "key"),))
        if not cur.fetchone():
            raise HTTPException(404, "Not found or already revoked")
        audit.record(cur, user.tenant_id, user.id, "feed.key_revoked", f"feed_key:{key_id}")
    return {"id": key_id, "revoked": True}
