"""Append-only audit log. Hashes are computed by the database trigger; the app role cannot update or delete."""
import json


def record(cur, tenant_id, actor_id, action: str, target: str | None = None, details: dict | None = None):
    cur.execute(
        "INSERT INTO audit_log (tenant_id, actor_id, action, target, details, prev_hash, hash)"
        " VALUES (%s, %s, %s, %s, %s, '', '')",
        (tenant_id, actor_id, action, target, json.dumps(details or {})),
    )


def verify_chain(cur) -> dict:
    """Recompute every hash for the current tenant. Returns the first broken row, if any."""
    cur.execute("SELECT id, prev_hash, hash, audit_row_hash(a) AS calc FROM audit_log a ORDER BY id")
    prev = "genesis"
    rows = cur.fetchall()
    for row in rows:
        if row["prev_hash"] != prev or row["hash"] != row["calc"]:
            return {"ok": False, "rows": len(rows), "broken_at": row["id"]}
        prev = row["hash"]
    return {"ok": True, "rows": len(rows), "broken_at": None}
