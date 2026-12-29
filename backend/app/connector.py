"""Connectors: agents (like the Tally agent on a customer's PC) send files with an upload-only API key.

A key can only upload the report types it lists, and nothing else: it cannot read data. A branch key sends for its
one branch. A company key (no branch) is for an agent next to a central ERP: its CSV has a `branch` column with
branch codes, and each branch's rows become that branch's submission.
Uploads go through exactly the same checks, mapping, validation and audit as a branch upload.

An agent may add a manifest to each upload (sha256, row count, a column total): if the file that arrived does not
match it, the upload is refused, so nothing is lost or changed on the way unnoticed. An idempotency key makes a
repeat of the same upload (a retry after a lost answer) return the first receipt instead of a second version.
Agents report each run (/connector/heartbeat); a key with no successful contact for `silent_hours` is flagged
and its admins are emailed once (jobs.silent_agents).
"""
import csv
import datetime as dt
import hashlib
import hmac
import io
import json
import os
import secrets
import uuid

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import audit
from .db import tx
from .deps import User, require
from .security import AGENT_TOKEN_MINUTES, make_agent_token, read_agent_token
from .files import MAX_BYTES, FileRejected
from .parse import norm_header
from .portal import STAFF, as_uuid, record_submission

router = APIRouter(prefix="/connector")

# Report types the Tally agent fills (its CSV headers are exactly these field names).
TALLY_TYPES = {
    "tally_sales": ("Tally sales vouchers", ["voucher_no"], [
        {"name": "voucher_no", "label": "Voucher no", "type": "text", "required": True},
        {"name": "party", "label": "Party", "type": "text"},
        {"name": "amount", "label": "Amount", "type": "number", "required": True}]),
    "tally_stock": ("Tally closing stock", ["item"], [
        {"name": "item", "label": "Item", "type": "text", "required": True},
        {"name": "closing_qty", "label": "Closing qty", "type": "number"},
        {"name": "closing_value", "label": "Closing value", "type": "number"}]),
}


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _static_key(x_api_key: str = Header(default="")) -> dict:
    """Key format: mis_<key id>_<secret>. Only the secret's hash is stored."""
    try:
        prefix, key_id, secret = x_api_key.split("_", 2)
        key_uuid = uuid.UUID(hex=key_id)
    except ValueError:
        raise HTTPException(401, "Invalid API key")
    with tx() as cur:
        cur.execute("SELECT * FROM api_key_lookup(%s)", (str(key_uuid),))
        key = cur.fetchone()
    if prefix != "mis" or not key or not hmac.compare_digest(key["secret_hash"], _hash(secret)):
        raise HTTPException(401, "Invalid API key")
    return key


def connector_key(x_api_key: str = Header(default=""), authorization: str = Header(default="")) -> dict:
    """A short-lived agent token (Authorization: Bearer) or, for older agents, the API key itself."""
    if authorization.lower().startswith("bearer "):
        key_id, key = read_agent_token(authorization[7:].strip()), None
        if key_id:
            with tx() as cur:  # looked up every time, so revoking the key stops its tokens at once
                cur.execute("SELECT * FROM api_key_lookup(%s)", (key_id,))
                key = cur.fetchone()
        if not key:
            raise HTTPException(401, "Invalid or expired token")
    elif os.environ.get("CONNECTOR_TOKEN_ONLY", "").lower() in ("1", "true", "yes"):
        raise HTTPException(401, "This server takes agent tokens only: update the agent (POST /connector/token first)")
    else:
        key = _static_key(x_api_key)
    with tx(key["tenant_id"]) as cur:
        cur.execute("UPDATE api_keys SET last_used_at = now() WHERE id = %s", (key["id"],))
    return key


@router.post("/submissions", status_code=201)
def upload(report_type: str = Form(...), business_date: dt.date = Form(...), file: UploadFile = File(...),
                 idempotency_key: str | None = Form(None, max_length=200), sha256: str | None = Form(None, max_length=64),
                 row_count: int | None = Form(None, ge=0), control_field: str | None = Form(None, max_length=40),
                 control_total: float | None = Form(None), agent_version: str | None = Form(None, max_length=40),
                 key: dict = Depends(connector_key)):
    if report_type not in key["report_types"]:
        raise HTTPException(403, "This key may not send that report type")
    data = file.file.read(MAX_BYTES + 1)  # plain def: runs in a worker thread, so DB work does not block the event loop
    problem = manifest_problem(data, sha256, row_count, control_field, control_total)
    if problem:
        raise HTTPException(422, f"Upload does not match its manifest: {problem}")
    manifest = {k: v for k, v in (("sha256", sha256), ("row_count", row_count), ("control_field", control_field),
                                  ("control_total", control_total), ("agent_version", agent_version)) if v is not None}
    try:
        with tx(key["tenant_id"]) as cur:
            parts = [(key["branch_id"], None, data)] if key["branch_id"] else _split_by_branch(cur, data)
            results = []
            for branch_id, code, part in parts:  # one transaction: all branches land, or none
                idem = f"{idempotency_key}:{code}" if idempotency_key and code else idempotency_key
                results.append(_receive(cur, key, branch_id, report_type, business_date, file.filename, part, idem))
            cur.execute("UPDATE api_keys SET last_ok_at = now(), agent_version = coalesce(%s, agent_version)"
                        " WHERE id = %s", (agent_version, key["id"]))
            audit.record(cur, key["tenant_id"], None, "connector.upload", f"api_key:{key['id']}",
                         {"report_type": report_type, "date": str(business_date),
                          "submissions": [r["id"] for r in results], "idempotency_key": idempotency_key,
                          "manifest": manifest})
    except FileRejected as e:
        raise HTTPException(422, str(e))
    duplicate = all(r["duplicate"] for r in results)
    if key["branch_id"]:
        return JSONResponse(jsonable_encoder(results[0]), status_code=200 if duplicate else 201)
    return JSONResponse(jsonable_encoder({"submissions": results, "duplicate": duplicate}), status_code=200 if duplicate else 201)


def _receive(cur, key: dict, branch_id, report_type: str, business_date: dt.date, filename: str | None,
             data: bytes, idem: str | None) -> dict:
    """One branch's file: the first receipt again for a repeat, else through the normal pipeline."""
    if idem:
        cur.execute("SELECT id, sha256, processing FROM submissions WHERE branch_id = %s AND idem_key = %s",
                    (branch_id, idem))
        first = cur.fetchone()
        if first:
            if first["sha256"] != hashlib.sha256(data).hexdigest():
                raise HTTPException(409, "This idempotency key was already used for different data")
            return {"id": str(first["id"]), "sha256": first["sha256"], "processing": first["processing"],
                    "duplicate": True}
    _ensure_mapping(cur, key, branch_id, report_type, data)
    # a concurrent twin is refused by the unique index (500); the agent retries and gets the first receipt
    result = record_submission(cur, key["tenant_id"], None, branch_id, report_type, business_date,
                               filename or "connector.csv", data, "connector", idem)
    return {**result, "duplicate": False}


def _split_by_branch(cur, data: bytes) -> list[tuple]:
    """Company key: one CSV per branch code in the `branch` column (header kept, rows in their original order)."""
    try:
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig")))
        header = next(reader)
        rows = [r for r in reader if any(cell.strip() for cell in r)]
    except (UnicodeDecodeError, csv.Error, StopIteration):
        raise FileRejected("A company key needs a UTF-8 CSV with a 'branch' column")
    col = next((i for i, h in enumerate(header) if norm_header(h) == "branch"), None)
    if col is None:
        raise FileRejected("A company key needs a 'branch' column with the branch codes")
    groups: dict[str, list] = {}
    for row in rows:
        groups.setdefault(row[col].strip() if col < len(row) else "", []).append(row)
    cur.execute("SELECT id, code FROM branches WHERE code = ANY(%s)", (list(groups),))
    ids = {r["code"]: r["id"] for r in cur.fetchall()}
    unknown = sorted(c for c in groups if c not in ids)
    if unknown:
        raise FileRejected("Unknown branch code(s): " + ", ".join(repr(c) for c in unknown[:10]))
    out = []
    for code, group in sorted(groups.items()):
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\n").writerows([header, *group])
        out.append((ids[code], code, buf.getvalue().encode("utf-8")))
    return out


def manifest_problem(data: bytes, sha256: str | None, row_count: int | None, control_field: str | None,
                     control_total: float | None) -> str | None:
    """What does not match between the file and the agent's manifest (None = all given parts match)."""
    if sha256 is not None and sha256.lower() != hashlib.sha256(data).hexdigest():
        return "sha256 differs (the file changed on the way)"
    if row_count is None and control_field is None:
        return None
    try:
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    except (UnicodeDecodeError, csv.Error):
        return "row count or total given, but the file is not a UTF-8 CSV"
    if row_count is not None and row_count != len(rows):
        return f"{len(rows)} rows arrived, the manifest says {row_count}"
    if control_field is not None:
        if control_total is None or (rows and control_field not in rows[0]):
            return f"no column '{control_field}' to total"
        try:
            total = sum(float(r[control_field]) for r in rows if (r[control_field] or "").strip())
        except ValueError:
            return f"column '{control_field}' has a value that is not a number"
        if abs(total - control_total) > 0.005:
            return f"'{control_field}' totals {total:.2f}, the manifest says {control_total:.2f}"
    return None


class RunIn(BaseModel):
    ok: bool
    error: str | None = Field(None, max_length=500)
    agent_version: str | None = Field(None, max_length=40)


@router.post("/token")
def token(key: dict = Depends(_static_key)):
    """Client-credentials exchange: the key's secret crosses the network once, uploads carry a token that expires."""
    return {"access_token": make_agent_token(key["id"]), "token_type": "bearer",
            "expires_in": AGENT_TOKEN_MINUTES * 60}


@router.post("/heartbeat")
def heartbeat(body: RunIn, key: dict = Depends(connector_key)):
    """The agent reports how its run went, so admins see a failing agent (e.g. Tally closed) before data is missed."""
    with tx(key["tenant_id"]) as cur:
        cur.execute("UPDATE api_keys SET last_run_at = now(), last_run_ok = %s, last_error = %s,"
                    " last_ok_at = CASE WHEN %s THEN now() ELSE last_ok_at END,"
                    " agent_version = coalesce(%s, agent_version) WHERE id = %s",
                    (body.ok, None if body.ok else body.error, body.ok, body.agent_version, key["id"]))
        if not body.ok:
            audit.record(cur, key["tenant_id"], None, "connector.agent_error", f"api_key:{key['id']}",
                         {"error": body.error, "agent_version": body.agent_version})
    return {"recorded": True}


def _ensure_mapping(cur, key: dict, branch_id, report_type: str, data: bytes) -> None:
    """The agent's CSV header uses the field names, so the first upload can set its own format (audited)."""
    cur.execute("SELECT id, fields FROM report_types WHERE code = %s", (report_type,))
    rt = cur.fetchone()
    if not rt:
        raise FileRejected(f"Unknown report type '{report_type}'")
    cur.execute("SELECT 1 FROM mappings WHERE branch_id = %s AND report_type_id = %s", (branch_id, rt["id"]))
    if cur.fetchone():
        return
    try:
        header = io.StringIO(data.decode("utf-8-sig")).readline()
    except UnicodeDecodeError:
        return  # let the normal file checks give the reason
    present = {norm_header(h) for h in header.strip().split(",")}
    columns = {f["name"]: f["name"] for f in rt["fields"] if norm_header(f["name"]) in present}
    if not columns:
        return
    cur.execute("INSERT INTO mappings (tenant_id, branch_id, report_type_id, version, sheet, header_row, columns)"
                " VALUES (%s, %s, %s, 1, NULL, 1, %s)", (key["tenant_id"], branch_id, rt["id"], json.dumps(columns)))
    audit.record(cur, key["tenant_id"], None, "mapping.saved", f"mapping:{branch_id}:{report_type}:v1",
                 {"columns": columns, "by": f"api_key:{key['id']}"})


# ---------- key management (admin) ----------

class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    branch_id: str | None = None  # None: company key, the branch comes from each row's `branch` column
    report_types: list[str] = Field(min_length=1, max_length=20)
    silent_hours: int = Field(26, ge=1, le=720)


@router.get("/keys")
def list_keys(user: User = Depends(require("admin"))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT k.id, k.name, b.code AS branch_code, k.report_types, k.created_at, k.last_used_at,"
                    " k.revoked_at, u.email AS created_by, k.agent_version, k.last_run_at, k.last_run_ok, k.last_error,"
                    " k.last_ok_at, k.silent_hours, (k.revoked_at IS NULL AND coalesce(k.last_ok_at, k.created_at)"
                    "   < now() - make_interval(hours => k.silent_hours)) AS silent FROM api_keys k LEFT JOIN branches b ON b.id = k.branch_id"
                    " LEFT JOIN users u ON u.id = k.created_by ORDER BY k.revoked_at IS NOT NULL, k.created_at DESC")
        return cur.fetchall()


@router.post("/keys", status_code=201)
def create_key(body: KeyIn, user: User = Depends(require("admin"))):
    branch_id = as_uuid(body.branch_id, "branch") if body.branch_id else None
    secret = secrets.token_urlsafe(32)
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT 1 FROM branches WHERE id = %s", (branch_id,))
        if branch_id and not cur.fetchone():
            raise HTTPException(422, "Unknown branch")
        cur.execute("SELECT count(*) AS n FROM report_types WHERE code = ANY(%s)", (body.report_types,))
        if cur.fetchone()["n"] != len(set(body.report_types)):
            raise HTTPException(422, "Unknown report type in the list")
        cur.execute("INSERT INTO api_keys (tenant_id, name, branch_id, report_types, secret_hash, created_by, silent_hours)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    (user.tenant_id, body.name, branch_id, sorted(set(body.report_types)), _hash(secret), user.id,
                     body.silent_hours))
        key_id = cur.fetchone()["id"]
        audit.record(cur, user.tenant_id, user.id, "connector.key_created", f"api_key:{key_id}",
                     {"name": body.name, "branch_id": branch_id, "report_types": body.report_types})
    return {"id": str(key_id), "key": f"mis_{uuid.UUID(str(key_id)).hex}_{secret}"}  # shown once, never stored


@router.post("/keys/{key_id}/revoke")
def revoke_key(key_id: str, user: User = Depends(require("admin"))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("UPDATE api_keys SET revoked_at = now() WHERE id = %s AND revoked_at IS NULL RETURNING id",
                    (as_uuid(key_id, "report"),))
        if not cur.fetchone():
            raise HTTPException(404, "Not found or already revoked")
        audit.record(cur, user.tenant_id, user.id, "connector.key_revoked", f"api_key:{key_id}")
    return {"id": key_id, "revoked": True}


@router.post("/tally-setup")
def tally_setup(user: User = Depends(require(*STAFF))):
    """Create the report types the Tally agent fills, if they are not there yet."""
    created = []
    with tx(user.tenant_id, user.id) as cur:
        for code, (name, key_fields, fields) in TALLY_TYPES.items():
            cur.execute("INSERT INTO report_types (tenant_id, code, name, cutoff, fields, key_fields)"
                        " VALUES (%s, %s, %s, '23:00', %s, %s) ON CONFLICT (tenant_id, code) DO NOTHING RETURNING id",
                        (user.tenant_id, code, name, json.dumps(fields), key_fields))
            if cur.fetchone():
                created.append(code)
                audit.record(cur, user.tenant_id, user.id, "report_type.created", f"report_type:{code}", {"by": "tally-setup"})
    return {"created": created, "codes": list(TALLY_TYPES)}
