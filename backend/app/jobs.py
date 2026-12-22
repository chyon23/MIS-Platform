"""Scheduled jobs. Run from backend/:
    python -m app.jobs remind          every 15 min: email branches that missed the cut-off
    python -m app.jobs anchor          daily: write each company's audit-log head to ANCHOR_FILE
    python -m app.jobs verify-anchors  any time: check the database still matches every saved anchor
    python -m app.jobs kpi-alerts      after the day's cut-offs (and again later): email new KPI threshold breaches
shortcut: run by Windows Task Scheduler / cron; move to a job queue (procrastinate) when there are more jobs.
"""
import datetime as dt
import json
import os
import sys
from pathlib import Path

from . import audit
from .db import tx
from .notify import send_email
from .portal import status_rows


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


if __name__ == "__main__":
    command = sys.argv[1:]
    if command == ["remind"]:
        for item in remind():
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
