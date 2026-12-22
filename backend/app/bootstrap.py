"""Owner-only setup. Usage (from backend/):
    python -m app.bootstrap init
    python -m app.bootstrap create-tenant "Company Name" admin@example.com
The admin password is read from a prompt (or BOOTSTRAP_PASSWORD for scripts).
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
    else:
        raise SystemExit(__doc__)
