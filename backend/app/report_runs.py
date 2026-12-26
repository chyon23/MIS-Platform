"""Report workflow: generate -> pending_approval -> approved | rejected -> distributed.

Controls (maker-checker):
- the person who generated a report can never approve it;
- approval names the exact file (sha256) the approver reviewed; a different file cannot be approved;
- only approved reports can be sent, only to the report type's recipient list;
- regenerating supersedes a pending run; approved and sent runs are never changed.
"""
import datetime as dt
import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import audit
from .db import tx
from .deps import EMAIL, User, require
from .files import load, store
from .masters import XLSX
from .notify import send_email
from .whatsapp import PHONE, WhatsAppError, send_document
from .portal import STAFF, as_uuid
from .reports import RendererUnavailable, flash_html, flash_xlsx, render_pdf, sales_flash
from .stock_report import stock_html, stock_position, stock_xlsx
from .monthly_pack import monthly_pack, pack_html, pack_xlsx
from .summary_report import daily_summary, summary_html, summary_xlsx

router = APIRouter(prefix="/reports")
REVIEWERS = ("admin", "mis_officer", "approver")
APPROVERS = ("admin", "approver")
RUN_COLUMNS = ("r.id, rt.code AS report_type, r.template, r.business_date, r.version, r.status, r.sha256, r.pdf_sha256,"
               " r.summary,"
               " r.generated_at, coalesce(g.email, 'scheduler') AS generated_by, r.decided_at, d.email AS decided_by, r.decision_note,"
               " r.distributed_at, r.recipients, r.diff, p.version AS revises_version")
RUN_FROM = (" FROM report_runs r JOIN report_types rt ON rt.id = r.report_type_id"
            " LEFT JOIN users g ON g.id = r.generated_by LEFT JOIN users d ON d.id = r.decided_by"
            " LEFT JOIN report_runs p ON p.id = r.revises")


def _run(cur, run_id: str, lock: bool = False) -> dict:
    cur.execute("SELECT r.*, rt.code AS report_code, rt.name AS report_name FROM report_runs r"
                " JOIN report_types rt ON rt.id = r.report_type_id WHERE r.id = %s" + (" FOR UPDATE OF r" if lock else ""),
                (as_uuid(run_id, "report"),))
    run = cur.fetchone()
    if not run:
        raise HTTPException(404, "Not found")
    return run


DIFF_FIELDS = {"sales_flash": ("day_status", "today", "mtd", "achievement_pct"),
               "monthly_pack": ("mtd", "days_reported", "achievement_pct", "projected"),
               "stock_position": ("day_status", "qty", "value", "low", "zero", "negative")}


def diff_summary(template: str, old: dict, new: dict) -> list[dict]:
    """What changed between two versions of a report: per branch and in total, for the figures that matter."""
    fields = DIFF_FIELDS.get(template) or ("day_status", *new.get("kpi_codes", []))
    out = []
    olds = {r["branch_code"]: r for r in old.get("rows", [])} | {"TOTAL": old.get("total", {})}
    news = {r["branch_code"]: r for r in new.get("rows", [])} | {"TOTAL": new.get("total", {})}
    for branch in [*sorted(set(olds) | set(news) - {"TOTAL"}), "TOTAL"]:
        a, b = olds.get(branch, {}), news.get(branch, {})
        for f in fields:
            if f in a or f in b:
                if str(a.get(f)) != str(b.get(f)):
                    out.append({"branch": branch, "field": f, "old": a.get(f), "new": b.get(f)})
    return out


TEMPLATES = {  # template -> (calculate, excel, html)
    "sales_flash": (lambda cur, b: sales_flash(cur, b.report_type, b.business_date, b.amount_field), flash_xlsx, flash_html),
    "stock_position": (lambda cur, b: stock_position(cur, b.report_type, b.business_date, b.sku_field, b.qty_field),
                       stock_xlsx, stock_html),
    "daily_summary": (lambda cur, b: daily_summary(cur, b.report_type, b.business_date), summary_xlsx, summary_html),
    "monthly_pack": (lambda cur, b: monthly_pack(cur, b.report_type, b.business_date, b.amount_field), pack_xlsx, pack_html),
}


class GenerateIn(BaseModel):
    report_type: str
    business_date: dt.date
    template: Literal["sales_flash", "stock_position", "daily_summary", "monthly_pack"] = "sales_flash"
    amount_field: str = "amount"
    sku_field: str = "sku"
    qty_field: str = "qty"


@router.post("/runs", status_code=201)
def generate(body: GenerateIn, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        try:
            return build_run(cur, user.tenant_id, user.id, body)
        except ValueError as e:
            raise HTTPException(422, str(e))
        except RendererUnavailable as e:
            raise HTTPException(503, str(e))  # no half-made report: try again when the renderer is up


def build_run(cur, tenant_id, actor_id, body: GenerateIn) -> dict:
    """Calculate, write Excel + PDF, store, record. actor_id None = the scheduler. Raises ValueError / RendererUnavailable."""
    calculate, to_xlsx, to_html = TEMPLATES[body.template]
    result = calculate(cur, body)
    cur.execute("SELECT id FROM report_types WHERE code = %s", (body.report_type,))
    rt_id = cur.fetchone()["id"]
    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{rt_id}:{body.business_date}",))
    cur.execute("SELECT coalesce(max(version), 0) + 1 AS v FROM report_runs"
                " WHERE report_type_id = %s AND business_date = %s", (rt_id, body.business_date))
    version = cur.fetchone()["v"]
    now = dt.datetime.now(dt.timezone.utc)
    data = to_xlsx(result["summary"], result["inputs"], version, now)
    digest = store(tenant_id, data)
    pdf = render_pdf(to_html(result["summary"], result["inputs"], version, now, digest))
    pdf_digest = store(tenant_id, pdf) if pdf else None
    result["summary"].pop("all_alerts", None)  # full lists live in the files; the stored summary stays small
    cur.execute("SELECT id, summary FROM report_runs WHERE report_type_id = %s AND business_date = %s AND template = %s"
                " AND status IN ('approved', 'distributed') ORDER BY version DESC LIMIT 1",
                (rt_id, body.business_date, body.template))
    earlier = cur.fetchone()
    changes = diff_summary(body.template, earlier["summary"], result["summary"]) if earlier else None
    cur.execute("UPDATE report_runs SET status = 'superseded' WHERE report_type_id = %s AND business_date = %s"
                " AND template = %s AND status = 'pending_approval'", (rt_id, body.business_date, body.template))
    cur.execute("INSERT INTO report_runs (tenant_id, template, report_type_id, business_date, version, sha256,"
                " pdf_sha256, summary, inputs, generated_by, generated_at, revises, diff)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " RETURNING id", (tenant_id, body.template, rt_id, body.business_date, version, digest, pdf_digest,
                                  json.dumps(result["summary"]), json.dumps(result["inputs"]), actor_id, now,
                                  earlier["id"] if earlier else None, json.dumps(changes) if earlier else None))
    run_id = cur.fetchone()["id"]
    audit.record(cur, tenant_id, actor_id, "report.generated", f"report_run:{run_id}",
                 {"report_type": body.report_type, "template": body.template, "date": str(body.business_date),
                  "version": version,
                  "sha256": digest, "pdf_sha256": pdf_digest, "inputs": len(result["inputs"])})
    return {"id": str(run_id), "version": version, "sha256": digest, "pdf_sha256": pdf_digest,
            "status": "pending_approval"}


@router.get("/runs")
def list_runs(report_type: str, business_date: dt.date, user: User = Depends(require(*REVIEWERS))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute(f"SELECT {RUN_COLUMNS}{RUN_FROM} WHERE rt.code = %s AND r.business_date = %s ORDER BY r.version DESC",
                    (report_type, business_date))
        return cur.fetchall()


@router.get("/runs/{run_id}/file")
def run_file(run_id: str, user: User = Depends(require(*REVIEWERS))):
    with tx(user.tenant_id, user.id) as cur:
        run = _run(cur, run_id)
        audit.record(cur, user.tenant_id, user.id, "report.downloaded", f"report_run:{run['id']}")
    name = f"{run['report_code']}_{run['business_date']}_v{run['version']}.xlsx"
    return Response(load(user.tenant_id, run["sha256"]), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Content-SHA256": run["sha256"]})


@router.get("/runs/{run_id}/pdf")
def run_pdf(run_id: str, user: User = Depends(require(*REVIEWERS))):
    with tx(user.tenant_id, user.id) as cur:
        run = _run(cur, run_id)
        if not run["pdf_sha256"]:
            raise HTTPException(404, "This report has no PDF")
        audit.record(cur, user.tenant_id, user.id, "report.downloaded", f"report_run:{run['id']}", {"format": "pdf"})
    name = f"{run['report_code']}_{run['business_date']}_v{run['version']}.pdf"
    return Response(load(user.tenant_id, run["pdf_sha256"]), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


class ApproveIn(BaseModel):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    note: str | None = Field(None, max_length=500)


class RejectIn(BaseModel):
    note: str = Field(min_length=3, max_length=500)


def _decide(run_id: str, user: User, approve: bool, sha256: str | None, note: str | None) -> dict:
    with tx(user.tenant_id, user.id) as cur:
        run = _run(cur, run_id, lock=True)
        if run["status"] != "pending_approval":
            raise HTTPException(409, f"This report is {run['status'].replace('_', ' ')}, not waiting for approval")
        if str(run["generated_by"]) == user.id:
            raise HTTPException(403, "You generated this report, so someone else must approve it")
        if approve and sha256 != run["sha256"]:
            raise HTTPException(409, "The file you reviewed is not this report's file; download it again")
        status = "approved" if approve else "rejected"
        cur.execute("UPDATE report_runs SET status = %s, decided_by = %s, decided_at = now(), decision_note = %s"
                    " WHERE id = %s", (status, user.id, note, run["id"]))
        audit.record(cur, user.tenant_id, user.id, f"report.{status}", f"report_run:{run['id']}",
                     {"sha256": run["sha256"], "note": note})
    return {"id": str(run["id"]), "status": status}


@router.post("/runs/{run_id}/approve")
def approve(run_id: str, body: ApproveIn, user: User = Depends(require(*APPROVERS))):
    return _decide(run_id, user, True, body.sha256, body.note)


@router.post("/runs/{run_id}/reject")
def reject(run_id: str, body: RejectIn, user: User = Depends(require(*APPROVERS))):
    return _decide(run_id, user, False, None, body.note)


@router.post("/runs/{run_id}/distribute")
def distribute(run_id: str, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        run = _run(cur, run_id, lock=True)
        if run["status"] != "approved":
            raise HTTPException(409, "Only approved reports can be sent")
        cur.execute("SELECT email FROM report_recipients WHERE report_type_id = %s ORDER BY email", (run["report_type_id"],))
        to = [r["email"] for r in cur.fetchall()]
        if not to:
            raise HTTPException(422, "No recipients set for this report")
        phones = [a for a in to if PHONE.match(a)]   # recipients are email addresses or WhatsApp numbers
        emails = [a for a in to if a not in phones]
        cur.execute("SELECT 1 FROM report_runs WHERE report_type_id = %s AND business_date = %s AND template = %s"
                    " AND status = 'distributed'", (run["report_type_id"], run["business_date"], run["template"]))
        revised = cur.fetchone() is not None
        s = run["summary"]
        subject = f"{'REVISED: ' if revised else ''}{run['report_name']} {run['business_date']} (v{run['version']})"
        body = (f"{s['title']} for {s['business_date']}.\n"
                f"Branches reported: {s['branches_reported']} of {s['branches_total']}.\n"
                f"{s.get('headline', '')}\n\n")
        if revised and run["diff"]:
            body += "Changed since the version sent earlier:\n" + "".join(
                f"  {c['branch']} {c['field']}: {c['old'] if c['old'] is not None else '-'} -> "
                f"{c['new'] if c['new'] is not None else '-'}\n" for c in run["diff"][:20])
            body += (f"  ... and {len(run['diff']) - 20} more (see the file)\n" if len(run["diff"]) > 20 else "") + "\n"
        cur.execute("SELECT text, model FROM ai_drafts WHERE run_id = %s ORDER BY created_at DESC LIMIT 1", (run["id"],))
        draft = cur.fetchone()
        if draft:
            label = "AI-drafted, every figure checked against the report" if draft["model"] else "Summary"
            body += f"{label}:\n{draft['text']}\n\n"
        body += f"Approved by a second person. File SHA-256: {run['sha256']}\n"
        base = f"{run['report_code']}_{run['business_date']}_v{run['version']}"
        files = [(f"{base}.xlsx", load(user.tenant_id, run["sha256"]), XLSX)]
        if run["pdf_sha256"]:
            files.insert(0, (f"{base}.pdf", load(user.tenant_id, run["pdf_sha256"]), "application/pdf"))
        # Email first, inside the transaction: if it fails, the run stays "approved" and can be retried.
        delivered = send_email(emails, subject, body, files) if emails else False
        whatsapp, whatsapp_error = False, None
        if phones:  # after email has gone, a WhatsApp failure is reported, not retried (that would resend email)
            try:
                whatsapp = send_document(phones, files[0][0], files[0][1], files[0][2],
                                         [f"{subject}", s.get("headline", "")[:900]])
            except (WhatsAppError, OSError) as e:
                whatsapp_error = str(e)[:300]
        cur.execute("UPDATE report_runs SET status = 'distributed', distributed_at = now(), recipients = %s WHERE id = %s",
                    (to, run["id"]))
        audit.record(cur, user.tenant_id, user.id, "report.distributed", f"report_run:{run['id']}",
                     {"to": to, "revised": revised, "delivered": delivered, "whatsapp": whatsapp,
                      "whatsapp_error": whatsapp_error, "sha256": run["sha256"]})
    return {"id": str(run["id"]), "status": "distributed", "to": to, "revised": revised, "delivered": delivered,
            "whatsapp": whatsapp, "whatsapp_error": whatsapp_error}


class RecipientsIn(BaseModel):
    emails: list[str] = Field(max_length=100)


@router.get("/recipients/{report_type}")
def get_recipients(report_type: str, user: User = Depends(require(*REVIEWERS))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT r.email FROM report_recipients r JOIN report_types rt ON rt.id = r.report_type_id"
                    " WHERE rt.code = %s ORDER BY r.email", (report_type,))
        return [r["email"] for r in cur.fetchall()]


@router.put("/recipients/{report_type}")
def set_recipients(report_type: str, body: RecipientsIn, user: User = Depends(require("admin"))):
    emails = sorted({e.strip().lower() for e in body.emails if e.strip()})
    bad = [e for e in emails if not PHONE.match(e) and (not EMAIL.match(e) or re.search(r"[\r\n,;]", e))]
    if bad:
        raise HTTPException(422, f"Not an email or a WhatsApp number like +8801712345678: {', '.join(bad)}")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT id FROM report_types WHERE code = %s", (report_type,))
        rt = cur.fetchone()
        if not rt:
            raise HTTPException(404, "Unknown report type")
        cur.execute("DELETE FROM report_recipients WHERE report_type_id = %s", (rt["id"],))
        for e in emails:
            cur.execute("INSERT INTO report_recipients (tenant_id, report_type_id, email) VALUES (%s, %s, %s)",
                        (user.tenant_id, rt["id"], e))
        audit.record(cur, user.tenant_id, user.id, "report.recipients_set", f"report_type:{report_type}", {"emails": emails})
    return emails


# ---------- automatic runs ----------

class ScheduleIn(BaseModel):
    report_type: str
    template: Literal["sales_flash", "stock_position", "daily_summary", "monthly_pack"] = "sales_flash"
    run_at: dt.time
    day_offset: Literal[0, 1] = 0  # 0: today's report, 1: yesterday's (for early-morning runs)
    amount_field: str = "amount"
    sku_field: str = "sku"
    qty_field: str = "qty"
    active: bool = True


@router.get("/schedules")
def list_schedules(user: User = Depends(require(*REVIEWERS))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT id, report_type, template, options, run_at, day_offset, active FROM report_schedules"
                    " ORDER BY report_type, template")
        return cur.fetchall()


@router.put("/schedules")
def save_schedule(body: ScheduleIn, user: User = Depends(require(*STAFF))):
    """One schedule per report type and template; saving again changes it."""
    options = {k: getattr(body, k) for k in ("amount_field", "sku_field", "qty_field")}
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT 1 FROM report_types WHERE code = %s", (body.report_type,))
        if not cur.fetchone():
            raise HTTPException(422, "Unknown report type")
        cur.execute("INSERT INTO report_schedules (tenant_id, report_type, template, options, run_at, day_offset, active,"
                    " created_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
                    " ON CONFLICT (tenant_id, report_type, template) DO UPDATE SET options = EXCLUDED.options,"
                    " run_at = EXCLUDED.run_at, day_offset = EXCLUDED.day_offset, active = EXCLUDED.active RETURNING id",
                    (user.tenant_id, body.report_type, body.template, json.dumps(options), body.run_at, body.day_offset,
                     body.active, user.id))
        sid = cur.fetchone()["id"]
        audit.record(cur, user.tenant_id, user.id, "report.schedule_saved", f"report_schedule:{sid}",
                     body.model_dump(mode="json"))
    return {"id": str(sid)}
