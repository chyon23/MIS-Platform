"""Scheduled jobs. Run from backend/:
    python -m app.jobs remind          every 15 min: email branches that missed the cut-off
    python -m app.jobs anchor          daily: write each company's audit-log head to ANCHOR_FILE
    python -m app.jobs verify-anchors  any time: check the database still matches every saved anchor
    python -m app.jobs purge-files     daily: delete raw files past the retention period (figures are kept)
    python -m app.jobs auto-reports    every 5 min: build scheduled reports that are due, ask approvers to review
    python -m app.jobs kpi-alerts      after the day's cut-offs (and again later): email new KPI threshold breaches
shortcut: run by Windows Task Scheduler / cron; move to a job queue (procrastinate) when there are more jobs.
"""
import datetime as dt
import re
import json
import os
import sys
from pathlib import Path

from . import audit
from .db import tx
from .notify import send_email
from .portal import status_rows

BD = dt.timezone(dt.timedelta(hours=6))  # Bangladesh time, no daylight saving


def remind() -> list[dict]:
    """Email submitters of each branch that is MISSING after cut-off. At most one reminder per branch/report/day."""
    sent = []
    with tx() as cur:
        cur.execute("SELECT list_tenant_ids() AS id")
        tenant_ids = [r["id"] for r in cur.fetchall()]
    for tenant_id in tenant_ids:
        with tx(tenant_id) as cur:
            cur.execute("SELECT code, name FROM report_types ORDER BY code")
            for rt in cur.fetchall():
                board = status_rows(cur, rt["code"], None)
                for b in board["branches"]:
                    if b["status"] != "missing":
                        continue
                    target = f"reminder:{b['branch_id']}:{rt['code']}:{board['business_date']}"
                    cur.execute("SELECT 1 FROM audit_log WHERE action = 'reminder.sent' AND target = %s", (target,))
                    if cur.fetchone():
                        continue
                    cur.execute("SELECT email FROM users WHERE branch_id = %s AND role = 'submitter' AND is_active",
                                (b["branch_id"],))
                    to = [r["email"] for r in cur.fetchall()]
                    if not to:
                        continue
                    subject = f"Missing: {rt['name']} for {board['business_date']} / জমা হয়নি"
                    body = (f"{b['branch_name']} ({b['branch_code']}) has not sent '{rt['name']}' for "
                            f"{board['business_date']}. The cut-off was {board['cutoff']}. Please upload it now.\n\n"
                            f"{b['branch_name']} শাখা থেকে {board['business_date']} তারিখের '{rt['name']}' এখনো জমা হয়নি। "
                            f"শেষ সময় ছিল {board['cutoff']}। দয়া করে এখনই আপলোড করুন।\n")
                    delivered = send_email(to, subject, body)
                    audit.record(cur, tenant_id, None, "reminder.sent", target, {"to": to, "delivered": delivered})
                    sent.append({"tenant_id": str(tenant_id), "branch": b["branch_code"], "report_type": rt["code"],
                                 "to": to, "delivered": delivered})
            sent += _remind_dsrs(cur, tenant_id)
    return sent


def _remind_dsrs(cur, tenant_id) -> list[dict]:
    """After the DSR sales cut-off: each branch learns which of its DSRs have not reported today (once a day)."""
    from .field_ops import missing_dsrs
    cur.execute("SELECT cutoff, (now() AT TIME ZONE timezone) AS local FROM report_types WHERE code = 'dsr_sales'")
    rt = cur.fetchone()
    if not rt or rt["local"].time() < rt["cutoff"]:
        return []
    day = rt["local"].date()
    by_branch: dict[str, list[str]] = {}
    for m in missing_dsrs(cur, day):
        by_branch.setdefault(m["branch"], []).append(m["dsr"])
    out = []
    for code, dsrs in by_branch.items():
        target = f"dsr_reminder:{code}:{day}"
        cur.execute("SELECT 1 FROM audit_log WHERE action = 'reminder.sent' AND target = %s", (target,))
        if cur.fetchone():
            continue
        cur.execute("SELECT u.email FROM users u JOIN branches b ON b.id = u.branch_id"
                    " WHERE b.code = %s AND u.role = 'submitter' AND u.is_active", (code,))
        to = [r["email"] for r in cur.fetchall()]
        if not to:
            continue
        names = ", ".join(dsrs)
        delivered = send_email(to, f"DSRs not reported: {day} / রিপোর্ট দেয়নি",
                               f"These DSRs of {code} have not sent today's report ({day}): {names}.\n\n"
                               f"{code}-এর এই DSR-রা আজকের ({day}) রিপোর্ট এখনো পাঠাননি: {names}।\n")
        audit.record(cur, tenant_id, None, "reminder.sent", target, {"to": to, "dsrs": dsrs, "delivered": delivered})
        out.append({"tenant_id": str(tenant_id), "branch": code, "dsrs": dsrs, "delivered": delivered})
    return out


def silent_agents() -> list[dict]:
    """Email a company's admins when one of its agents has had no successful contact for its silent_hours.
    Once per silence: the alert is keyed on the last good contact, so it fires again only after a new one."""
    sent = []
    for tenant_id in _tenant_ids():
        with tx(tenant_id) as cur:
            cur.execute("SELECT k.id, k.name, coalesce(b.code, 'all branches') AS branch, coalesce(k.last_ok_at, k.created_at) AS seen,"
                        " k.last_error FROM api_keys k LEFT JOIN branches b ON b.id = k.branch_id"
                        " WHERE k.revoked_at IS NULL"
                        " AND coalesce(k.last_ok_at, k.created_at) < now() - make_interval(hours => k.silent_hours)")
            for k in cur.fetchall():
                target = f"agent_silent:{k['id']}:{k['seen'].isoformat()}"
                cur.execute("SELECT 1 FROM audit_log WHERE action = 'connector.silent' AND target = %s", (target,))
                if cur.fetchone():
                    continue
                cur.execute("SELECT email FROM users WHERE role = 'admin' AND is_active")
                to = [r["email"] for r in cur.fetchall()]
                seen = k["seen"].astimezone(BD).strftime("%Y-%m-%d %H:%M")
                last = f"\nLast error / শেষ ত্রুটি: {k['last_error']}\n" if k["last_error"] else "\n"
                body = (f"The agent '{k['name']}' ({k['branch']}) has not sent anything successfully since {seen}. "
                        f"Check that the PC is on, the agent is scheduled and Tally is open.{last}\n"
                        f"'{k['name']}' এজেন্ট ({k['branch']}) {seen} থেকে সফলভাবে কিছু পাঠায়নি। কম্পিউটার চালু আছে কি না, "
                        f"এজেন্ট নির্ধারিত সময়ে চলছে কি না আর Tally খোলা কি না দেখুন।\n")
                delivered = send_email(to, f"Agent silent: {k['name']} / এজেন্ট চুপ", body) if to else False
                audit.record(cur, tenant_id, None, "connector.silent", target, {"to": to, "delivered": delivered})
                sent.append({"tenant_id": str(tenant_id), "key": str(k["id"]), "to": to, "delivered": delivered})
    return sent


def _tenant_ids() -> list:
    with tx() as cur:
        cur.execute("SELECT list_tenant_ids() AS id")
        return [r["id"] for r in cur.fetchall()]


def anchor_file() -> Path:
    return Path(os.environ.get("ANCHOR_FILE", Path(__file__).resolve().parents[2] / "anchors" / "audit-anchors.jsonl"))


def anchor() -> list[dict]:
    """Append each company's latest audit hash to a file outside the database. Copy that file off the server
    (or email it to the owner): then even someone with full database access cannot rewrite or cut the log unseen."""
    out = []
    for tenant_id in _tenant_ids():
        with tx(tenant_id) as cur:
            cur.execute("SELECT id, hash FROM audit_log ORDER BY id DESC LIMIT 1")
            head = cur.fetchone()
        if head:
            out.append({"tenant_id": str(tenant_id), "audit_id": head["id"], "hash": head["hash"],
                        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
    path = anchor_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.writelines(json.dumps(a) + "\n" for a in out)
    return out


def verify_anchors() -> list[dict]:
    """Every saved anchor must still exist with the same hash, and each company's chain must verify."""
    from .audit import verify_chain
    problems = []
    path = anchor_file()
    anchors = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []
    for tenant_id in _tenant_ids():
        with tx(tenant_id) as cur:
            chain = verify_chain(cur)
            if not chain["ok"]:
                problems.append({"tenant_id": str(tenant_id), "problem": "chain broken", "at_row": chain["broken_at"]})
            for a in (a for a in anchors if a["tenant_id"] == str(tenant_id)):
                cur.execute("SELECT hash FROM audit_log WHERE id = %s", (a["audit_id"],))
                row = cur.fetchone()
                if not row or row["hash"] != a["hash"]:
                    problems.append({"tenant_id": a["tenant_id"], "problem": "anchored row missing or changed",
                                     "audit_id": a["audit_id"], "anchored_at": a["at"]})
    return problems


def kpi_alerts(business_date: dt.date | None = None) -> list[dict]:
    from .kpi import check
    out = []
    for tenant_id in _tenant_ids():
        with tx(tenant_id) as cur:
            cur.execute("SELECT (now() AT TIME ZONE 'Asia/Dhaka')::date AS d")
            day = business_date or cur.fetchone()["d"]
            out += [{"tenant_id": str(tenant_id), **{k: str(v) for k, v in a.items() if k != "id"}}
                    for a in check(cur, tenant_id, day)]
    return out



def auto_reports(now: dt.datetime | None = None) -> list[dict]:
    """Build each due scheduled report once per day, then ask the approvers to review it.

    Skipped when a run for that report, template and date already exists (made by a person or earlier by this job).
    A calculation error is recorded once per day and not retried; a PDF renderer outage is retried on the next tick.
    """
    from .report_runs import GenerateIn, build_run
    from .reports import RendererUnavailable
    now = now or dt.datetime.now(BD)
    made = []
    with tx() as cur:
        cur.execute("SELECT list_tenant_ids() AS id")
        tenant_ids = [r["id"] for r in cur.fetchall()]
    for tenant_id in tenant_ids:
        with tx(tenant_id) as cur:
            cur.execute("SELECT * FROM report_schedules WHERE active AND run_at <= %s", (now.time(),))
            schedules = cur.fetchall()
        for s in schedules:
            day = now.date() - dt.timedelta(days=s["day_offset"])
            target = f"report_schedule:{s['id']}:{day}"
            try:
                with tx(tenant_id) as cur:
                    cur.execute("SELECT 1 FROM report_runs r JOIN report_types rt ON rt.id = r.report_type_id"
                                " WHERE rt.code = %s AND r.template = %s AND r.business_date = %s",
                                (s["report_type"], s["template"], day))
                    if cur.fetchone():
                        continue
                    cur.execute("SELECT 1 FROM audit_log WHERE action = 'report.auto_failed' AND target = %s", (target,))
                    if cur.fetchone():
                        continue
                    run = build_run(cur, tenant_id, None, GenerateIn(report_type=s["report_type"], business_date=day,
                                                                     template=s["template"], **s["options"]))
                    cur.execute("SELECT name FROM report_types WHERE code = %s", (s["report_type"],))
                    name = cur.fetchone()["name"]
                    cur.execute("SELECT email FROM users WHERE role IN ('approver', 'admin') AND is_active ORDER BY email")
                    to = [r["email"] for r in cur.fetchall()]
                    delivered = send_email(to, f"Ready for approval: {name} {day} / অনুমোদনের অপেক্ষায়",
                                           f"The {name} report for {day} was built automatically and is waiting for your "
                                           f"approval in the Reports tab. Nothing is sent before someone approves it.\n\n"
                                           f"{day} তারিখের {name} রিপোর্ট স্বয়ংক্রিয়ভাবে তৈরি হয়েছে; রিপোর্ট ট্যাবে "
                                           f"অনুমোদনের অপেক্ষায়। অনুমোদনের আগে কিছু পাঠানো হবে না।\n") if to else False
                    audit.record(cur, tenant_id, None, "report.auto_generated", target,
                                 {"run_id": run["id"], "notified": to, "delivered": delivered})
                    made.append({"tenant_id": str(tenant_id), "report_type": s["report_type"], "date": str(day), **run})
            except RendererUnavailable:
                continue  # the transaction rolled back; the next tick tries again
            except ValueError as e:
                with tx(tenant_id) as cur:
                    audit.record(cur, tenant_id, None, "report.auto_failed", target, {"error": str(e)[:300]})
    return made



def purge_files(now: dt.datetime | None = None) -> list[dict]:
    """Delete raw uploaded files past each company's retention period (default 90 days).

    Only finished submissions (accepted, rejected, no fields) qualify; a file is kept while any newer submission or
    any report file uses the same bytes. Parsed rows, reports and the audit log are not touched.
    """
    from .files import delete
    now = now or dt.datetime.now(BD)
    out = []
    with tx() as cur:
        cur.execute("SELECT list_tenant_ids() AS id")
        tenant_ids = [r["id"] for r in cur.fetchall()]
    for tenant_id in tenant_ids:
        with tx(tenant_id) as cur:
            cur.execute("SELECT coalesce((SELECT retention_days FROM tenant_settings), 90) AS d")
            days = cur.fetchone()["d"]
            cutoff = now - dt.timedelta(days=days)
            cur.execute("""SELECT id, sha256 FROM submissions s
                            WHERE file_purged_at IS NULL AND received_at < %(cut)s
                              AND processing IN ('accepted', 'rejected', 'unprocessed')
                              AND NOT EXISTS (SELECT 1 FROM submissions k WHERE k.sha256 = s.sha256 AND k.id <> s.id
                                               AND (k.received_at >= %(cut)s OR k.processing = 'needs_mapping'))
                              AND NOT EXISTS (SELECT 1 FROM report_runs r WHERE s.sha256 IN (r.sha256, r.pdf_sha256))
                              AND NOT EXISTS (SELECT 1 FROM layouts l WHERE l.sample_sha256 = s.sha256)
                            FOR UPDATE""", {"cut": cutoff})
            rows = cur.fetchall()
            if rows:
                cur.execute("UPDATE submissions SET file_purged_at = now() WHERE id = ANY(%s)", ([r["id"] for r in rows],))
            deleted = sum(delete(tenant_id, sha) for sha in {r["sha256"] for r in rows})
            evidence = _purge_evidence(cur, tenant_id, cutoff)
            cur.execute("DELETE FROM visits WHERE at < %s", (cutoff,))  # check-in times and places are personal data
            if not rows and not evidence:
                continue
            audit.record(cur, tenant_id, None, "retention.purged", None,
                         {"retention_days": days, "submissions": len(rows), "files_deleted": deleted,
                          "evidence_deleted": evidence, "before": cutoff.isoformat()})
            out.append({"tenant_id": str(tenant_id), "submissions": len(rows), "files_deleted": deleted + evidence})
    return out


def _purge_evidence(cur, tenant_id, cutoff) -> int:
    """Photos and voice recordings of message reports (kept as evidence, also when the draft was never sent) older
    than the retention period, unless something newer or still kept uses the same bytes. Returns files deleted.
    shortcut: rescans all old chat audit rows each night; keep a high-water mark if the audit log grows very large."""
    from .files import delete
    cur.execute("DELETE FROM whatsapp_drafts WHERE created_at < now() - interval '2 days'")  # unconfirmed and expired
    used = lambda op: ("SELECT DISTINCT jsonb_array_elements_text(details->'photos') AS sha FROM audit_log"
                       f" WHERE action IN ('chat.read', 'chat.submitted') AND details ? 'photos' AND created_at {op} %s")
    cur.execute(used("<"), (cutoff,))
    old = {r["sha"] for r in cur.fetchall() if re.fullmatch(r"[0-9a-f]{64}", r["sha"] or "")}
    if not old:
        return 0
    cur.execute(used(">="), (cutoff,))
    keep = {r["sha"] for r in cur.fetchall()}
    cur.execute("""SELECT sha256 AS sha FROM submissions WHERE file_purged_at IS NULL
                   UNION SELECT sample_sha256 FROM layouts
                   UNION SELECT sha256 FROM report_runs UNION SELECT pdf_sha256 FROM report_runs""")
    keep |= {r["sha"] for r in cur.fetchall()}
    cur.execute("SELECT draft->'photos' AS p FROM whatsapp_drafts")
    keep |= {sha for r in cur.fetchall() for sha in (r["p"] or [])}
    return sum(delete(tenant_id, sha) for sha in old - keep)


if __name__ == "__main__":
    command = sys.argv[1:]
    if command == ["remind"]:
        for item in remind():
            print(ascii(item))
    elif command == ["purge-files"]:
        for item in purge_files():
            print(ascii(item))
    elif command == ["auto-reports"]:
        for item in auto_reports():
            print(ascii(item))
    elif command == ["kpi-alerts"]:
        for item in kpi_alerts():
            print(ascii(item))
    elif command == ["anchor"]:
        print(f"{len(anchor())} anchors written to {anchor_file()}")
    elif command == ["verify-anchors"]:
        problems = verify_anchors()
        for p in problems:
            print(ascii(p))
        print("OK" if not problems else f"{len(problems)} problem(s)")
        sys.exit(1 if problems else 0)
    else:
        raise SystemExit(__doc__)

