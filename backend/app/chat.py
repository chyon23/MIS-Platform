"""Report by message or photo: a sender writes what they would say on the phone, or sends a photo of a memo.

1. /chat/read  - the AI picks the report type and fills its fields. Nothing is saved except the photos (as evidence).
                 The draft goes through the same checks as a file, so the sender sees problems before sending.
2. /chat/submit - the sender has checked (and maybe corrected) the draft. It becomes a normal submission
                  (channel 'chat'): same storage, validation, versions, audit and approval as an upload.
AI never writes data on its own: only what the sender confirms is saved. Needs the company's AI mode 'content'.
Voice: the recording goes to our own Whisper service (SPEECH_URL, docker service "speech"), never outside; its text
then goes through the same reader. Photos and recordings are kept as evidence (their sha256 travel as "photos").
Layouts: a photo of a form whose layout was saved (layouts.py) is read by our own OCR service first, with no AI and
no cost. AI reads it only when no layout matches or the checks find a problem, and only if the company allows AI.
"""
import difflib
import csv
import datetime as dt
import io
import json
import os
import re
from decimal import Decimal, InvalidOperation

import httpx

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from . import audit, layouts, rules_reader
from .ai import AiFailed, ask_json, numbers_in, require_ai, server_enabled, tenant_mode
from .db import tx
from .deps import User, require
from .files import FileRejected, store
from .parse import apply_mapping, convert, is_blank, rows_from_one
from .portal import STAFF, as_uuid, record_submission

router = APIRouter(prefix="/chat")

MAX_TEXT = 4000
MAX_PHOTOS = 4
MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_ROWS = 200
SKU_HINTS = 300  # product list sent so the AI can turn "Radhuni holud 200g" into a code
PHOTO_KINDS = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png"}
SHA = re.compile(r"^[0-9a-f]{64}$")
MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_DAY_ROWS = 1000  # a key-less day's draft carries the day's earlier rows too


def _audio_ok(data: bytes) -> bool:
    """webm, ogg/opus (WhatsApp voice notes), wav, mp3, m4a."""
    return (data.startswith((b"\x1aE\xdf\xa3", b"OggS", b"ID3", b"\xff\xfb", b"\xff\xf3"))
            or (data[:4] == b"RIFF" and data[8:12] == b"WAVE") or data[4:8] == b"ftyp")


def transcribe(data: bytes, hint: str = "") -> str:
    """hint: product names, so Whisper writes them the way the product list does."""
    url = os.environ.get("SPEECH_URL")
    if not url:
        raise HTTPException(503, "Voice is not set up on this server")
    try:
        r = httpx.post(f"{url.rstrip('/')}/transcribe", content=data, timeout=300,
                       headers={"X-Prompt": hint.encode("utf-8").hex()} if hint else {})
    except httpx.HTTPError as e:
        raise HTTPException(503, f"Speech service not reachable: {e}") from e
    if r.status_code != 200:
        try:
            reason = r.json().get("error", r.status_code)
        except ValueError:
            reason = r.status_code
        raise HTTPException(422 if r.status_code in (413, 422) else 502, f"Could not read the recording: {reason}")
    text = r.json()["text"].strip()
    if not text:
        raise HTTPException(422, "Nothing could be heard in the recording")
    return text


def _branch(user: User, branch_id: str | None) -> str:
    if user.role == "submitter":
        return user.branch_id  # submitters only send for their own branch
    if not branch_id:
        raise HTTPException(422, "branch_id is required")
    return as_uuid(branch_id, "branch")


def _photo_kind(data: bytes) -> str:
    for magic, kind in PHOTO_KINDS.items():
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise HTTPException(422, "Photos must be JPEG, PNG or WebP")


def _report_types(cur) -> list[dict]:
    cur.execute("SELECT code, name, fields FROM report_types WHERE jsonb_array_length(fields) > 0"
                " ORDER BY code")
    return cur.fetchall()


def _check(rt: dict, rows: list[dict], cur) -> list[dict]:
    """Run the report type's normal checks on draft rows without saving anything."""
    names = [f["name"] for f in rt["fields"]]
    grid = [names] + [[r.get(n, "") for n in names] for r in rows]
    lookups = {}
    if any(f.get("lookup") == "sku" for f in rt["fields"]):
        cur.execute("SELECT code_norm FROM skus WHERE active")
        lookups["sku"] = {r["code_norm"] for r in cur.fetchall()}
    _, issues, _ = apply_mapping(grid, 1, {n: n for n in names}, rt["fields"], rt["key_fields"], lookups, rt["rules"])
    return rows_from_one(issues)


def _fill_line_numbers(rt: dict, rows: list[dict]) -> None:
    """A memo's lines are numbered in the order they were read (per memo when there is a memo_no)."""
    if not any(f["name"] == "line_no" for f in rt["fields"]):
        return
    seen: dict[str, int] = {}
    for r in rows:
        if is_blank(r.get("line_no")):
            group = str(r.get("memo_no") or r.get("bill_no") or "")
            seen[group] = seen.get(group, 0) + 1
            r["line_no"] = str(seen[group])


def _unseen_numbers(rt: dict, rows: list[dict], text: str) -> list[dict]:
    """Numbers the sender should look at twice: not written as digits in the message (e.g. said as words),
    or read from a photo. Purely a hint for the confirm screen."""
    said = numbers_in(text)
    out = []
    for i, r in enumerate(rows):
        for f in rt["fields"]:
            if f.get("type") in ("number", "integer") and not is_blank(r.get(f["name"])):
                try:
                    value = numbers_in(str(abs(convert(r[f["name"]], f["type"]))))
                except (ValueError, ArithmeticError):
                    continue
                if not value <= said:
                    out.append({"row": i + 1, "field": f["name"]})
    return out


@router.get("/enabled")
def enabled(user: User = Depends(require("submitter", *STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        ai = _ai_on(cur)
        cur.execute("SELECT count(*) AS n FROM layouts")
        saved = layouts.enabled() and cur.fetchone()["n"] > 0
        rules = _rules_on(cur)
        return {"enabled": ai or saved or rules, "ai": ai, "layouts": saved, "rules": rules,
                "voice": (ai or rules) and bool(os.environ.get("SPEECH_URL"))}


def _ai_on(cur) -> bool:
    return server_enabled() and tenant_mode(cur) == "content"


def _rules_on(cur) -> bool:
    """The order memo can be read without AI when the company has it and a product list."""
    cur.execute("SELECT EXISTS (SELECT 1 FROM report_types WHERE code = %s) AND EXISTS (SELECT 1 FROM skus WHERE active)"
                " AS ok", (rules_reader.REPORT_TYPE,))
    return cur.fetchone()["ok"]


def _product_hint(cur) -> str:
    cur.execute("SELECT name FROM skus WHERE active ORDER BY code LIMIT 60")
    return ", ".join(r["name"] for r in cur.fetchall())[:800]  # Whisper's prompt is short (224 tokens)


def _read_by_rules(cur, user: User, b: dict, text: str, recording: bytes, heard: str, ai: bool) -> dict | None:
    """The draft read without AI, or None when the AI should read instead (something not understood and AI allowed)."""
    cur.execute("SELECT code, name, fields, key_fields, rules FROM report_types WHERE code = %s",
                (rules_reader.REPORT_TYPE,))
    rt = cur.fetchone()
    cur.execute("SELECT code, name, unit_price FROM skus WHERE active")
    result = rules_reader.read(text, cur.fetchall())
    if ai and not rules_reader.complete(result):
        return None
    if not result["rows"]:
        raise HTTPException(422, "Could not find a product and quantity in the message. Say the shop, then each"
                                 " product with its quantity.")
    rows = result["rows"][:MAX_ROWS]
    _fill_line_numbers(rt, rows)
    check = result["unclear"] + ([{"row": i + 1, "field": "qty"} for i in range(len(rows))] if recording else [])
    photo_shas, sent_before = _evidence(cur, user, [], recording)
    audit.record(cur, user.tenant_id, user.id, "chat.read", f"branch:{b['code']}",
                 {"report_type": rt["code"], "rows": len(rows), "photos": photo_shas, "reader": "rules"})
    question = ("Not understood: " + " / ".join(result["unplaced"])) if result["unplaced"] else ""
    return {"report_type": rt["code"], "report_name": rt["name"], "business_date": str(b["today"]),
            "fields": rt["fields"], "rows": rows, "issues": _check(rt, rows, cur), "check": check,
            "from_photo": False, "from_voice": bool(recording), "heard": heard, "question": question,
            "photos": photo_shas, "by_rules": True, "sent_before": str(sent_before) if sent_before else None}


def _evidence(cur, user: User, images: list, recording: bytes) -> tuple[list[str], dt.date | None]:
    """Store photos and recordings; and the date the same bytes were already confirmed once (a re-sent memo)."""
    shas = [store(user.tenant_id, data) for _, data in images] + ([store(user.tenant_id, recording)] if recording else [])
    if not shas:
        return shas, None
    cur.execute("SELECT min(created_at)::date AS d FROM audit_log WHERE action = 'chat.submitted'"
                " AND details->'photos' ?| %s", (shas,))
    return shas, cur.fetchone()["d"]


def _match_products(cur, rt: dict, rows: list[dict]) -> list[dict]:
    """OCR copies product names as printed or written: map a close match to its code, and ask the sender to look."""
    field = next((f["name"] for f in rt["fields"] if f.get("lookup") == "sku"), None)
    if not field:
        return []
    cur.execute("SELECT code, name FROM skus WHERE active")
    skus = cur.fetchall()
    codes = {s["code"].lower(): s["code"] for s in skus}
    names = {s["name"].lower(): s["code"] for s in skus}
    looked = []
    for i, r in enumerate(rows):
        value = (r.get(field) or "").strip().lower()
        if not value or value in codes:
            r[field] = codes.get(value, r.get(field))
            continue
        close = difflib.get_close_matches(value, list(names) + list(codes), n=1, cutoff=0.75)
        if close:
            r[field] = names.get(close[0]) or codes[close[0]]
            looked.append({"row": i + 1, "field": field})
    return looked


def _read_by_layout(user: User, branch: str, images: list) -> dict | None:
    """The draft from saved layouts, or None when AI should read instead (no match; or a problem and AI allowed)."""
    with tx(user.tenant_id, user.id) as cur:
        saved = layouts.layouts_for(cur, user.tenant_id)
    if not saved:
        return None
    readings = [layouts.read_photo(data, saved) for _, data in images]  # outside a transaction: it takes seconds
    ids = {r["template"] for r in readings}
    if None in ids or len(ids) != 1:
        return None
    layout = next(t for t in saved if t["id"] in ids)
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT code, (now() AT TIME ZONE 'Asia/Dhaka')::date AS today FROM branches WHERE id = %s",
                    (branch,))
        b = cur.fetchone()
        rt = next((t for t in _report_types(cur) if t["code"] == layout["report_type"]), None)
        if not b or not rt:
            return None
        cur.execute("SELECT key_fields, rules FROM report_types WHERE code = %s", (rt["code"],))
        rt.update(cur.fetchone())
        names = {f["name"] for f in rt["fields"]}
        rows, unclear = [], []
        for reading in readings:
            unclear += [{"row": u["row"] + len(rows), "field": u["field"]} for u in reading["unclear"] if u["field"] in names]
            rows += [{k: v for k, v in r.items() if k in names} for r in reading["rows"]]
        rows = rows[:MAX_ROWS]
        unclear += [c for c in _match_products(cur, rt, rows) if c not in unclear]
        _fill_line_numbers(rt, rows)
        issues = _check(rt, rows, cur)
        if issues and _ai_on(cur):
            return None  # let the AI try; the sender still confirms whatever it reads
        photo_shas, sent_before = _evidence(cur, user, images, b"")
        audit.record(cur, user.tenant_id, user.id, "chat.read", f"branch:{b['code']}",
                     {"report_type": rt["code"], "rows": len(rows), "photos": photo_shas, "layout": layout["name"]})
        return {"report_type": rt["code"], "report_name": rt["name"], "business_date": str(b["today"]),
                "fields": rt["fields"], "rows": rows, "issues": issues, "check": unclear,
                "from_photo": True, "from_voice": False, "heard": "", "question": "", "photos": photo_shas,
                "layout": layout["name"], "sent_before": str(sent_before) if sent_before else None}


@router.post("/read")
def read(text: str = Form(""), branch_id: str | None = Form(None), photos: list[UploadFile] = File(default=[]),
         audio: UploadFile | None = File(None), user: User = Depends(require("submitter", *STAFF))):
    # plain def: FastAPI runs it in a worker thread, so the slow AI and speech calls don't block other requests
    text = text.strip()
    if len(text) > MAX_TEXT:
        raise HTTPException(422, f"Message is longer than {MAX_TEXT} characters")
    if len(photos) > MAX_PHOTOS:
        raise HTTPException(422, f"At most {MAX_PHOTOS} photos at a time")
    images = []
    for p in photos:
        data = p.file.read(MAX_PHOTO_BYTES + 1)
        if len(data) > MAX_PHOTO_BYTES:
            raise HTTPException(422, "A photo is larger than 5 MB")
        images.append((_photo_kind(data), data))
    recording = audio.file.read(MAX_AUDIO_BYTES + 1) if audio else b""
    if len(recording) > MAX_AUDIO_BYTES:
        raise HTTPException(422, "The recording is larger than 10 MB")
    if recording and not _audio_ok(recording):
        raise HTTPException(422, "Unsupported recording format")
    if not text and not images and not recording:
        raise HTTPException(422, "Write a message or add a photo")
    branch = _branch(user, branch_id)
    return attach_day(user, branch, draft_from(user, branch, text, images, recording))


def draft_from(user: User, branch: str, text: str, images: list, recording: bytes) -> dict:
    """The draft for a message, photos and/or a recording. Shared by the portal and WhatsApp."""
    if images and not text and not recording and layouts.enabled():
        draft = _read_by_layout(user, branch, images)
        if draft:
            return draft
    heard = ""
    with tx(user.tenant_id, user.id) as cur:
        ai, rules = _ai_on(cur), not images and _rules_on(cur)
        if not ai and not rules:
            require_ai(cur, "content")  # explains why nothing can read it; before a minute of speech CPU
        hint = _product_hint(cur) if recording else ""
    if recording:
        heard = transcribe(recording, hint)  # outside any transaction: it can take a while
        text = f"{text}\n{heard}".strip()
    with tx(user.tenant_id, user.id) as cur:
        # shortcut: "today" is Bangladesh time; read report_types.timezone if a company ever runs elsewhere
        cur.execute("SELECT code, name, (now() AT TIME ZONE 'Asia/Dhaka')::date AS today FROM branches WHERE id = %s",
                    (branch,))
        b = cur.fetchone()
        if not b:
            raise HTTPException(422, "Unknown branch")
        if rules:
            draft = _read_by_rules(cur, user, b, text, recording, heard, ai)
            if draft:
                return draft
        require_ai(cur, "content")
        types = _report_types(cur)
        if not types:
            raise HTTPException(422, "No report types are set up yet")
        cur.execute("SELECT code, name FROM skus WHERE active ORDER BY code LIMIT %s", (SKU_HINTS,))
        skus = cur.fetchall()
        all_fields = sorted({f["name"] for t in types for f in t["fields"]})
        schema = {"type": "object", "additionalProperties": False,
                  "required": ["report_type", "business_date", "rows", "question"],
                  "properties": {
                      "report_type": {"type": "string", "enum": [t["code"] for t in types] + ["unknown"]},
                      "business_date": {"type": "string"},
                      "rows": {"type": "array", "items": {
                          "type": "object", "additionalProperties": False, "required": ["cells"],
                          "properties": {"cells": {"type": "array", "items": {
                              "type": "object", "additionalProperties": False, "required": ["field", "value", "unclear"],
                              "properties": {"field": {"type": "string", "enum": all_fields},
                                             "value": {"type": "string"},
                                             "unclear": {"type": "boolean"}}}}}}},
                      "question": {"type": "string"}}}
        context = json.dumps({
            "today": str(b["today"]), "sender_branch": {"code": b["code"], "name": b["name"]},
            "report_types": [{"code": t["code"], "name": t["name"],
                              "fields": [{k: f.get(k) for k in ("name", "label", "type", "required")}
                                         for f in t["fields"]]} for t in types],
            "products": [{"code": s["code"], "name": s["name"]} for s in skus]}, ensure_ascii=False)
    try:
        out = ask_json(user.tenant_id, user.id, "chat_read", (
            "You turn a business report sent as a chat message and/or photos (often Bangla, Banglish or English,"
            " sometimes handwritten) into rows for one of the listed report types. Rules: copy values exactly as"
            " written; write numbers as plain digits (convert words like 'সোয়া লাখ' or '1.25 lakh' to 125000);"
            " never guess a value that is not there: leave it out. Set unclear=true on a cell whose writing or sound you"
            " could not read with certainty (smudged, crossed out, ambiguous digit, unclear word). A total written once for a whole memo goes on that"
            " memo's first row (e.g. memo_total), never computed by you. For products use the code from the product"
            " list when the match is clear, otherwise copy the name as written. business_date is YYYY-MM-DD"
            " (resolve 'today'/'yesterday'/'আজ'/'গতকাল' from today's date; empty if not said). If the report"
            " type is unclear use 'unknown'. In question, ask briefly, in the sender's language, for anything"
            " required that is missing or unreadable; empty string if nothing is missing."),
            f"Context:\n{context}\n\nMessage from the sender:\n{text or '(no text, see the photos)'}",
            schema, images, max_tokens=8000)
    except AiFailed as e:
        raise HTTPException(502, str(e))
    with tx(user.tenant_id, user.id) as cur:
        photo_shas, sent_before = _evidence(cur, user, images, recording)
        audit.record(cur, user.tenant_id, user.id, "chat.read", f"branch:{b['code']}",
                     {"report_type": out["report_type"], "rows": len(out["rows"]), "photos": photo_shas})
        rt = next((t for t in types if t["code"] == out["report_type"]), None)
        if not rt:
            return {"report_type": None, "question": out["question"] or "Which report is this?", "photos": photo_shas,
                    "heard": heard, "sent_before": str(sent_before) if sent_before else None}
        cur.execute("SELECT key_fields, rules FROM report_types WHERE code = %s", (rt["code"],))
        rt.update(cur.fetchone())
        names = {f["name"] for f in rt["fields"]}
        rows = [{c["field"]: c["value"] for c in r["cells"] if c["field"] in names} for r in out["rows"]][:MAX_ROWS]
        # cells to look at: what the reader marks unclear, plus (for typed text) numbers not written as digits.
        # The reader's own "clear" is not trusted to hide anything: the checks still run on every cell.
        unclear = [{"row": i + 1, "field": c["field"]} for i, r in enumerate(out["rows"][:MAX_ROWS])
                   for c in r["cells"] if c.get("unclear") and c["field"] in names]
        _fill_line_numbers(rt, rows)
        try:
            day = dt.date.fromisoformat(out["business_date"]) if out["business_date"] else b["today"]
        except ValueError:
            day = b["today"]
        return {"report_type": rt["code"], "report_name": rt["name"], "business_date": str(day),
                "fields": rt["fields"], "rows": rows, "issues": _check(rt, rows, cur) if rows else [],
                "check": unclear + ([] if images or recording or not text else
                                    [c for c in _unseen_numbers(rt, rows, text) if c not in unclear]),
                "from_photo": bool(images), "from_voice": bool(recording), "heard": heard,
                "question": out["question"], "photos": photo_shas,
                "sent_before": str(sent_before) if sent_before else None}


def _key(value) -> str:
    text = "" if value is None else str(value).strip()
    try:
        return format(Decimal(text).normalize(), "f")  # 2, "2.0" and 2.0 are the same line number
    except InvalidOperation:
        return text.casefold()


def _day_file(cur, branch, report_type: str, day: dt.date) -> dict | None:
    """The accepted file that decides this branch's day (the latest), or None."""
    cur.execute("""SELECT s.id FROM submissions s JOIN report_types rt ON rt.id = s.report_type_id
                    WHERE s.branch_id = %s AND rt.code = %s AND s.business_date = %s AND s.processing = 'accepted'
                    ORDER BY s.received_at DESC LIMIT 1""", (branch, report_type, day))
    return cur.fetchone()


def _day_rows(cur, last: dict | None, names: list) -> list[dict]:
    if not last:
        return []
    cur.execute("SELECT data FROM submission_rows WHERE submission_id = %s ORDER BY source_row", (last["id"],))
    return [{n: "" if r["data"].get(n) is None else _cell(r["data"][n]) for n in names} for r in cur.fetchall()]


def _cell(v) -> str:
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)  # stored 4.0 is shown as 4


def _earlier_rows(cur, branch, report_type: str, day: dt.date, key_fields: list, names: list, new: list) -> list[dict]:
    """The latest file of the day decides the day, so a second DSR's message must not wipe the first one's rows.
    Returns that day's accepted rows that the new message does not replace (same key: e.g. the same DSR, or the
    same memo and line). Only for report types with key fields: a key-less day is sent whole (see attach_day)."""
    earlier = _day_rows(cur, _day_file(cur, branch, report_type, day), names)
    replaced = {tuple(_key(r.get(k)) for k in key_fields) for r in new}
    return [r for r in earlier if tuple(_key(r.get(k)) for k in key_fields) not in replaced]


def attach_day(user: User, branch: str, draft: dict) -> dict:
    """A report without key fields (collections, bank deposits, a store's closing ...) cannot tell a second message
    from a correction. So its draft carries the day's earlier rows after the new ones: the sender sees the whole day,
    removes or fixes a row there, and sends the day as one. `base` names the file the draft was built on; a send
    whose base is no longer the day's latest file is refused, so a repeat or a stale outbox item never adds twice."""
    if not draft.get("rows"):
        return draft
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT fields, key_fields FROM report_types WHERE code = %s", (draft["report_type"],))
        rt = cur.fetchone()
        if not rt or rt["key_fields"]:
            return draft
        last = _day_file(cur, branch, draft["report_type"], dt.date.fromisoformat(draft["business_date"]))
        earlier = _day_rows(cur, last, [f["name"] for f in rt["fields"]])
    return {**draft, "earlier_from": len(draft["rows"]), "rows": draft["rows"] + earlier,
            "base": str(last["id"]) if last else ""}


class SubmitIn(BaseModel):
    branch_id: str | None = None
    report_type: str = Field(min_length=1, max_length=60)
    business_date: dt.date
    rows: list[dict[str, str | None]] = Field(min_length=1, max_length=MAX_DAY_ROWS)
    photos: list[str] = Field(default_factory=list, max_length=MAX_PHOTOS)
    message: str = Field("", max_length=MAX_TEXT)
    base: str | None = Field(None, max_length=40)  # key-less reports: the day file the draft was built on


@router.post("/submit", status_code=201)
def submit(body: SubmitIn, user: User = Depends(require("submitter", *STAFF))):
    if any(not SHA.match(p) for p in body.photos):
        raise HTTPException(422, "Bad photo reference")
    return submit_draft(user, _branch(user, body.branch_id), body)


def submit_draft(user: User, branch: str, body: SubmitIn) -> dict:
    """The confirmed draft becomes a normal submission. Shared by the portal and WhatsApp."""
    with tx(user.tenant_id, user.id) as cur:
        # one confirm at a time per branch, report and day: two DSRs confirming together must not each build the
        # day from the same earlier file (the second would drop the first one's rows)
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"chat:{user.tenant_id}:{branch}:{body.report_type}:{body.business_date}",))
        cur.execute("SELECT fields, key_fields FROM report_types WHERE code = %s", (body.report_type,))
        rt = cur.fetchone()
        if not rt or not rt["fields"]:
            raise HTTPException(422, "Unknown report type")
        names = [f["name"] for f in rt["fields"]]
        rows = [{n: (r.get(n) or "").strip() for n in names} for r in body.rows]
        _fill_line_numbers(rt, rows)
        if rt["key_fields"]:
            kept = _earlier_rows(cur, branch, body.report_type, body.business_date, rt["key_fields"], names, rows)
        else:  # the draft already holds the whole day; refuse it if the day changed since it was read
            last = _day_file(cur, branch, body.report_type, body.business_date)
            if (str(last["id"]) if last else "") != (body.base or ""):
                raise HTTPException(409, "This day's report changed after you read it (sent again, or by someone"
                                         " else). Read your message again to see the whole day, then send.")
            kept = []
        rows += kept  # the sender's rows first, so the checks' row numbers still match what they typed
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(names)
        w.writerows([r[n] for n in names] for r in rows)
        try:
            result = record_submission(cur, user.tenant_id, user.id, branch, body.report_type, body.business_date,
                                       "chat.csv", buf.getvalue().encode("utf-8"), "chat",
                                       staff=user.role in STAFF)
        except FileRejected as e:
            raise HTTPException(422, str(e))
        audit.record(cur, user.tenant_id, user.id, "chat.submitted", f"submission:{result['id']}",
                     {"photos": body.photos, "message_chars": len(body.message), "kept_rows": len(kept)})
        return result  # processing already numbers chat rows from 1
