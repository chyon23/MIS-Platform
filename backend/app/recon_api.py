"""Reconciliation workflow: define -> run -> explain exceptions -> submit -> second person signs off.

Controls: whoever ran or submitted a reconciliation cannot sign it off; every exception needs a written
explanation before submission; signed-off runs never change (re-running creates a new version).
"""
import datetime as dt
import io
import json
from decimal import Decimal
from typing import Literal

import xlsxwriter
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import audit
from .db import tx
from .deps import User, require
from .masters import XLSX
from .portal import STAFF, as_uuid
from .recon import EXCEPTIONS, load_side, match, summarise

router = APIRouter(prefix="/recon")
REVIEWERS = ("admin", "mis_officer", "approver")
APPROVERS = ("admin", "approver")


class Side(BaseModel):
    report_type: str
    amount_field: str
    branch_field: str | None = None  # None: the submitting branch; a field: one file listing many branches
    label: str = Field(min_length=1, max_length=60)


class DefIn(BaseModel):
    code: str = Field(pattern=r"^[a-z0-9_]{1,40}$")
    name: str = Field(min_length=1, max_length=200)
    left: Side
    right: Side
    tolerance_abs: Decimal = Field(Decimal(0), ge=0, le=1_000_000)
    tolerance_pct: Decimal = Field(Decimal(0), ge=0, le=100)


@router.get("/defs")
def list_defs(user: User = Depends(require(*REVIEWERS))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT code, name, left_side, right_side, tolerance_abs, tolerance_pct FROM recon_defs ORDER BY code")
        return cur.fetchall()


@router.post("/defs", status_code=201)
def create_def(body: DefIn, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        for side in (body.left, body.right):
            cur.execute("SELECT fields FROM report_types WHERE code = %s", (side.report_type,))
            rt = cur.fetchone()
            if not rt:
                raise HTTPException(422, f"Unknown report type '{side.report_type}'")
            fields = {f["name"]: f for f in rt["fields"]}
            if fields.get(side.amount_field, {}).get("type") not in ("number", "integer"):
                raise HTTPException(422, f"'{side.amount_field}' is not a number field of '{side.report_type}'")
            if side.branch_field and side.branch_field not in fields:
                raise HTTPException(422, f"'{side.branch_field}' is not a field of '{side.report_type}'")
        cur.execute("INSERT INTO recon_defs (tenant_id, code, name, left_side, right_side, tolerance_abs, tolerance_pct)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, code) DO NOTHING RETURNING id",
                    (user.tenant_id, body.code, body.name, body.left.model_dump_json(), body.right.model_dump_json(),
                     body.tolerance_abs, body.tolerance_pct))
        if not cur.fetchone():
            raise HTTPException(409, "A reconciliation with this code already exists")
        audit.record(cur, user.tenant_id, user.id, "recon.defined", f"recon_def:{body.code}", body.model_dump(mode="json"))
    return {"code": body.code}


class RunIn(BaseModel):
    recon: str
    business_date: dt.date


@router.post("/runs", status_code=201)
def run(body: RunIn, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT * FROM recon_defs WHERE code = %s", (body.recon,))
        d = cur.fetchone()
        if not d:
            raise HTTPException(404, "Unknown reconciliation")
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"recon:{d['id']}:{body.business_date}",))
        items = match(load_side(cur, d["left_side"], body.business_date), load_side(cur, d["right_side"], body.business_date),
                      d["tolerance_abs"], d["tolerance_pct"])
        summary = summarise(items)
        cur.execute("SELECT coalesce(max(version), 0) + 1 AS v FROM recon_runs WHERE def_id = %s AND business_date = %s",
                    (d["id"], body.business_date))
        version = cur.fetchone()["v"]
        cur.execute("UPDATE recon_runs SET status = 'superseded' WHERE def_id = %s AND business_date = %s"
                    " AND status IN ('open', 'submitted')", (d["id"], body.business_date))
        cur.execute("INSERT INTO recon_runs (tenant_id, def_id, business_date, version, summary, created_by)"
                    " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                    (user.tenant_id, d["id"], body.business_date, version, json.dumps(summary), user.id))
        run_id = cur.fetchone()["id"]
        cur.executemany("INSERT INTO recon_items (tenant_id, run_id, branch_code, kind, left_amount, right_amount,"
                        " difference, sources) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                        [(user.tenant_id, run_id, i["branch_code"], i["kind"], i["left_amount"], i["right_amount"],
                          i["difference"], json.dumps(i["sources"])) for i in items])
        audit.record(cur, user.tenant_id, user.id, "recon.run", f"recon_run:{run_id}",
                     {"recon": body.recon, "date": str(body.business_date), "version": version, **summary["counts"]})
    return {"id": str(run_id), "version": version, "status": "open", "summary": summary}


RUN_SELECT = ("SELECT r.id, d.code AS recon, r.business_date, r.version, r.status, r.summary, r.created_at,"
              " c.email AS created_by, r.submitted_at, s.email AS submitted_by, r.signed_at, g.email AS signed_by"
              " FROM recon_runs r JOIN recon_defs d ON d.id = r.def_id JOIN users c ON c.id = r.created_by"
              " LEFT JOIN users s ON s.id = r.submitted_by LEFT JOIN users g ON g.id = r.signed_by")


@router.get("/runs")
def list_runs(recon: str, business_date: dt.date, user: User = Depends(require(*REVIEWERS))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute(RUN_SELECT + " WHERE d.code = %s AND r.business_date = %s ORDER BY r.version DESC",
                    (recon, business_date))
        return cur.fetchall()


@router.get("/runs/{run_id}/items")
def list_items(run_id: str, user: User = Depends(require(*REVIEWERS))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT i.id, i.branch_code, i.kind, i.left_amount, i.right_amount, i.difference, i.sources,"
                    " i.note, u.email AS noted_by, i.noted_at FROM recon_items i LEFT JOIN users u ON u.id = i.noted_by"
                    " WHERE i.run_id = %s ORDER BY (i.kind = ANY(%s)) DESC, i.branch_code",
                    (as_uuid(run_id, "report"), list(EXCEPTIONS)))
        return cur.fetchall()


def _run_for_update(cur, run_id: str) -> dict:
    cur.execute("SELECT * FROM recon_runs WHERE id = %s FOR UPDATE", (as_uuid(run_id, "report"),))
    r = cur.fetchone()
    if not r:
        raise HTTPException(404, "Not found")
    return r


class NoteIn(BaseModel):
    note: str = Field(min_length=3, max_length=1000)


@router.post("/items/{item_id}/note")
def explain(item_id: str, body: NoteIn, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT i.id, i.run_id, r.status FROM recon_items i JOIN recon_runs r ON r.id = i.run_id"
                    " WHERE i.id = %s FOR UPDATE OF i", (as_uuid(item_id, "report"),))
        item = cur.fetchone()
        if not item:
            raise HTTPException(404, "Not found")
        if item["status"] != "open":
            raise HTTPException(409, "Only open reconciliations can be explained")
        cur.execute("UPDATE recon_items SET note = %s, noted_by = %s, noted_at = now() WHERE id = %s",
                    (body.note, user.id, item["id"]))
        audit.record(cur, user.tenant_id, user.id, "recon.explained", f"recon_item:{item['id']}", {"note": body.note})
    return {"id": str(item["id"])}


@router.post("/runs/{run_id}/submit")
def submit(run_id: str, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        r = _run_for_update(cur, run_id)
        if r["status"] != "open":
            raise HTTPException(409, f"This reconciliation is {r['status'].replace('_', ' ')}")
        cur.execute("SELECT count(*) AS n FROM recon_items WHERE run_id = %s AND kind = ANY(%s) AND note IS NULL",
                    (r["id"], list(EXCEPTIONS)))
        if (n := cur.fetchone()["n"]):
            raise HTTPException(422, f"{n} exception(s) still need an explanation")
        cur.execute("UPDATE recon_runs SET status = 'submitted', submitted_by = %s, submitted_at = now() WHERE id = %s",
                    (user.id, r["id"]))
        audit.record(cur, user.tenant_id, user.id, "recon.submitted", f"recon_run:{r['id']}")
    return {"id": str(r["id"]), "status": "submitted"}


class DecisionIn(BaseModel):
    decision: Literal["sign_off", "return"]
    note: str | None = Field(None, max_length=500)


@router.post("/runs/{run_id}/decide")
def decide(run_id: str, body: DecisionIn, user: User = Depends(require(*APPROVERS))):
    with tx(user.tenant_id, user.id) as cur:
        r = _run_for_update(cur, run_id)
        if r["status"] != "submitted":
            raise HTTPException(409, "Only submitted reconciliations can be signed off or returned")
        if user.id in (str(r["created_by"]), str(r["submitted_by"])):
            raise HTTPException(403, "You prepared this reconciliation, so someone else must sign it off")
        if body.decision == "return" and not (body.note and len(body.note.strip()) >= 3):
            raise HTTPException(422, "Say why it is returned")
        if body.decision == "sign_off":
            cur.execute("UPDATE recon_runs SET status = 'signed_off', signed_by = %s, signed_at = now() WHERE id = %s",
                        (user.id, r["id"]))
        else:
            cur.execute("UPDATE recon_runs SET status = 'open', submitted_by = NULL, submitted_at = NULL WHERE id = %s",
                        (r["id"],))
        audit.record(cur, user.tenant_id, user.id, f"recon.{body.decision}", f"recon_run:{r['id']}", {"note": body.note})
    return {"id": str(r["id"]), "status": "signed_off" if body.decision == "sign_off" else "open"}


KIND_LABEL = {"exact": "Matched", "tolerance": "Within tolerance", "group": "Matched (several records)",
              "difference": "DIFFERENCE", "left_only": "ONLY IN FIRST SOURCE", "right_only": "ONLY IN SECOND SOURCE"}


@router.get("/runs/{run_id}/excel")
def export_excel(run_id: str, user: User = Depends(require(*REVIEWERS))):
    """The reconciliation as evidence: who prepared, submitted and signed off, every item with its explanation
    and source rows. Built from stored data, so a signed-off run always exports the same figures."""
    with tx(user.tenant_id, user.id) as cur:
        cur.execute(RUN_SELECT.replace("SELECT r.id,", "SELECT r.id, d.name, d.left_side, d.right_side, d.tolerance_abs,"
                                       " d.tolerance_pct,") + " WHERE r.id = %s", (as_uuid(run_id, "report"),))
        run = cur.fetchone()
        if not run:
            raise HTTPException(404, "Not found")
        cur.execute("SELECT i.branch_code, i.kind, i.left_amount, i.right_amount, i.difference, i.sources, i.note,"
                    " u.email AS noted_by, i.noted_at FROM recon_items i LEFT JOIN users u ON u.id = i.noted_by"
                    " WHERE i.run_id = %s ORDER BY (i.kind = ANY(%s)) DESC, i.branch_code", (run["id"], list(EXCEPTIONS)))
        items = cur.fetchall()
        audit.record(cur, user.tenant_id, user.id, "recon.exported", f"recon_run:{run['id']}")

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    bold = wb.add_format({"bold": True})
    head = wb.add_format({"bold": True, "bg_color": "#E3F0F1", "border": 1, "text_wrap": True})
    cell = wb.add_format({"border": 1, "text_wrap": True, "valign": "top"})
    num = wb.add_format({"num_format": "#,##0.00", "border": 1, "valign": "top"})
    flag = wb.add_format({"border": 1, "bold": True, "font_color": "#B42318", "valign": "top"})
    L, R = run["left_side"]["label"], run["right_side"]["label"]

    ws = wb.add_worksheet("Summary")
    s = run["summary"]
    lines = [("Reconciliation", run["name"]), ("Business date", str(run["business_date"])), ("Version", str(run["version"])),
             ("Status", run["status"].replace("_", " ").upper()), ("Compared", f"{L}  vs  {R}"),
             ("Tolerance", f"{run['tolerance_abs']} Tk / {run['tolerance_pct']}%"),
             ("Prepared by", f"{run['created_by']}  {run['created_at']:%Y-%m-%d %H:%M} UTC"),
             ("Submitted by", f"{run['submitted_by'] or '—'}  {run['submitted_at'] or ''}"),
             ("Signed off by", f"{run['signed_by'] or '—'}  {run['signed_at'] or ''}"),
             (f"{L} total", s["left_total"]), (f"{R} total", s["right_total"]), ("Net difference", s["net_difference"]),
             ("Exceptions", str(s["exceptions"]))]
    for i, (k, v) in enumerate(lines):
        ws.write_string(i, 0, k, bold)
        ws.write_string(i, 1, str(v))
    ws.write_string(len(lines) + 1, 0, "Nothing in either source was changed by this reconciliation.")
    ws.set_column(0, 0, 20)
    ws.set_column(1, 1, 60)

    it = wb.add_worksheet("Items")
    it.write_row(0, 0, ["Branch", "Result", L, R, "Difference", "Explanation", "Explained by", "Source rows"], head)
    for r, i in enumerate(items, start=1):
        it.write_string(r, 0, i["branch_code"], cell)
        it.write_string(r, 1, KIND_LABEL[i["kind"]], flag if i["kind"] in EXCEPTIONS else cell)
        for c, key in ((2, "left_amount"), (3, "right_amount"), (4, "difference")):
            if i[key] is None:
                it.write_string(r, c, "—", cell)
            else:
                it.write_number(r, c, float(i[key]), num)
        it.write_string(r, 5, i["note"] or "", cell)
        it.write_string(r, 6, i["noted_by"] or "", cell)
        refs = [f"{x['file']} row {x['row']}" for side in ("left", "right") for x in i["sources"][side]]
        it.write_string(r, 7, "; ".join(refs), cell)
    it.set_column(0, 1, 16)
    it.set_column(2, 4, 14)
    it.set_column(5, 5, 40)
    it.set_column(6, 6, 22)
    it.set_column(7, 7, 60)
    it.freeze_panes(1, 1)
    wb.close()
    name = f"recon_{run['recon']}_{run['business_date']}_v{run['version']}.xlsx"
    return Response(buf.getvalue(), media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}"'})
