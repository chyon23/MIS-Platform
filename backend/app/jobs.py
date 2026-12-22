"""Scheduled jobs. Run from backend/:  python -m app.jobs remind
shortcut: run by Windows Task Scheduler / cron every 15 min; move to a job queue (procrastinate) with report distribution.
"""
import sys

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


if __name__ == "__main__":
    if sys.argv[1:] == ["remind"]:
        for item in remind():
            print(ascii(item))
    else:
        raise SystemExit(__doc__)
