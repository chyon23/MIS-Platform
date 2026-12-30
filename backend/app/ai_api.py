"""AI features: column-mapping hints, report summary drafts, and plain-language KPI questions."""
import datetime as dt
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import ai, audit
from .ai import (MODEL, AiFailed, ask_json, ask_text, require_ai, server_enabled, tenant_mode, usage,
                 unverified_numbers)
from .db import tx
from .deps import User, require
from .files import load
from .kpi import current_kpis, kpi_values
from .parse import Unreadable, is_blank, read_sheet
from .portal import STAFF, as_uuid

router = APIRouter(prefix="/ai")
READERS = ("admin", "mis_officer", "approver", "viewer")


def _fail(e: AiFailed):
    raise HTTPException(502, str(e))


@router.get("/status")
def status(user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        day, month = usage(cur)
        return {"server_enabled": server_enabled(), "mode": tenant_mode(cur), "model": MODEL,
                "used_today": day, "daily_limit": ai.DAILY_LIMIT, "used_month": month, "monthly_limit": ai.MONTHLY_LIMIT}


class SettingsIn(BaseModel):
    ai_mode: Literal["off", "aggregates", "content"]


@router.put("/settings")
def settings(body: SettingsIn, user: User = Depends(require("admin"))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("INSERT INTO tenant_settings (tenant_id, ai_mode) VALUES (%s, %s) ON CONFLICT (tenant_id)"
                    " DO UPDATE SET ai_mode = EXCLUDED.ai_mode, updated_at = now()", (user.tenant_id, body.ai_mode))
        audit.record(cur, user.tenant_id, user.id, "ai.settings", f"tenant:{user.tenant_id}", {"ai_mode": body.ai_mode})
    return {"ai_mode": body.ai_mode}


# ---------- 1. mapping hints: only column names and field names are sent ----------

class MappingHintIn(BaseModel):
    submission_id: str
    sheet: str | None = None
    header_row: int = Field(ge=1, le=1000)


@router.post("/mapping-suggest")
def mapping_suggest(body: MappingHintIn, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        require_ai(cur)
        cur.execute("SELECT s.file_kind, s.sha256, rt.fields FROM submissions s JOIN report_types rt"
                    " ON rt.id = s.report_type_id WHERE s.id = %s", (as_uuid(body.submission_id, "submission"),))
        sub = cur.fetchone()
        if not sub:
            raise HTTPException(404, "Not found")
        try:
            _, _, rows = read_sheet(sub["file_kind"], load(user.tenant_id, sub["sha256"]), body.sheet)
        except Unreadable as e:
            raise HTTPException(422, str(e))
        if body.header_row > len(rows):
            raise HTTPException(422, "Header row is beyond the end of the sheet")
        headers = sorted({str(h).strip() for h in rows[body.header_row - 1] if not is_blank(h)})
        fields = sub["fields"]
        if not headers or not fields:
            return {"suggestions": {}}
        schema = {"type": "object", "additionalProperties": False, "required": ["suggestions"],
                  "properties": {"suggestions": {"type": "array", "items": {
                      "type": "object", "additionalProperties": False, "required": ["field", "column", "confidence"],
                      "properties": {"field": {"type": "string", "enum": [f["name"] for f in fields]},
                                     "column": {"type": "string", "enum": headers + [""]},
                                     "confidence": {"type": "string", "enum": ["high", "medium", "low"]}}}}}}
        text = json.dumps({"fields": [{k: f.get(k) for k in ("name", "label", "type")} for f in fields],
                           "column_headers_in_file": headers}, ensure_ascii=False)
    try:
        out = ask_json(user.tenant_id, user.id, "mapping", (
            "You match spreadsheet column headers to the standard fields of a business report. Headers may be in "
            "Bangla or English, abbreviated or misspelled. For each field pick the one header that holds it, or \"\" "
            "if none does. Never use a header for two fields. Use low confidence when unsure."), text, schema)
    except AiFailed as e:
        _fail(e)
    used, result = set(), {}
    for s in out.get("suggestions", []):
        if s["column"] and s["column"] not in used and s["field"] not in result:
            used.add(s["column"])
            result[s["field"]] = {"column": s["column"], "confidence": s["confidence"]}
    return {"suggestions": result, "label": "AI suggestion - check before saving"}


# ---------- 2. report summary: aggregates only, every number checked ----------

def _facts(run: dict) -> str:
    s, lines = run["summary"], []
    lines.append(f"Report: {s['title']}. Business date: {s['business_date']}. "
                 f"Branches reported: {s['branches_reported']} of {s['branches_total']}.")
    if run["template"] == "daily_summary":
        names = {c["code"]: f"{c['name']}{' (' + c['unit'] + ')' if c['unit'] else ''}" for c in s["columns"]}
        lines.append("Total: " + "; ".join(f"{names[k]} {v or 'none'}" for k, v in s["total"].items()) + ".")
        for r in s["rows"]:
            lines.append(f"Branch {r['branch_code']} ({r['branch_name']}): " + (
                "; ".join(f"{names[k]} {r[k] or 'none'}" for k in names) + "." if r["day_status"] == "accepted"
                else ("no file received." if r["day_status"] == "missing" else "file not accepted.")))
    elif run["template"] == "stock_position":
        t = s["total"]
        lines.append(f"Total stock value: {t['value']}. Low-stock items: {t['low']}. Out of stock: {t['zero']}. "
                     f"Negative stock lines (data problem): {t['negative']}. Not in SKU list: {t['unknown']}.")
        for r in s["rows"]:
            lines.append(f"Branch {r['branch_code']} ({r['branch_name']}): " + (
                f"stock value {r['value']}, low {r['low']}, out of stock {r['zero']}, negative {r['negative']}, "
                f"value change {r['value_change'] or 'not available'}." if r["day_status"] == "accepted"
                else ("no file received." if r["day_status"] == "missing" else "file not accepted.")))
    else:
        t = s["total"]
        lines.append(f"Total today: {t['today']}. Month to date: {t['mtd']}. MTD target: {t['mtd_target']}. "
                     f"Achievement: {t['achievement_pct'] or 'no target'}%.")
        for r in s["rows"]:
            lines.append(f"Branch {r['branch_code']} ({r['branch_name']}): " + (
                f"today {r['today']}, MTD {r['mtd']}, achievement {r['achievement_pct'] or 'no target'}%."
                if r["day_status"] == "accepted"
                else ("no file received." if r["day_status"] == "missing" else "file not accepted.")))
    return "\n".join(lines)


def _template_summary(run: dict, lang: str) -> str:
    s = run["summary"]
    missing = [r["branch_code"] for r in s["rows"] if r["day_status"] != "accepted"]
    if lang == "bn":
        return (f"{s['business_date']}: {s['branches_total']}টির মধ্যে {s['branches_reported']}টি শাখার তথ্য এসেছে। "
                f"{s.get('headline', '')}" + (f" যাদের তথ্য আসেনি বা গৃহীত হয়নি: {', '.join(missing)}।" if missing else ""))
    return (f"{s['business_date']}: {s['branches_reported']} of {s['branches_total']} branches reported. "
            f"{s.get('headline', '')}" + (f" Missing or not accepted: {', '.join(missing)}." if missing else ""))


class SummaryIn(BaseModel):
    lang: Literal["en", "bn"] = "en"


@router.post("/reports/{run_id}/summary", status_code=201)
def draft_summary(run_id: str, body: SummaryIn, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        require_ai(cur)
        cur.execute("SELECT id, template, summary FROM report_runs WHERE id = %s", (as_uuid(run_id, "report"),))
        run = cur.fetchone()
        if not run:
            raise HTTPException(404, "Not found")
        facts = _facts(run)
        language = "Bangla (Bengali script; write numbers with Western digits exactly as given)" if body.lang == "bn" else "English"
    try:
        draft = ask_text(user.tenant_id, user.id, "summary", (
            f"You write a short management summary of a daily MIS report in {language}: 3 to 5 sentences, plain "
            "prose, no headings or lists. Use only the facts given. Copy every number exactly as written in the "
            "facts; do not calculate, round, add or compare numbers yourself. Name branches whose file is missing "
            "or not accepted. No advice, no guesses about causes."), facts)
    except AiFailed as e:
        _fail(e)
    bad = unverified_numbers(draft, facts)
    source = "ai" if draft and not bad else "template"
    text = draft if source == "ai" else _template_summary(run, body.lang)
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("INSERT INTO ai_drafts (tenant_id, run_id, text, verified, model, created_by)"
                    " VALUES (%s, %s, %s, true, %s, %s) RETURNING id, created_at",
                    (user.tenant_id, run["id"], text, MODEL if source == "ai" else None, user.id))
        row = cur.fetchone()
        audit.record(cur, user.tenant_id, user.id, "ai.summary", f"report_run:{run['id']}",
                     {"source": source, "rejected_numbers": sorted(bad)})
    return {"id": str(row["id"]), "text": text, "source": source, "rejected_numbers": sorted(bad)}


@router.get("/reports/{run_id}/summary")
def latest_summary(run_id: str, user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT text, model, created_at FROM ai_drafts WHERE run_id = %s ORDER BY created_at DESC LIMIT 1",
                    (as_uuid(run_id, "report"),))
        return cur.fetchone()


# ---------- 3. KPI questions: the model only picks KPI, date and branch; code computes the answer ----------

class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@router.post("/ask")
def ask(body: AskIn, user: User = Depends(require(*READERS))):
    with tx(user.tenant_id, user.id) as cur:
        require_ai(cur)
        kpis = current_kpis(cur)
        if not kpis:
            raise HTTPException(422, "No KPIs are defined yet")
        cur.execute("SELECT code, name FROM branches ORDER BY code")
        branches = cur.fetchall()
        cur.execute("SELECT (now() AT TIME ZONE 'Asia/Dhaka')::date AS d")
        today = cur.fetchone()["d"]
        schema = {"type": "object", "additionalProperties": False, "required": ["kpi", "date", "scope"],
                  "properties": {"kpi": {"type": "string", "enum": [k["code"] for k in kpis] + ["none"]},
                                 "date": {"type": "string", "description": "YYYY-MM-DD"},
                                 "scope": {"type": "string", "enum": ["TOTAL"] + [b["code"] for b in branches]}}}
        catalogue = {"today": str(today), "kpis": [{"code": k["code"], "name": k["name"], "unit": k["unit"]} for k in kpis],
                     "branches": [{"code": b["code"], "name": b["name"]} for b in branches], "question": body.question}
    try:
        pick = ask_json(user.tenant_id, user.id, "ask", (
            "You translate a manager's question (Bangla or English) into a lookup: which KPI, which date and which "
            "branch, using only the codes given. Resolve words like today, yesterday, গতকাল against 'today'. Use "
            "TOTAL when no branch is named. Use kpi \"none\" when no KPI in the list answers the question. Never "
            "answer the question yourself."), json.dumps(catalogue, ensure_ascii=False), schema)
    except AiFailed as e:
        _fail(e)
    if pick["kpi"] == "none":
        return {"understood": False, "kpis": [k["name"] for k in kpis]}
    try:
        day = dt.date.fromisoformat(pick["date"])
    except ValueError:
        raise HTTPException(422, "Could not work out the date; please write it as YYYY-MM-DD")
    if day > today:
        raise HTTPException(422, "That date is in the future")
    kpi = next(k for k in kpis if k["code"] == pick["kpi"])
    with tx(user.tenant_id, user.id) as cur:
        values = kpi_values(cur, kpi, day)  # computed by code from accepted files, never by the model
        value = values["total"] if pick["scope"] == "TOTAL" else values["branches"].get(pick["scope"])
        status = None if pick["scope"] == "TOTAL" else values["status"].get(pick["scope"])
        audit.record(cur, user.tenant_id, user.id, "ai.ask", f"kpi:{kpi['code']}",
                     {"question": body.question[:200], "date": str(day), "scope": pick["scope"]})
    return {"understood": True, "kpi": kpi["code"], "kpi_name": kpi["name"], "kpi_version": kpi["version"],
            "unit": kpi["unit"], "date": str(day), "scope": pick["scope"], "status": status,
            "value": None if value is None else format(value.normalize(), "f"),
            "label": "Verified", "source": f"KPI {kpi['code']} v{kpi['version']} over accepted '{kpi['report_type']}' files"}
