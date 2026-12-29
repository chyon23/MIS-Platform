"""Submission portal: report types (expected files + cut-off), uploads, status board."""
import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
import json

from pydantic import BaseModel, Field, model_validator

from . import audit
from .db import tx
from .deps import User, current_user, require
from .files import MAX_BYTES, FileRejected, check_file, load, store
from .process import process

router = APIRouter()
STAFF = ("admin", "mis_officer")


def as_uuid(value: str, what: str) -> str:
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError):
        raise HTTPException(404 if what in ("submission", "report", "user") else 422, f"Unknown {what}")


# ---------- shared by web upload and email-in ----------

def record_submission(cur, tenant_id, user_id, branch_id, report_type: str, business_date: dt.date,
                      name: str, data: bytes, channel: str, idem_key: str | None = None, staff: bool = False) -> dict:
    """Validate, store unchanged, insert, audit. Raises FileRejected with a user-facing reason.
    staff: sent by an admin or MIS officer, who may still send for a closed month."""
    kind = check_file(name, data)
    cur.execute("SELECT id, (now() AT TIME ZONE timezone)::date AS today,"
                " ((%s::date + cutoff) AT TIME ZONE timezone) AS deadline"
                " FROM report_types WHERE code = %s", (business_date, report_type))
    rt = cur.fetchone()
    if not rt:
        raise FileRejected(f"Unknown report type '{report_type}'")
    if business_date > rt["today"]:
        raise FileRejected("The report date is in the future")
    cur.execute("SELECT closed_through FROM tenant_settings")
    closed = (cur.fetchone() or {}).get("closed_through")
    if closed and business_date <= closed and not staff:
        raise FileRejected(f"Dates up to {closed} are closed. Ask MIS to send this file / এই তারিখের হিসাব বন্ধ, MIS-কে দিয়ে পাঠান")
    cur.execute("SELECT code FROM branches WHERE id = %s", (branch_id,))  # RLS: only our tenant's branches
    branch = cur.fetchone()
    if not branch:
        raise FileRejected("Unknown branch")
    digest = store(tenant_id, data)
    cur.execute("INSERT INTO submissions (tenant_id, branch_id, report_type_id, business_date, original_name,"
                " file_kind, sha256, size_bytes, channel, submitted_by, idem_key)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, received_at",
                (tenant_id, branch_id, rt["id"], business_date, name[:255], kind, digest, len(data), channel,
                 user_id, idem_key))
    row = cur.fetchone()
    late = row["received_at"] > rt["deadline"]
    audit.record(cur, tenant_id, user_id, "submission.received", f"submission:{row['id']}",
                 {"branch": branch["code"], "report_type": report_type, "date": str(business_date),
                  "sha256": digest, "channel": channel, "late": late,
                  **({"closed_period": True} if closed and business_date <= closed else {})})
    result = process(cur, tenant_id, row["id"])
    return {"id": str(row["id"]), "late": late, "sha256": digest, **result}


# ---------- report types ----------

class FieldSpec(BaseModel):
    name: str = Field(pattern=r"^[a-z0-9_]{1,40}$")
    label: str | None = None
    type: Literal["text", "number", "integer", "date"] = "text"
    required: bool = False
    min: float | None = None
    max: float | None = None
    severity: Literal["block", "warn"] = "block"
    lookup: Literal["sku"] | None = None  # value must exist in that master list


class ProductRule(BaseModel):
    """product: fields multiplied = equals; sum: fields added = equals; lte: fields[0] <= equals;
    group_total: fields = [value, group], per group the values add up to equals (e.g. a memo's written total);
    not_seen_before: fields = [field] (equals = the same field), the value must not be in another accepted file of
    the last or next 90 days (a memo number sent twice)."""
    type: Literal["product", "sum", "lte", "group_total", "not_seen_before"] = "product"
    fields: list[str] = Field(min_length=1, max_length=4)
    equals: str
    severity: Literal["block", "warn"] = "warn"

    @model_validator(mode="after")
    def arity(self):
        if (self.type in ("lte", "not_seen_before")) != (len(self.fields) == 1) \
                or (self.type == "product" and len(self.fields) > 3) or (self.type == "group_total" and len(self.fields) != 2):
            raise ValueError("lte and not_seen_before take one field; product 2-3; sum 2-4; group_total 2 (value, group)")
        return self


class FieldsIn(BaseModel):
    fields: list[FieldSpec] = Field(default_factory=list, max_length=60)
    key_fields: list[str] = Field(default_factory=list)
    rules: list[ProductRule] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def names_exist(self):
        names = [f.name for f in self.fields]
        used = set(self.key_fields) | {n for r in self.rules for n in [*r.fields, r.equals]}
        if len(set(names)) != len(names) or not used <= set(names):
            raise ValueError("field names must be unique; key_fields and rules must use defined fields")
        return self

    def stored(self) -> tuple[str, list[str], str]:
        return (json.dumps([f.model_dump(exclude_none=True) for f in self.fields]), self.key_fields,
                json.dumps([r.model_dump() for r in self.rules]))


class ReportTypeIn(FieldsIn):
    code: str = Field(pattern=r"^[a-z0-9_]{1,40}$")
    name: str = Field(min_length=1, max_length=200)
    cutoff: dt.time
    timezone: str = "Asia/Dhaka"


@router.get("/report-types")
def list_report_types(user: User = Depends(current_user)):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT code, name, cutoff, timezone, fields, key_fields, rules, expected_branches FROM report_types"
                    " ORDER BY code")
        return cur.fetchall()


@router.post("/report-types", status_code=201)
def create_report_type(body: ReportTypeIn, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT 1 FROM pg_timezone_names WHERE name = %s", (body.timezone,))
        if not cur.fetchone():
            raise HTTPException(422, "Unknown timezone")
        cur.execute("INSERT INTO report_types (tenant_id, code, name, cutoff, timezone, fields, key_fields, rules)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, code) DO NOTHING RETURNING id",
                    (user.tenant_id, body.code, body.name, body.cutoff, body.timezone, *body.stored()))
        if not cur.fetchone():
            raise HTTPException(409, "Report type code already exists")
        audit.record(cur, user.tenant_id, user.id, "report_type.created", f"report_type:{body.code}",
                     body.model_dump(mode="json"))
    return {"code": body.code}


class ReportTypePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    cutoff: dt.time | None = None
    expected_branches: list[str] | None = None  # send null for "every branch"


@router.patch("/report-types/{code}")
def update_report_type(code: str, body: ReportTypePatch, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("UPDATE report_types SET name = coalesce(%s, name), cutoff = coalesce(%s, cutoff)"
                    " WHERE code = %s RETURNING code", (body.name, body.cutoff, code))
        if not cur.fetchone():
            raise HTTPException(404, "Unknown report type")
        if "expected_branches" in body.model_fields_set:
            ids = None
            if body.expected_branches is not None:
                ids = sorted({as_uuid(b, "branch") for b in body.expected_branches})
                cur.execute("SELECT count(*) AS n FROM branches WHERE id = ANY(%s::uuid[])", (ids,))
                if cur.fetchone()["n"] != len(ids) or not ids:
                    raise HTTPException(422, "Unknown branch in the list (or the list is empty)")
            cur.execute("UPDATE report_types SET expected_branches = %s::uuid[] WHERE code = %s", (ids, code))
        audit.record(cur, user.tenant_id, user.id, "report_type.updated", f"report_type:{code}",
                     body.model_dump(mode="json", exclude_none=True))
    return {"code": code}


@router.put("/report-types/{code}/fields")
def set_fields(code: str, body: FieldsIn, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("UPDATE report_types SET fields = %s, key_fields = %s, rules = %s WHERE code = %s RETURNING id",
                    (*body.stored(), code))
        if not cur.fetchone():
            raise HTTPException(404, "Unknown report type")
        audit.record(cur, user.tenant_id, user.id, "report_type.fields_set", f"report_type:{code}",
                     body.model_dump(mode="json"))
    return {"code": code}


# ---------- uploads ----------

@router.post("/submissions", status_code=201)
def upload(report_type: str = Form(...), business_date: dt.date = Form(...),
                 branch_id: str | None = Form(None), file: UploadFile = File(...),
                 user: User = Depends(require("submitter", *STAFF))):
    if user.role == "submitter":
        branch_id = user.branch_id  # submitters can only send for their own branch
    elif not branch_id:
        raise HTTPException(422, "branch_id is required")
    branch_id = as_uuid(branch_id, "branch")
    data = file.file.read(MAX_BYTES + 1)  # plain def: runs in a worker thread, so DB work does not block the event loop
    try:
        with tx(user.tenant_id, user.id) as cur:
            return record_submission(cur, user.tenant_id, user.id, branch_id, report_type, business_date,
                                     file.filename or "upload", data, "web", staff=user.role in STAFF)
    except FileRejected as e:
        raise HTTPException(422, str(e))


@router.get("/submissions")
def list_submissions(report_type: str, business_date: dt.date, user: User = Depends(current_user)):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT s.id, b.code AS branch, s.original_name, s.file_kind, s.size_bytes, s.channel,"
                    " s.received_at, s.processing, s.issues FROM submissions s JOIN branches b ON b.id = s.branch_id"
                    " JOIN report_types rt ON rt.id = s.report_type_id"
                    " WHERE rt.code = %s AND s.business_date = %s AND (%s::uuid IS NULL OR s.branch_id = %s::uuid)"
                    " ORDER BY b.code, s.received_at DESC",
                    (report_type, business_date, user.branch_id, user.branch_id))
        return cur.fetchall()


@router.get("/submissions/{submission_id}/file")
def download(submission_id: str, user: User = Depends(require(*STAFF))):
    submission_id = as_uuid(submission_id, "submission")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT sha256, original_name, file_kind FROM submissions WHERE id = %s::uuid",
                    (submission_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Not found")
        audit.record(cur, user.tenant_id, user.id, "submission.downloaded", f"submission:{submission_id}")
    types = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
             "xls": "application/vnd.ms-excel", "csv": "text/csv"}
    safe_name = "".join(ch for ch in row["original_name"] if ch.isalnum() or ch in "._- ") or "file"
    return Response(load(user.tenant_id, row["sha256"]), media_type=types[row["file_kind"]],
                    headers={"Content-Disposition": f'attachment; filename="{safe_name}"'})


# ---------- status board ----------

def status_rows(cur, report_type: str, business_date: dt.date | None, branch_id=None) -> dict:
    """One row per branch: on_time / late / rejected (must resubmit) / missing (past cut-off) / pending."""
    cur.execute("SELECT id, cutoff, timezone, coalesce(%s::date, (now() AT TIME ZONE timezone)::date) AS d"
                " FROM report_types WHERE code = %s", (business_date, report_type))
    rt = cur.fetchone()
    if not rt:
        return {}
    cur.execute("""
        SELECT b.id AS branch_id, b.code AS branch_code, b.name AS branch_name,
               s.latest_id AS submission_id, s.first_at, s.last_at, s.versions, s.processing,
               CASE WHEN s.versions = 0 THEN
                        CASE WHEN now() > ((%(d)s::date + %(cutoff)s::time) AT TIME ZONE %(tz)s)
                             THEN 'missing' ELSE 'pending' END
                    WHEN s.processing = 'rejected' THEN 'rejected'
                    WHEN s.first_at > ((%(d)s::date + %(cutoff)s::time) AT TIME ZONE %(tz)s) THEN 'late'
                    ELSE 'on_time' END AS status
          FROM branches b
          CROSS JOIN LATERAL (
                SELECT (array_agg(x.id ORDER BY x.received_at DESC))[1] AS latest_id,
                       (array_agg(x.processing ORDER BY x.received_at DESC))[1] AS processing,
                       min(x.received_at) AS first_at, max(x.received_at) AS last_at, count(*) AS versions
                  FROM submissions x
                 WHERE x.branch_id = b.id AND x.report_type_id = %(rt)s AND x.business_date = %(d)s) s
         WHERE (%(branch)s::uuid IS NULL OR b.id = %(branch)s::uuid)
           AND (SELECT expected_branches IS NULL OR b.id = ANY(expected_branches) FROM report_types WHERE id = %(rt)s)
         ORDER BY b.code""", {"d": rt["d"], "cutoff": rt["cutoff"], "tz": rt["timezone"], "rt": rt["id"],
                               "branch": branch_id})
    rows = cur.fetchall()
    received = sum(r["status"] in ("on_time", "late") for r in rows)
    return {"report_type": report_type, "business_date": str(rt["d"]), "cutoff": str(rt["cutoff"]),
            "timezone": rt["timezone"], "received": received, "expected": len(rows),
            "summary": f"{received}/{len(rows)} submitted", "branches": rows}


@router.get("/status")
def status_board(report_type: str, business_date: dt.date | None = Query(None), user: User = Depends(current_user)):
    with tx(user.tenant_id, user.id) as cur:
        board = status_rows(cur, report_type, business_date, user.branch_id)
    if not board:
        raise HTTPException(404, "Unknown report type")
    return board
