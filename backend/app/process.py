"""Turn a stored submission into standard rows: find the branch's mapping, parse, validate, record the outcome."""
import datetime as dt
import json

from . import audit
from .files import load
from .db import after_commit
from .notify import send_email
from .parse import Unreadable, apply_mapping, describe, issue, read_sheet, rows_from_one


def process(cur, tenant_id, submission_id, notify: bool = True) -> dict:
    """Outcome is one of: unprocessed (report type has no fields), needs_mapping, accepted, rejected."""
    cur.execute("""SELECT s.id, s.branch_id, s.report_type_id, s.channel, s.file_kind, s.sha256, s.submitted_by,
                          s.business_date, b.code AS branch_code, rt.name AS report_name, rt.fields, rt.key_fields,
                          rt.rules
                     FROM submissions s JOIN branches b ON b.id = s.branch_id
                     JOIN report_types rt ON rt.id = s.report_type_id
                    WHERE s.id = %s""", (submission_id,))
    sub = cur.fetchone()
    if not sub["fields"]:
        return {"processing": "unprocessed", "issues": []}
    cur.execute("SELECT id, version, sheet, header_row, columns FROM mappings"
                " WHERE branch_id = %s AND report_type_id = %s ORDER BY version DESC LIMIT 1",
                (sub["branch_id"], sub["report_type_id"]))
    mapping = cur.fetchone()
    if sub["channel"] == "chat":  # the chat reader writes the field names as headers; the branch's Excel mapping doesn't apply
        mapping = {"id": None, "version": None, "sheet": None, "header_row": 1,
                   "columns": {f["name"]: f["name"] for f in sub["fields"]}}

    records, issues, outcome = [], [], "needs_mapping"
    if mapping:
        try:
            _, _, rows = read_sheet(sub["file_kind"], load(tenant_id, sub["sha256"]), mapping["sheet"])
            lookups = {}
            if any(f.get("lookup") == "sku" for f in sub["fields"]):
                cur.execute("SELECT code_norm FROM skus WHERE active")
                lookups["sku"] = {r["code_norm"] for r in cur.fetchall()}
            records, issues, layout_ok = apply_mapping(rows, mapping["header_row"], mapping["columns"],
                                                       sub["fields"], sub["key_fields"], lookups, sub["rules"])
            if layout_ok:
                issues += _seen_before(cur, sub, records)
            if layout_ok:
                outcome = "rejected" if any(i["severity"] == "block" for i in issues) else "accepted"
        except Unreadable:
            issues, outcome = [issue("unreadable")], "rejected"

    if sub["channel"] == "chat":  # the board, the email and the reply all count the sender's rows from 1
        issues = rows_from_one(issues)
    cur.execute("DELETE FROM submission_rows WHERE submission_id = %s", (submission_id,))
    if outcome == "accepted":
        cur.executemany("INSERT INTO submission_rows (tenant_id, submission_id, source_row, data) VALUES (%s, %s, %s, %s)",
                        [(tenant_id, submission_id, row, json.dumps(data)) for row, data in records])
    cur.execute("UPDATE submissions SET processing = %s, mapping_id = %s, issues = %s, processed_at = now()"
                " WHERE id = %s", (outcome, mapping["id"] if mapping else None, json.dumps(issues), submission_id))
    audit.record(cur, tenant_id, None, "submission.processed", f"submission:{submission_id}",
                 {"outcome": outcome, "rows": len(records), "issues": len(issues),
                  "mapping_version": mapping["version"] if mapping else None})
    if outcome == "rejected" and notify:
        _tell_branch(cur, sub, issues)
    return {"processing": outcome, "rows": len(records), "issues": issues}


SEEN_WINDOW = dt.timedelta(days=90)


def _seen_before(cur, sub, records) -> list[dict]:
    """not_seen_before rules: a value (e.g. a memo number) that is already in another accepted file, of any branch,
    within 90 days. The same branch and day is skipped: that is a corrected resubmission, not a duplicate."""
    out = []
    for rule in sub["rules"] or []:
        if rule.get("type") != "not_seen_before":
            continue
        field = rule["fields"][0]
        first_row = {}
        for row, data in records:
            if data.get(field) not in (None, ""):
                first_row.setdefault(str(data[field]), row)
        if not first_row:
            continue
        cur.execute("""
            WITH latest AS (
                SELECT DISTINCT ON (branch_id, business_date) id, branch_id, business_date, processing FROM submissions
                 WHERE report_type_id = %(rt)s AND business_date BETWEEN %(lo)s AND %(hi)s
                 ORDER BY branch_id, business_date, received_at DESC)
            SELECT DISTINCT ON (r.data->>%(f)s) r.data->>%(f)s AS v, l.business_date, b.code
              FROM latest l JOIN branches b ON b.id = l.branch_id JOIN submission_rows r ON r.submission_id = l.id
             WHERE l.processing = 'accepted' AND NOT (l.branch_id = %(br)s AND l.business_date = %(d)s)
               AND r.data->>%(f)s = ANY(%(vals)s)
             ORDER BY r.data->>%(f)s, l.business_date""",
                    {"rt": sub["report_type_id"], "lo": sub["business_date"] - SEEN_WINDOW,
                     "hi": sub["business_date"] + SEEN_WINDOW, "f": field, "br": sub["branch_id"],
                     "d": sub["business_date"], "vals": list(first_row)})
        out += [issue("seen_before", first_row[r["v"]], field, r["v"], rule.get("severity", "warn"),
                      date=str(r["business_date"]), branch=r["code"]) for r in cur.fetchall()]
    return out


def _tell_branch(cur, sub, issues) -> None:
    """Reject-and-resubmit loop: the branch learns exactly which rows to fix."""
    cur.execute("SELECT email FROM users WHERE is_active AND (id = %s OR (branch_id = %s AND role = 'submitter'))",
                (sub["submitted_by"], sub["branch_id"]))
    to = sorted({r["email"] for r in cur.fetchall()})
    if not to:
        return
    blocking = [i for i in issues if i["severity"] == "block"][:15]
    lines_en = "\n".join("- " + describe(i, "en") for i in blocking)
    lines_bn = "\n".join("- " + describe(i, "bn") for i in blocking)
    body = (f"Your file for '{sub['report_name']}' ({sub['branch_code']}, {sub['business_date']}) was not accepted.\n"
            f"Please fix these and upload again:\n{lines_en}\n\n"
            f"'{sub['report_name']}' ({sub['branch_code']}, {sub['business_date']})-এর ফাইলটি গ্রহণ করা যায়নি।\n"
            f"নিচের ভুলগুলো ঠিক করে আবার আপলোড করুন:\n{lines_bn}\n")
    subject = f"Fix and resubmit: {sub['report_name']} {sub['business_date']} / আবার জমা দিন"
    after_commit(lambda: send_email(to, subject, body))  # SMTP down must not lose the upload or hold the connection
