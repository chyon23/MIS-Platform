"""Local demo data for trying the portal UI. Never run against a real customer database.
Usage (from backend/):  python -m app.seed_demo
Demo logins (password for all: DEMO_PASSWORD, default below):
    admin@demo.local (admin, asks to set up two-step sign-in on first login)
    mis@demo.local   (MIS officer)
    d01@demo.local   (submitter for branch D01)
    appr@demo.local  (approver, asks to set up two-step sign-in on first login)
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
                    " (%s, 'mis@demo.local', %s, 'mis_officer', NULL), (%s, 'd01@demo.local', %s, 'submitter', %s),"
                    " (%s, 'appr@demo.local', %s, 'approver', NULL)",
                    (tenant_id, hash_password(PASSWORD), tenant_id, hash_password(PASSWORD), ids["D01"],
                     tenant_id, hash_password(PASSWORD)))
        # This month's targets, and saved formats for the three branches that send files.
        for code, amount in (("D01", 900000), ("D02", 1200000), ("D03", 750000), ("D05", 600000)):
            cur.execute("INSERT INTO targets (tenant_id, branch_id, month, amount)"
                        " VALUES (%s, %s, date_trunc('month', now() AT TIME ZONE 'Asia/Dhaka')::date, %s)",
                        (tenant_id, ids[code], amount))
        for code, sheet, header_row, cols in (
                ("D02", "Sales", 3, {"sku": "Item Code", "qty": "Qty", "amount": "Amount"}),
                ("D03", None, 1, {"sku": "Code", "qty": "পরিমাণ", "amount": "টাকা"}),
                ("D05", "Sales", 3, {"sku": "SKU", "qty": "Units", "amount": "Sales (Tk)"})):
            cur.execute("INSERT INTO mappings (tenant_id, branch_id, report_type_id, version, sheet, header_row, columns)"
                        " VALUES (%s, %s, %s, 1, %s, %s, %s)",
                        (tenant_id, ids[code], rt["daily_sales"], sheet, header_row, json.dumps(cols)))
        # Today's daily_sales: three branches sent files, each in its own layout; D01 and D04 are missing.
        # D02 and D03 are accepted; D05 has a negative quantity, so it is rejected.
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

        # Two weeks of earlier daily sales, so KPI signals have a history: D02 around today's level,
        # D03 usually much higher than today (today shows as unusually low).
        for days_ago in range(1, 15):
            wobble = (days_ago * 37) % 90 - 45
            for code, kind, data in (
                    ("D02", "xlsx", demo_xlsx(["Item Code", "Qty", "Amount"], [["A100", 3, 450 + wobble], ["B200", 1, 1200]])),
                    ("D03", "csv", f"Code,পরিমাণ,টাকা\nA100,5,{1100 + wobble}\nC300,9,1300\n".encode())):
                digest = store(tenant_id, data)
                cur.execute("INSERT INTO submissions (tenant_id, branch_id, report_type_id, business_date, original_name,"
                            " file_kind, sha256, size_bytes, channel, received_at)"
                            " VALUES (%s, %s, %s, (now() AT TIME ZONE 'Asia/Dhaka')::date - %s, %s, %s, %s, %s, 'web',"
                            " now() - make_interval(days => %s)) RETURNING id",
                            (tenant_id, ids[code], rt["daily_sales"], days_ago, f"{code}_sales.{kind}", kind, digest,
                             len(data), days_ago))
                process(cur, tenant_id, cur.fetchone()["id"], notify=False)

        # Stock: SKU master with prices and reorder levels, and closing stock for yesterday and today.
        cur.executemany("INSERT INTO skus (tenant_id, code, code_norm, name, category, unit_price, reorder_level)"
                        " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        [(tenant_id, c, c, n, cat, p, r) for c, n, cat, p, r in (
                            ("A100", "Miniket rice 5kg", "Rice", 450, 20), ("B200", "Soybean oil 1L", "Oil", 190, 10),
                            ("C300", "Red lentils 1kg", "Lentils", 130, 15))])
        cur.execute("UPDATE report_types SET fields = %s, key_fields = '{sku}' WHERE code = 'stock'",
                    (json.dumps([{"name": "sku", "label": "SKU", "type": "text", "required": True, "lookup": "sku"},
                                 {"name": "qty", "label": "Closing qty", "type": "number", "required": True}]),))
        for code in ("D01", "D02", "D03"):
            cur.execute("INSERT INTO mappings (tenant_id, branch_id, report_type_id, version, sheet, header_row, columns)"
                        " VALUES (%s, %s, %s, 1, NULL, 1, %s)",
                        (tenant_id, ids[code], rt["stock"], json.dumps({"sku": "SKU", "qty": "Closing qty"})))
        stock_files = [
            ("D01", 1, "SKU,Closing qty\nA100,60\nB200,25\nC300,40\n"),
            ("D01", 0, "SKU,Closing qty\nA100,48\nB200,8\nC300,31\n"),     # B200 below its reorder level
            ("D02", 1, "SKU,Closing qty\nA100,30\nB200,14\nC300,12\n"),
            ("D02", 0, "SKU,Closing qty\nA100,22\nB200,0\nC300,-3\n"),     # out of stock, and a negative to check
            ("D03", 0, "SKU,Closing qty\nA100,75\nB200,40\nC300,18\n"),
        ]
        for code, days_ago, text in stock_files:
            data = text.encode()
            digest = store(tenant_id, data)
            cur.execute("INSERT INTO submissions (tenant_id, branch_id, report_type_id, business_date, original_name,"
                        " file_kind, sha256, size_bytes, channel, received_at)"
                        " VALUES (%s, %s, %s, (now() AT TIME ZONE 'Asia/Dhaka')::date - %s, %s, 'csv', %s, %s, 'web',"
                        " now() - make_interval(days => %s)) RETURNING id",
                        (tenant_id, ids[code], rt["stock"], days_ago, f"{code}_stock.csv", digest, len(data), days_ago))
            process(cur, tenant_id, cur.fetchone()["id"], notify=False)

        # Reconciliation: head office uploads one bank-deposit export; compare it with branch sales.
        cur.execute("INSERT INTO branches (tenant_id, code, name) VALUES (%s, 'HQ', 'Head office') RETURNING id",
                    (tenant_id,))
        hq = cur.fetchone()["id"]
        stores = [ids[c] for c, _ in BRANCHES]
        cur.execute("UPDATE report_types SET expected_branches = %s::uuid[] WHERE code IN ('daily_sales', 'stock')", (stores,))
        cur.execute("INSERT INTO report_types (tenant_id, code, name, cutoff, fields, expected_branches)"
                    " VALUES (%s, 'bank', 'Bank deposits', '18:00', %s, %s::uuid[]) RETURNING id",
                    (tenant_id, json.dumps([{"name": "branch", "label": "Branch", "type": "text", "required": True},
                                            {"name": "ref", "label": "Reference", "type": "text"},
                                            {"name": "amount", "label": "Amount", "type": "number", "required": True}]),
                     [hq]))
        bank_rt = cur.fetchone()["id"]
        cur.execute("INSERT INTO mappings (tenant_id, branch_id, report_type_id, version, sheet, header_row, columns)"
                    " VALUES (%s, %s, %s, 1, NULL, 1, %s)",
                    (tenant_id, hq, bank_rt, json.dumps({"branch": "Branch", "ref": "Reference", "amount": "Amount"})))
        data = b"Branch,Reference,Amount\nD02,DEP-1021,1650\nD03,DEP-1022,1000\nD03,DEP-1023,500\nD05,DEP-1024,1200\n"
        digest = store(tenant_id, data)
        cur.execute("INSERT INTO submissions (tenant_id, branch_id, report_type_id, business_date, original_name,"
                    " file_kind, sha256, size_bytes, channel) VALUES (%s, %s, %s, (now() AT TIME ZONE 'Asia/Dhaka')::date,"
                    " 'bank_export.csv', 'csv', %s, %s, 'web') RETURNING id", (tenant_id, hq, bank_rt, digest, len(data)))
        process(cur, tenant_id, cur.fetchone()["id"], notify=False)
        cur.execute("INSERT INTO recon_defs (tenant_id, code, name, left_side, right_side, tolerance_abs)"
                    " VALUES (%s, 'sales_vs_bank', 'Branch sales vs bank deposits', %s, %s, 1)",
                    (tenant_id, json.dumps({"report_type": "daily_sales", "amount_field": "amount", "branch_field": None,
                                            "label": "Branch sales"}),
                     json.dumps({"report_type": "bank", "amount_field": "amount", "branch_field": "branch",
                                 "label": "Bank deposits"})))

        # KPIs with two thresholds: a per-branch floor on daily sales, and a company-wide target check.
        for code, name, field, agg, unit in (("daily_sales", "Daily sales", "amount", "sum", "Tk"),
                                             ("avg_line", "Average line value", "amount", "avg", "Tk"),
                                             ("target_ach", "MTD target achievement", "amount", "achievement", "%")):
            cur.execute("INSERT INTO kpis (tenant_id, code, version, name, report_type, field, agg, unit)"
                        " VALUES (%s, %s, 1, %s, 'daily_sales', %s, %s, %s)", (tenant_id, code, name, field, agg, unit))
        cur.execute("INSERT INTO kpi_thresholds (tenant_id, kpi_code, op, value, scope, severity, notify) VALUES"
                    " (%s, 'daily_sales', '<', 1600, 'branch', 'warn', '{ops@demo.local}'),"
                    " (%s, 'target_ach', '<', 50, 'total', 'critical', '{ceo@demo.local}')", (tenant_id, tenant_id))
    print(f"Demo tenant created. Logins: admin@demo.local, mis@demo.local, d01@demo.local / {PASSWORD}")


if __name__ == "__main__":
    print(f"Started {dt.datetime.now():%H:%M}")
    seed(os.environ["OWNER_DATABASE_URL"])
