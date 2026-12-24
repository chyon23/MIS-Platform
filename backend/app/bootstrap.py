"""Owner-only setup. Usage (from backend/):
    python -m app.bootstrap init
    python -m app.bootstrap create-tenant "Company Name" admin@example.com
    python -m app.bootstrap list-tenants
    python -m app.bootstrap export-tenant <company id> <out.zip>
    python -m app.bootstrap delete-tenant <company id>
The admin password is read from a prompt (or BOOTSTRAP_PASSWORD for scripts). delete-tenant asks for the exact company
name (or DELETE_CONFIRM for scripts), removes every row and file of that company, and appends a receipt (id, time,
row counts; no company data) to the anchor file.
"""
import getpass
import os
import sys
from pathlib import Path

import psycopg2

from . import db  # noqa: F401  (loads .env)
from .security import hash_password

SCHEMA = Path(__file__).resolve().parents[1] / "schema.sql"


def init(owner_url: str) -> None:
    with psycopg2.connect(owner_url) as conn, conn.cursor() as cur:
        cur.execute(SCHEMA.read_text(encoding="utf-8"))
        cur.execute("ALTER ROLE mis_app PASSWORD %s", (os.environ["MIS_APP_PASSWORD"],))


def create_tenant(owner_url: str, name: str, email: str, password: str) -> tuple[str, str]:
    if len(password) < 10:
        raise SystemExit("Password must be at least 10 characters")
    with psycopg2.connect(owner_url) as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO tenants (name) VALUES (%s) RETURNING id", (name,))
        tenant_id = cur.fetchone()[0]
        cur.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),))
        cur.execute("INSERT INTO users (tenant_id, email, password_hash, role) VALUES (%s, %s, %s, 'admin')"
                    " RETURNING id", (tenant_id, email.lower(), hash_password(password)))
        user_id = cur.fetchone()[0]
        cur.execute("INSERT INTO audit_log (tenant_id, actor_id, action, target, prev_hash, hash)"
                    " VALUES (%s, NULL, 'tenant.created', %s, '', '')", (tenant_id, f"user:{user_id}"))
    return str(tenant_id), str(user_id)


if __name__ == "__main__":
    owner = os.environ["OWNER_DATABASE_URL"]
    if sys.argv[1:2] == ["init"]:
        init(owner)
        print("Schema applied.")
    elif sys.argv[1:2] == ["create-tenant"] and len(sys.argv) == 4:
        pw = os.environ.get("BOOTSTRAP_PASSWORD") or getpass.getpass("Admin password: ")
        print("Tenant %s, admin %s" % create_tenant(owner, sys.argv[2], sys.argv[3], pw))
    elif sys.argv[1:2] == ["list-tenants"]:
        with psycopg2.connect(owner) as conn, conn.cursor() as cur:
            cur.execute("SELECT id, name, created_at::date FROM tenants ORDER BY created_at")
            for row in cur.fetchall():
                print(*row, sep="  ")
    elif sys.argv[1:2] == ["export-tenant"] and len(sys.argv) == 4:
        from .tenant_data import export_zip
        print(export_zip(sys.argv[2], sys.argv[3]))
    elif sys.argv[1:2] == ["delete-tenant"] and len(sys.argv) == 3:
        import datetime as dt
        import json
        from .jobs import anchor_file
        from .tenant_data import delete_tenant
        tenant_id = sys.argv[2]
        with psycopg2.connect(owner) as conn, conn.cursor() as cur:
            cur.execute("SELECT name FROM tenants WHERE id = %s", (tenant_id,))
            row = cur.fetchone()
        if not row:
            raise SystemExit("No company with that id (see list-tenants)")
        print(f"This permanently deletes every record and file of '{row[0]}'. Export it first (export-tenant).")
        typed = os.environ.get("DELETE_CONFIRM") or input("Type the company name exactly to confirm: ")
        if typed != row[0]:
            raise SystemExit("Name did not match; nothing deleted.")
        counts = delete_tenant(owner, tenant_id)
        receipt = {"tenant_id": tenant_id, "deleted_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                   "deleted": counts}
        path = anchor_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(receipt) + "\n")
        print("Deleted:", counts)
    else:
        raise SystemExit(__doc__)
