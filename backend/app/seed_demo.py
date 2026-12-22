"""Local demo data for trying the portal UI. Never run against a real customer database.
Usage (from backend/):  python -m app.seed_demo
Demo logins (password for all: DEMO_PASSWORD, default below):
    admin@demo.local (admin, asks to set up two-step sign-in on first login)
    mis@demo.local   (MIS officer)
    d01@demo.local   (submitter for branch D01)
"""
import datetime as dt
import os

import psycopg2
import psycopg2.extras

from . import db  # noqa: F401  (loads .env)
from .bootstrap import create_tenant
from .files import store
from .security import hash_password

PASSWORD = os.environ.get("DEMO_PASSWORD", "demo-pass-123")
BRANCHES = [("D01", "Dhanmondi"), ("D02", "Gulshan"), ("D03", "Mirpur"), ("D04", "Uttara"), ("D05", "Chattogram GEC")]


def seed(owner_url: str) -> None:
    with psycopg2.connect(owner_url) as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT 1 FROM users WHERE email = 'admin@demo.local'")
        if cur.fetchone():
            print("Demo data already exists.")
            return
    tenant_id, _ = create_tenant(owner_url, "Demo Retail", "admin@demo.local", PASSWORD)
    with psycopg2.connect(owner_url) as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant_id,))
        ids = {}
        for code, name in BRANCHES:
            cur.execute("INSERT INTO branches (tenant_id, code, name) VALUES (%s, %s, %s) RETURNING id",
                        (tenant_id, code, name))
            ids[code] = cur.fetchone()["id"]
        cur.execute("INSERT INTO report_types (tenant_id, code, name, cutoff) VALUES"
                    " (%s, 'daily_sales', 'Daily sales', '10:00'), (%s, 'stock', 'Closing stock', '23:00')"
                    " RETURNING id, code", (tenant_id, tenant_id))
        rt = {r["code"]: r["id"] for r in cur.fetchall()}
        cur.execute("INSERT INTO users (tenant_id, email, password_hash, role, branch_id) VALUES"
                    " (%s, 'mis@demo.local', %s, 'mis_officer', NULL), (%s, 'd01@demo.local', %s, 'submitter', %s)",
                    (tenant_id, hash_password(PASSWORD), tenant_id, hash_password(PASSWORD), ids["D01"]))
        # Two on-time and one late daily_sales file for today (Dhaka time); D01, D04, D05 stay missing.
        data = b"sku,qty,amount\nA100,3,450\nB200,1,1200\n"
        digest = store(tenant_id, data)
        for code, hhmm in (("D02", "09:20"), ("D03", "11:05"), ("D05", "09:55")):
            cur.execute("INSERT INTO submissions (tenant_id, branch_id, report_type_id, business_date, original_name,"
                        " file_kind, sha256, size_bytes, channel, received_at)"
                        " VALUES (%s, %s, %s, (now() AT TIME ZONE 'Asia/Dhaka')::date, %s, 'csv', %s, %s, 'web',"
                        " ((now() AT TIME ZONE 'Asia/Dhaka')::date + %s::time) AT TIME ZONE 'Asia/Dhaka')",
                        (tenant_id, ids[code], rt["daily_sales"], f"{code}_sales.csv", digest, len(data), hhmm))
    print(f"Demo tenant created. Logins: admin@demo.local, mis@demo.local, d01@demo.local / {PASSWORD}")


if __name__ == "__main__":
    print(f"Started {dt.datetime.now():%H:%M}")
    seed(os.environ["OWNER_DATABASE_URL"])
