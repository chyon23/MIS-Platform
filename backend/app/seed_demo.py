"""Local demo data for trying the portal UI. Never run against a real customer database.
Usage (from backend/):  python -m app.seed_demo
Demo logins (password for all: DEMO_PASSWORD, default below):
    admin@demo.local (admin, asks to set up two-step sign-in on first login)
    mis@demo.local   (MIS officer)
    d01@demo.local   (submitter for branch D01)
"""
import datetime as dt
import io
import json
import os

import psycopg2
import psycopg2.extras
import xlsxwriter

from . import db  # noqa: F401  (loads .env)
from .bootstrap import create_tenant
from .files import store
from .process import process
from .security import hash_password

PASSWORD = os.environ.get("DEMO_PASSWORD", "demo-pass-123")
FIELDS = [{"name": "sku", "label": "Item Code", "type": "text", "required": True},
          {"name": "qty", "label": "Qty", "type": "integer", "min": 0},
          {"name": "amount", "label": "Amount", "type": "number", "required": True, "min": 0}]


def demo_xlsx(header: list, rows: list) -> bytes:
    """A typical branch file: cover sheet, title row, then the table and a total line."""
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    wb.add_worksheet("Cover").write(0, 0, "Prepared by branch")
    ws = wb.add_worksheet("Sales")
    ws.write(0, 0, "Daily sales report")
    ws.write_row(2, 0, header)
    for i, row in enumerate(rows, start=3):
        ws.write_row(i, 0, row)
    ws.write_row(3 + len(rows), 0, ["Total", sum(r[1] for r in rows), sum(r[2] for r in rows)])
    wb.close()
    return buf.getvalue()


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
        cur.execute("UPDATE report_types SET fields = %s, key_fields = '{sku}' WHERE code = 'daily_sales'",
                    (json.dumps(FIELDS),))
        cur.execute("INSERT INTO users (tenant_id, email, password_hash, role, branch_id) VALUES"
                    " (%s, 'mis@demo.local', %s, 'mis_officer', NULL), (%s, 'd01@demo.local', %s, 'submitter', %s)",
                    (tenant_id, hash_password(PASSWORD), tenant_id, hash_password(PASSWORD), ids["D01"]))
        # Today's daily_sales: three branches sent files, each in its own layout; D01 and D04 are missing.
        # No mappings exist yet, so all three wait for MIS to set up the format.
        files = {
            "D02": ("09:20", "xlsx", demo_xlsx(["Item Code", "Qty", "Amount"], [["A100", 3, 450], ["B200", 1, 1200]])),
            "D03": ("11:05", "csv", "Code,পরিমাণ,টাকা\nA100,২,৩০০\nC300,1,\"1,250\"\n".encode()),
            "D05": ("09:55", "xlsx", demo_xlsx(["SKU", "Units", "Sales (Tk)"], [["A100", 5, 750], ["B200", -2, 900]])),
        }
        for code, (hhmm, kind, data) in files.items():
            digest = store(tenant_id, data)
            cur.execute("INSERT INTO submissions (tenant_id, branch_id, report_type_id, business_date, original_name,"
                        " file_kind, sha256, size_bytes, channel, received_at)"
                        " VALUES (%s, %s, %s, (now() AT TIME ZONE 'Asia/Dhaka')::date, %s, %s, %s, %s, 'web',"
                        " ((now() AT TIME ZONE 'Asia/Dhaka')::date + %s::time) AT TIME ZONE 'Asia/Dhaka') RETURNING id",
                        (tenant_id, ids[code], rt["daily_sales"], f"{code}_sales.{kind}", kind, digest, len(data), hhmm))
            process(cur, tenant_id, cur.fetchone()["id"], notify=False)
    print(f"Demo tenant created. Logins: admin@demo.local, mis@demo.local, d01@demo.local / {PASSWORD}")


if __name__ == "__main__":
    print(f"Started {dt.datetime.now():%H:%M}")
    seed(os.environ["OWNER_DATABASE_URL"])
