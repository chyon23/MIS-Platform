"""Report by WhatsApp: a DSR writes, sends a memo photo or a voice note to the company's WhatsApp number.

Same reader and checks as the portal (chat.draft_from). The system replies with what it read; nothing is saved until
the sender answers "হ্যাঁ" (yes). "না" (no) drops it. A new message replaces an unconfirmed draft.
For a report without key fields (collections, bank ...) the reply also lists the day's earlier rows: "হ্যাঁ" sends
the new rows together with them, "বদলাও" (replace) sends the new rows in place of them, e.g. a corrected amount.

Setup (Meta WhatsApp Business Cloud API): WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_APP_SECRET (every
webhook call is checked against its signature), WHATSAPP_VERIFY_TOKEN (Meta's one-time webhook check), and in
Setup each branch user's WhatsApp number, which works only after that phone sends back the code Setup shows.
Unknown numbers get one short answer and nothing else.
"""
import datetime as dt
import hashlib
import hmac
import json
import os
import re
from collections import OrderedDict

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from . import audit, insights, whatsapp
from .ai import BN_DIGITS
from .chat import (MAX_AUDIO_BYTES, MAX_PHOTO_BYTES, SubmitIn, _audio_ok, _photo_kind, attach_day, draft_from,
                   submit_draft)
from .db import tx
from .deps import User

router = APIRouter(prefix="/whatsapp")
YES = {"হ্যাঁ", "হ্যা", "হা", "হাঁ", "yes", "y", "ok", "ঠিক", "ঠিক আছে", "confirm", "ha", "hya"}
NO = {"না", "no", "n", "বাতিল", "cancel", "na"}
REPLACE = {"বদলাও", "বদলান", "replace", "change", "bodlao"}
DRAFT_HOURS = 24
_seen: OrderedDict = OrderedDict()  # shortcut: message ids in memory, so a restart may re-read a redelivered message


@router.get("/webhook")
def verify(mode: str = Query("", alias="hub.mode"), token: str = Query("", alias="hub.verify_token"),
           challenge: str = Query("", alias="hub.challenge")):
    expected = os.environ.get("WHATSAPP_VERIFY_TOKEN", "")
    if mode == "subscribe" and expected and hmac.compare_digest(token, expected):
        return PlainTextResponse(challenge)
    raise HTTPException(403, "Verification failed")


@router.post("/webhook")
async def receive(request: Request, background: BackgroundTasks):
    secret = os.environ.get("WHATSAPP_APP_SECRET", "")
    if not secret:
        raise HTTPException(503, "WhatsApp is not set up on this server")
    body = await request.body()
    sent = request.headers.get("X-Hub-Signature-256", "")
    if not hmac.compare_digest(sent, "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()):
        raise HTTPException(403, "Bad signature")
    data = await request.json()
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []):
                mid = msg.get("id", "")
                if mid in _seen:
                    continue
                _seen[mid] = True
                if len(_seen) > 5000:
                    _seen.popitem(last=False)
                background.add_task(handle, msg)  # answer Meta at once; reading a voice note takes a while
    return {"ok": True}


def _issue(x: dict) -> str:
    where = " ".join(str(p) for p in (x.get("row") and f"#{x['row']}", x.get("field")) if p)
    return f"{where}: {x['code']}" if where else x["code"]


def _summary(draft: dict) -> str:
    lines = [f"{draft['report_name']} · {draft['business_date']}"]
    split = draft.get("earlier_from")
    for i, r in enumerate(draft["rows"][:20], 1):
        if split is not None and i == split + 1:
            lines.append("— আজ আগে জমা হয়েছে / sent earlier today —")
        lines.append(f"{i}. " + ", ".join(f"{k}: {v}" for k, v in r.items() if v and k != "line_no"))
    if len(draft["rows"]) > 20:
        lines.append(f"... +{len(draft['rows']) - 20}")
    problems = [x for x in draft.get("issues", []) if x.get("severity") != "info"]
    if problems:
        lines.append(f"⚠ {len(problems)} problem(s) / সমস্যা: " + "; ".join(_issue(x) for x in problems[:3]))
    if draft.get("question"):
        lines.append(draft["question"])
    if split is not None and split < len(draft["rows"]):
        lines.append("আগেরগুলোর সাথে যোগ করতে 'হ্যাঁ', আগেরগুলোর বদলে শুধু নতুনটা রাখতে 'বদলাও', বাতিল করতে 'না'।\n"
                     "Reply 'yes' to add to today's rows, 'replace' to keep only the new rows instead, 'no' to cancel.")
    else:
        lines.append("ঠিক থাকলে 'হ্যাঁ' লিখুন, বাতিল করতে 'না'। ভুল থাকলে ঠিক করে আবার পাঠান।\n"
                     "Reply 'yes' to send, 'no' to cancel, or send it again corrected.")
    return "\n".join(lines)


def handle(msg: dict) -> None:
    phone = "+" + str(msg.get("from", "")).lstrip("+")
    try:
        reply = _handle(phone, msg)
    except HTTPException as e:
        reply = f"পড়া গেল না / Could not read it: {e.detail}"
    except whatsapp.WhatsAppError as e:
        reply = f"ফাইল আনা গেল না / Could not fetch the file: {e}"
    if reply:
        try:
            whatsapp.send_text(phone, reply)
        except whatsapp.WhatsAppError as e:
            print(f"whatsapp reply failed: {e}")


def _handle(phone: str, msg: dict) -> str:
    with tx() as cur:
        cur.execute("SELECT * FROM whatsapp_lookup(%s)", (phone,))
        who = cur.fetchone()
    if not who:
        code = re.sub(r"\D", "", ((msg.get("text") or {}).get("body", "")).translate(BN_DIGITS))
        if msg.get("type") == "text" and len(code) == 6:
            with tx() as cur:
                cur.execute("SELECT * FROM whatsapp_verify(%s, %s)", (phone, code))
                done = cur.fetchone()
            if done:
                with tx(done["tenant_id"], done["user_id"]) as cur:
                    audit.record(cur, done["tenant_id"], done["user_id"], "whatsapp.verified", f"user:{done['user_id']}",
                                 {"number": phone[:6] + "…"})
                return "নম্বর যাচাই হয়েছে। এখন এখান থেকে রিপোর্ট পাঠাতে পারবেন।\nNumber verified. You can send reports here now."
            return "কোডটা মেলেনি বা মেয়াদ শেষ। MIS-কে নতুন কোড দিতে বলুন।\nThat code did not match or has expired. Ask MIS for a new one."
        return "এই নম্বরটি কোনো শাখার ব্যবহারকারী হিসেবে যুক্ত বা যাচাই করা নেই। MIS-কে জানান।\n" \
               "This number is not registered or not verified. Ask your MIS team."
    user = User(id=str(who["user_id"]), tenant_id=str(who["tenant_id"]), email=who["email"], role="submitter",
                branch_id=str(who["branch_id"]), mfa=False)
    kind = msg.get("type")
    text = (msg.get("text") or {}).get("body", "").strip() if kind == "text" else ""
    if kind == "text" and text.casefold() in YES | NO | REPLACE:
        with tx(user.tenant_id, user.id) as cur:
            cur.execute("DELETE FROM whatsapp_drafts WHERE user_id = %s AND created_at > now() - %s * interval '1 hour'"
                        " RETURNING draft", (user.id, DRAFT_HOURS))
            row = cur.fetchone()
        if not row:
            return "পাঠানোর মতো কোনো খসড়া নেই। আগে রিপোর্টটা পাঠান।\nNothing waiting to be sent. Send the report first."
        if text.casefold() in NO:
            return "বাতিল করা হলো। / Cancelled."
        d = row["draft"]
        rows = d["rows"]
        if text.casefold() in REPLACE:
            if "earlier_from" not in d:
                return "এই রিপোর্টে 'বদলাও' লাগে না: একই লাইন আবার পাঠালে নিজেই বদলে যায়। 'হ্যাঁ' লিখুন।\n" \
                       "This report replaces the same lines by itself. Reply 'yes'."
            rows = rows[:d["earlier_from"]]  # the new rows only: today's earlier ones are dropped
        result = submit_draft(user, user.branch_id, SubmitIn(report_type=d["report_type"], business_date=d["business_date"],
                                                             rows=rows, photos=d["photos"], message=d.get("message", ""),
                                                             base=d.get("base")))
        if result["processing"] == "rejected":
            return "ফেরত এসেছে, ঠিক করে আবার পাঠান। / Sent back, please correct and send again:\n" + "\n".join(
                _issue(i) for i in result["issues"] if i.get("severity") == "block")[:1500]
        return "জমা হয়েছে। ধন্যবাদ! / Received, thank you." + (" (দেরিতে / late)" if result.get("late") else "")
    images, recording = [], b""
    if kind == "image":
        data = whatsapp.download(msg["image"]["id"], MAX_PHOTO_BYTES)
        images = [(_photo_kind(data), data)]
        text = (msg["image"].get("caption") or "").strip()
    elif kind == "audio":
        recording = whatsapp.download(msg["audio"]["id"], MAX_AUDIO_BYTES)
        if not _audio_ok(recording):
            raise HTTPException(422, "Unsupported recording format")
    elif kind != "text" or not text:
        return "লেখা, মেমোর ছবি বা ভয়েস পাঠান। / Send text, a memo photo or a voice note."
    draft = attach_day(user, user.branch_id, draft_from(user, user.branch_id, text, images, recording))
    if not draft.get("report_type"):
        return draft.get("question") or "কোন রিপোর্ট বোঝা গেল না। / Which report is this?"
    credit = []
    if draft["report_type"] == insights.MEMO:
        with tx(user.tenant_id, user.id) as cur:
            credit = insights.credit_check(cur, user.branch_id, insights.order_values(draft["rows"]),
                                           dt.date.fromisoformat(draft["business_date"]))
    keep = {k: draft[k] for k in ("report_type", "report_name", "business_date", "rows", "photos", "earlier_from", "base")
            if k in draft}
    keep["message"] = text
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("INSERT INTO whatsapp_drafts (user_id, tenant_id, draft) VALUES (%s, %s, %s::jsonb)"
                    " ON CONFLICT (user_id) DO UPDATE SET draft = EXCLUDED.draft, created_at = now()",
                    (user.id, user.tenant_id, json.dumps(keep, ensure_ascii=False)))
    return _summary(draft) + "".join(
        f"\n⚠ {c['party']}: বকেয়া {c['due']}" + (f", সীমা {c['limit']} (অর্ডারসহ {c['after_order']})" if c["over_limit"] else "")
        + (f", {c['old_days']} দিনের বেশি পুরনো {c['old_due']}" if c["old_due"] != "0.00" else "") for c in credit)
