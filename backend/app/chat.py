"""Report by message or photo: a sender writes what they would say on the phone, or sends a photo of a memo.

1. /chat/read  - the AI picks the report type and fills its fields. Nothing is saved except the photos (as evidence).
                 The draft goes through the same checks as a file, so the sender sees problems before sending.
2. /chat/submit - the sender has checked (and maybe corrected) the draft. It becomes a normal submission
                  (channel 'chat'): same storage, validation, versions, audit and approval as an upload.
AI never writes data on its own: only what the sender confirms is saved. Needs the company's AI mode 'content'.
Voice: the recording goes to our own Whisper service (SPEECH_URL, docker service "speech"), never outside; its text
then goes through the same reader. Photos and recordings are kept as evidence (their sha256 travel as "photos").
"""
import csv
import datetime as dt
import io
import json
import os
import re

import httpx

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from . import audit
from .ai import AiFailed, ask_json, numbers_in, require_ai, server_enabled, tenant_mode
from .db import tx
from .deps import User, require
from .files import FileRejected, store
from .parse import apply_mapping, convert, is_blank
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


def _audio_ok(data: bytes) -> bool:
    """webm, ogg/opus (WhatsApp voice notes), wav, mp3, m4a."""
    return (data.startswith((b"\x1aE\xdf\xa3", b"OggS", b"ID3", b"\xff\xfb", b"\xff\xf3"))
            or (data[:4] == b"RIFF" and data[8:12] == b"WAVE") or data[4:8] == b"ftyp")


def transcribe(data: bytes) -> str:
    url = os.environ.get("SPEECH_URL")
    if not url:
        raise HTTPException(503, "Voice is not set up on this server")
    try:
        r = httpx.post(f"{url.rstrip('/')}/transcribe", content=data, timeout=300)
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
    return _rows_from_one(issues)


def _rows_from_one(issues: list[dict]) -> list[dict]:
    """The checks count the header as row 1; on the chat screen the first value row is row 1."""
    return [{**i, "row": i["row"] - 1} if isinstance(i.get("row"), int) else i for i in issues]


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
        return {"enabled": server_enabled() and tenant_mode(cur) == "content", "voice": bool(os.environ.get("SPEECH_URL"))}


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
    heard = ""
    if recording:
        with tx(user.tenant_id, user.id) as cur:
            require_ai(cur, "content")  # don't spend a minute of CPU on a recording the reader may not use
        heard = transcribe(recording)  # outside any transaction: it can take a while
        text = f"{text}\n{heard}".strip()
    with tx(user.tenant_id, user.id) as cur:
        require_ai(cur, "content")
        # shortcut: "today" is Bangladesh time; read report_types.timezone if a company ever runs elsewhere
        cur.execute("SELECT code, name, (now() AT TIME ZONE 'Asia/Dhaka')::date AS today FROM branches WHERE id = %s",
                    (branch,))
        b = cur.fetchone()
        if not b:
            raise HTTPException(422, "Unknown branch")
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
            out = ask_json(cur, user.tenant_id, user.id, "chat_read", (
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
        photo_shas = [store(user.tenant_id, data) for _, data in images] + \
            ([store(user.tenant_id, recording)] if recording else [])
        # the same picture or recording, byte for byte, already confirmed once: a re-sent memo
        cur.execute("SELECT min(created_at)::date AS d FROM audit_log WHERE action = 'chat.submitted'"
                    " AND details->'photos' ?| %s", (photo_shas,))
        sent_before = cur.fetchone()["d"] if photo_shas else None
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


class SubmitIn(BaseModel):
    branch_id: str | None = None
    report_type: str = Field(min_length=1, max_length=60)
    business_date: dt.date
    rows: list[dict[str, str | None]] = Field(min_length=1, max_length=MAX_ROWS)
    photos: list[str] = Field(default_factory=list, max_length=MAX_PHOTOS)
    message: str = Field("", max_length=MAX_TEXT)


@router.post("/submit", status_code=201)
def submit(body: SubmitIn, user: User = Depends(require("submitter", *STAFF))):
    if any(not SHA.match(p) for p in body.photos):
        raise HTTPException(422, "Bad photo reference")
    branch = _branch(user, body.branch_id)
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT fields FROM report_types WHERE code = %s", (body.report_type,))
        rt = cur.fetchone()
        if not rt or not rt["fields"]:
            raise HTTPException(422, "Unknown report type")
        names = [f["name"] for f in rt["fields"]]
        rows = [{n: (r.get(n) or "").strip() for n in names} for r in body.rows]
        _fill_line_numbers(rt, rows)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(names)
        w.writerows([r[n] for n in names] for r in rows)
        try:
            result = record_submission(cur, user.tenant_id, user.id, branch, body.report_type, body.business_date,
                                       "chat.csv", buf.getvalue().encode("utf-8"), "chat")
        except FileRejected as e:
            raise HTTPException(422, str(e))
        audit.record(cur, user.tenant_id, user.id, "chat.submitted", f"submission:{result['id']}",
                     {"photos": body.photos, "message_chars": len(body.message)})
        return {**result, "issues": _rows_from_one(result["issues"])}
