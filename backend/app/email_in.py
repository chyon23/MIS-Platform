"""Email-in: branches email their file to  <inbox>+<branch intake token>@<domain>.
The token picks the branch and the sender must be an active submitter of that branch.
Subject may hold the report type in brackets and a date, e.g. "[daily_sales] 2026-12-22".
Run from backend/:  python -m app.email_in poll     (IMAP_HOST, IMAP_USER, IMAP_PASSWORD)
shortcut: sender check trusts the From header; rely on the mail provider's DMARC/SPF and the secret token.
"""
import datetime as dt
import email
import email.policy
import imaplib
import os
import re
import sys
from email.utils import getaddresses, parseaddr

from . import audit
from .db import tx
from .files import FileRejected, ScannerUnavailable
from .notify import send_email
from .portal import record_submission

TOKEN = re.compile(r"\+([0-9a-f]{32})@", re.I)
TYPE = re.compile(r"\[([a-z0-9_]{1,40})\]", re.I)
DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def ingest(msg: email.message.EmailMessage) -> list[dict]:
    """Record every attachment of one message. Returns one result per attachment (or one 'ignored')."""
    recipients = getaddresses(msg.get_all("To", []) + msg.get_all("Delivered-To", []) + msg.get_all("Cc", []))
    tokens = {m.group(1).lower() for _, addr in recipients if (m := TOKEN.search(addr))}
    sender = parseaddr(msg.get("From", ""))[1]
    match = None
    with tx() as cur:
        for token in tokens:
            cur.execute("SELECT * FROM intake_lookup(%s, %s)", (token, sender))
            if (match := cur.fetchone()):
                break
    if not match:
        return [{"status": "ignored", "reason": "unknown branch address or sender"}]

    subject = msg.get("Subject", "")
    results = []
    with tx(match["tenant_id"], match["user_id"]) as cur:
        cur.execute("SELECT code, (now() AT TIME ZONE timezone)::date AS today FROM report_types ORDER BY code")
        types = cur.fetchall()
        m = TYPE.search(subject)
        if m:
            report_type = m.group(1).lower()
        elif len(types) == 1:
            report_type = types[0]["code"]
        else:
            report_type = None
        d = DATE.search(subject)
        try:
            business_date = dt.date.fromisoformat(d.group(1)) if d else (types[0]["today"] if types else None)
        except ValueError:
            business_date = None
        attachments = [p for p in msg.iter_attachments() if p.get_filename()]
        if not attachments:
            results.append({"status": "rejected", "reason": "No attached file"})
        for part in attachments:
            name = part.get_filename()
            try:
                if not report_type:
                    raise FileRejected("Put the report type in the subject, e.g. [daily_sales]")
                if not business_date:
                    raise FileRejected("Put the date in the subject as YYYY-MM-DD")
                saved = record_submission(cur, match["tenant_id"], match["user_id"], match["branch_id"],
                                          report_type, business_date, name, part.get_payload(decode=True) or b"",
                                          "email")
                results.append({"status": "received", "file": name, **saved})
            except FileRejected as e:
                audit.record(cur, match["tenant_id"], match["user_id"], "submission.rejected", f"email:{name}",
                             {"reason": str(e), "channel": "email"})
                results.append({"status": "rejected", "file": name, "reason": str(e)})
    rejected = [r for r in results if r["status"] == "rejected"]
    if rejected:  # tell the sender; data errors are also emailed by process(), this covers file-level refusals
        lines = "\n".join(f"- {r.get('file', '')}: {r['reason']}" for r in rejected if "reason" in r)
        if lines:
            try:  # the files are already recorded; a mail server problem must not undo or repeat that
                send_email([sender], f"Not accepted: {subject[:80]}",
                           f"These attachments were not accepted / এই ফাইলগুলো গ্রহণ করা যায়নি:\n{lines}\n")
            except Exception as e:
                print("refusal notice not sent:", type(e).__name__, ascii(str(e))[:200])
    return results


def poll() -> None:
    imap = imaplib.IMAP4_SSL(os.environ["IMAP_HOST"])
    imap.login(os.environ["IMAP_USER"], os.environ["IMAP_PASSWORD"])
    imap.select("INBOX")
    _, ids = imap.search(None, "UNSEEN")
    for num in ids[0].split():
        _, data = imap.fetch(num, "(RFC822)")
        msg = email.message_from_bytes(data[0][1], policy=email.policy.default)
        try:
            print(num.decode(), ascii(ingest(msg)))
        except ScannerUnavailable as e:
            print(num.decode(), "kept unread, will retry:", ascii(str(e)))
            continue  # stays unread, so the next poll tries again
        except Exception as e:  # one bad message must not stop the others; flagged for a person to look at
            print(num.decode(), "skipped and flagged:", type(e).__name__, ascii(str(e))[:300])
            imap.store(num, "+FLAGS", "\\Flagged")
        imap.store(num, "+FLAGS", "\\Seen")
    imap.logout()


if __name__ == "__main__":
    if sys.argv[1:] == ["poll"]:
        poll()
    else:
        raise SystemExit(__doc__)
