"""Mapping setup for MIS staff: preview a received file, save a mapping version, reprocess waiting files."""
import datetime as dt
import json

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import audit
from .db import tx
from .deps import User, require
from .files import load
from .parse import Unreadable, is_blank, read_sheet, suggest
from .portal import STAFF, as_uuid
from .process import process

router = APIRouter()
PREVIEW_ROWS = 25


def _cell(v):
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def _guess_header(rows: list[list]) -> int:
    """The densest of the first 15 rows is usually the header (title rows above it are sparse)."""
    counts = [sum(not is_blank(c) for c in r) for r in rows[:15]]
    return counts.index(max(counts)) + 1 if counts and max(counts) else 1


@router.get("/submissions/{submission_id}/preview")
def preview(submission_id: str, sheet: str | None = None, header_row: int | None = Query(None, ge=1),
            user: User = Depends(require(*STAFF))):
    submission_id = as_uuid(submission_id, "submission")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("""SELECT s.file_kind, s.sha256, s.branch_id, s.processing, s.issues, b.code AS branch_code,
                              rt.code AS report_type, rt.fields, rt.key_fields, rt.id AS report_type_id
                         FROM submissions s JOIN branches b ON b.id = s.branch_id
                         JOIN report_types rt ON rt.id = s.report_type_id WHERE s.id = %s""", (submission_id,))
        sub = cur.fetchone()
        if not sub:
            raise HTTPException(404, "Not found")
        cur.execute("SELECT version, sheet, header_row, columns, created_at FROM mappings"
                    " WHERE branch_id = %s AND report_type_id = %s ORDER BY version DESC LIMIT 1",
                    (sub["branch_id"], sub["report_type_id"]))
        current = cur.fetchone()
    data = load(user.tenant_id, sub["sha256"])
    try:
        sheets, chosen, rows = read_sheet(sub["file_kind"], data, sheet or (current or {}).get("sheet"))
        if not sheet and not current and len(sheets) > 1:
            # first time: open the sheet with the most filled cells, not a cover page
            filled = {n: sum(not is_blank(c) for r in read_sheet(sub["file_kind"], data, n)[2] for c in r) for n in sheets}
            chosen = max(sheets, key=filled.get)
            rows = read_sheet(sub["file_kind"], data, chosen)[2]
    except Unreadable as e:
        raise HTTPException(422, str(e))
    header_row = header_row or (current or {}).get("header_row") or _guess_header(rows)
    headers = [str(_cell(h)) for h in rows[header_row - 1] if not is_blank(h)] if header_row <= len(rows) else []
    return {"branch_id": str(sub["branch_id"]), "branch_code": sub["branch_code"], "report_type": sub["report_type"],
            "processing": sub["processing"], "issues": sub["issues"],
            "fields": sub["fields"], "key_fields": sub["key_fields"],
            "sheets": sheets, "sheet": chosen, "header_row": header_row, "headers": headers,
            "rows": [[_cell(c) for c in r] for r in rows[:PREVIEW_ROWS]], "total_rows": len(rows),
            "current_mapping": current, "suggested": suggest(headers, sub["fields"])}


class MappingIn(BaseModel):
    branch_id: str
    report_type: str
    sheet: str | None = None
    header_row: int = Field(ge=1, le=1000)
    columns: dict[str, str]


@router.get("/mappings")
def list_mappings(branch_id: str, report_type: str, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT m.version, m.sheet, m.header_row, m.columns, m.created_at FROM mappings m"
                    " JOIN report_types rt ON rt.id = m.report_type_id"
                    " WHERE m.branch_id = %s AND rt.code = %s ORDER BY m.version DESC",
                    (as_uuid(branch_id, "branch"), report_type))
        return cur.fetchall()


@router.post("/mappings", status_code=201)
def save_mapping(body: MappingIn, user: User = Depends(require(*STAFF))):
    branch_id = as_uuid(body.branch_id, "branch")
    columns = {k: v for k, v in body.columns.items() if v}
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT id, fields FROM report_types WHERE code = %s", (body.report_type,))
        rt = cur.fetchone()
        cur.execute("SELECT 1 FROM branches WHERE id = %s", (branch_id,))
        if not rt or not cur.fetchone():
            raise HTTPException(422, "Unknown branch or report type")
        names = {f["name"] for f in rt["fields"]}
        unknown = set(columns) - names
        missing = {f["name"] for f in rt["fields"] if f.get("required")} - set(columns)
        if unknown or missing:
            raise HTTPException(422, f"Unknown fields: {sorted(unknown)}; required fields not mapped: {sorted(missing)}")
        cur.execute("SELECT coalesce(max(version), 0) + 1 AS v FROM mappings WHERE branch_id = %s AND report_type_id = %s",
                    (branch_id, rt["id"]))
        version = cur.fetchone()["v"]
        cur.execute("INSERT INTO mappings (tenant_id, branch_id, report_type_id, version, sheet, header_row, columns,"
                    " created_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (user.tenant_id, branch_id, rt["id"], version, body.sheet, body.header_row, json.dumps(columns),
                     user.id))
        audit.record(cur, user.tenant_id, user.id, "mapping.saved", f"mapping:{branch_id}:{body.report_type}:v{version}",
                     {"sheet": body.sheet, "header_row": body.header_row, "columns": columns})
        # Files that were waiting for a mapping are processed now.
        cur.execute("SELECT id FROM submissions WHERE branch_id = %s AND report_type_id = %s"
                    " AND processing IN ('needs_mapping', 'unprocessed') ORDER BY received_at", (branch_id, rt["id"]))
        results = [{"id": str(r["id"]), **process(cur, user.tenant_id, r["id"])} for r in cur.fetchall()]
    return {"version": version, "reprocessed": results}


@router.post("/submissions/{submission_id}/reprocess")
def reprocess(submission_id: str, user: User = Depends(require(*STAFF))):
    submission_id = as_uuid(submission_id, "submission")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT 1 FROM submissions WHERE id = %s", (submission_id,))
        if not cur.fetchone():
            raise HTTPException(404, "Not found")
        return process(cur, user.tenant_id, submission_id)
