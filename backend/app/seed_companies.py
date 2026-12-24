"""Three fictional demo companies with about two months of history, built through the real pipeline.

Every file is stored, mapped, validated and audited exactly like a real upload (some are late, rejected,
resubmitted or missing); KPIs, alerts, reconciliations and reports are made by the same functions the API uses.
The companies, people and numbers are invented. Never run this against a real customer database.

Usage (from backend/):  python -m app.seed_companies          (skips a company that already exists)
Logins: see the summary printed at the end; password for all is DEMO_PASSWORD (default demo-pass-123).
Admins and approvers set up two-step sign-in with their own authenticator app on first login.
"""
import datetime as dt
import io
import json
import os
import random
from decimal import Decimal

import xlsxwriter

from . import audit, db, kpi, notify
from .bootstrap import create_tenant
from .db import tx
from .deps import User
from .files import store
from .process import process
from .security import hash_password

PASSWORD = os.environ.get("DEMO_PASSWORD", "demo-pass-123")
BD = dt.timezone(dt.timedelta(hours=6))
TODAY = dt.datetime.now(BD).date()
DAYS = 60
BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


# ---------- helpers ----------

def xlsx(title: str, header: list, rows: list, total_cols: list[int] | None = None) -> bytes:
    """A typical branch workbook: a cover sheet, a title row, the table, and a total line."""
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    wb.add_worksheet("Cover").write(0, 0, "Prepared by branch accounts")
    ws = wb.add_worksheet("Data")
    ws.write(0, 0, title)
    ws.write_row(2, 0, header)
    for i, row in enumerate(rows, start=3):
        ws.write_row(i, 0, row)
    if total_cols:
        ws.write(3 + len(rows), 0, "Total")
        for c in total_cols:
            ws.write(3 + len(rows), c, sum(r[c] for r in rows if isinstance(r[c], (int, float))))
    wb.close()
    return buf.getvalue()


def csv_text(header: list, rows: list, bangla_digits: bool = False) -> bytes:
    def cell(v):
        s = f"{v:,}" if isinstance(v, int) and abs(v) >= 1000 and not bangla_digits else str(v)
        s = s.translate(BN) if bangla_digits else s
        return f'"{s}"' if "," in s else s
    return ("\n".join([",".join(header)] + [",".join(cell(v) for v in r) for r in rows]) + "\n").encode()


class Company:
    def __init__(self, name: str, domain: str, admin: str):
        self.name, self.domain = name, domain
        self.tenant_id, _ = create_tenant(os.environ["OWNER_DATABASE_URL"], name, f"{admin}@{domain}", PASSWORD)
        with tx(self.tenant_id) as cur:
            cur.execute("SELECT id FROM users WHERE email = %s", (f"{admin}@{domain}",))
            self.admin_id = str(cur.fetchone()["id"])
        self.branches: dict[str, str] = {}
        self.users: dict[str, str] = {}
        self.rt: dict[str, str] = {}
        self.files = 0

    def user(self, local: str, role: str, branch: str | None = None, scope: list[str] | None = None) -> str:
        with tx(self.tenant_id) as cur:
            cur.execute("INSERT INTO users (tenant_id, email, password_hash, role, branch_id, branch_scope)"
                        " VALUES (%s, %s, %s, %s, %s, %s::uuid[]) RETURNING id",
                        (self.tenant_id, f"{local}@{self.domain}", hash_password(PASSWORD), role,
                         self.branches.get(branch) if branch else None,
                         [self.branches[b] for b in scope] if scope else None))
            uid = str(cur.fetchone()["id"])
            audit.record(cur, self.tenant_id, self.admin_id, "user.created", f"user:{uid}", {"role": role, "by": "demo seed"})
        self.users[local] = uid
        return uid

    def as_user(self, local: str, role: str) -> User:
        return User(id=self.users.get(local, self.admin_id), tenant_id=str(self.tenant_id), email=f"{local}@{self.domain}",
                    role=role, mfa=True)

    def add_branches(self, items: list[tuple[str, str]]) -> None:
        with tx(self.tenant_id) as cur:
            for code, name in items:
                cur.execute("INSERT INTO branches (tenant_id, code, name) VALUES (%s, %s, %s) RETURNING id",
                            (self.tenant_id, code, name))
                self.branches[code] = str(cur.fetchone()["id"])
            audit.record(cur, self.tenant_id, self.admin_id, "setup.branches_imported", None,
                         {"created": [c for c, _ in items], "by": "demo seed"})

    def report_type(self, code, name, cutoff, fields, key_fields=(), rules=(), expected=None) -> None:
        with tx(self.tenant_id) as cur:
            cur.execute("INSERT INTO report_types (tenant_id, code, name, cutoff, fields, key_fields, rules, expected_branches)"
                        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s::uuid[]) RETURNING id",
                        (self.tenant_id, code, name, cutoff, json.dumps(fields), list(key_fields), json.dumps(list(rules)),
                         [self.branches[b] for b in expected] if expected else None))
            self.rt[code] = str(cur.fetchone()["id"])

    def mapping(self, branch: str, report_type: str, columns: dict, header_row: int = 1, sheet: str | None = None) -> None:
        with tx(self.tenant_id) as cur:
            cur.execute("INSERT INTO mappings (tenant_id, branch_id, report_type_id, version, sheet, header_row, columns,"
                        " created_by) VALUES (%s, %s, %s, 1, %s, %s, %s, %s)",
                        (self.tenant_id, self.branches[branch], self.rt[report_type], sheet, header_row,
                         json.dumps(columns), self.users.get("mis")))

    def submit(self, branch: str, report_type: str, day: dt.date, at: dt.time, name: str, kind: str, data: bytes) -> str:
        """Store the file and run it through mapping and validation, as if the branch had uploaded it then."""
        received = dt.datetime.combine(day, at, BD)
        if received > dt.datetime.now(BD):
            return "future"
        with tx(self.tenant_id) as cur:
            digest = store(self.tenant_id, data)
            cur.execute("INSERT INTO submissions (tenant_id, branch_id, report_type_id, business_date, original_name,"
                        " file_kind, sha256, size_bytes, channel, submitted_by, received_at)"
                        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'web', %s, %s) RETURNING id",
                        (self.tenant_id, self.branches[branch], self.rt[report_type], day, name, kind, digest, len(data),
                         self.users.get(branch.lower()), received))
            sid = cur.fetchone()["id"]
            audit.record(cur, self.tenant_id, self.users.get(branch.lower()), "submission.received", f"submission:{sid}",
                         {"branch": branch, "report_type": report_type, "date": str(day), "by": "demo seed"})
            outcome = process(cur, self.tenant_id, sid, notify=False)["processing"]
        self.files += 1
        return outcome

    def kpis(self, items: list[tuple], thresholds: list[tuple]) -> None:
        with tx(self.tenant_id) as cur:
            for code, name, rt, field, agg, unit, *den in items:
                cur.execute("INSERT INTO kpis (tenant_id, code, version, name, report_type, field, agg, unit, denominator,"
                            " created_by) SELECT %s, %s, 1, %s, %s, %s, %s, %s, %s, %s"
                            " WHERE NOT EXISTS (SELECT 1 FROM kpis WHERE code = %s)",
                            (self.tenant_id, code, name, rt, field, agg, unit, den[0] if den else None,
                             self.users.get("mis"), code))
            for code, op, value, scope, severity in thresholds:
                cur.execute("INSERT INTO kpi_thresholds (tenant_id, kpi_code, op, value, scope, severity, notify)"
                            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                            (self.tenant_id, code, op, value, scope, severity, [f"ops@{self.domain}"]))

    def check_kpis(self, days: int = 21) -> None:
        for n in range(days, -1, -1):
            with tx(self.tenant_id) as cur:
                kpi.check(cur, self.tenant_id, TODAY - dt.timedelta(n))

    def reports(self, report_type: str, template: str, days: range, field: str = "amount") -> None:
        """Build, approve and send the report for each past day, as the MIS officer and the approver would."""
        from .report_runs import GenerateIn, build_run
        from .reports import RendererUnavailable
        for n in days:
            day = TODAY - dt.timedelta(n)
            body = GenerateIn(report_type=report_type, business_date=day, template=template, amount_field=field)
            with tx(self.tenant_id, self.users["mis"]) as cur:
                try:
                    run = build_run(cur, self.tenant_id, self.users["mis"], body)
                except RendererUnavailable:
                    os.environ.pop("PDF_RENDERER_URL", None)  # PDF is optional; the Excel file is still made
                    run = build_run(cur, self.tenant_id, self.users["mis"], body)
                if n == 0:
                    continue  # today's stays waiting for approval
                cur.execute("UPDATE report_runs SET status = 'approved', decided_by = %s, decided_at = %s WHERE id = %s",
                            (self.users["approver"], dt.datetime.combine(day, dt.time(11, 40), BD), run["id"]))
                audit.record(cur, self.tenant_id, self.users["approver"], "report.approved", f"report_run:{run['id']}",
                             {"sha256": run["sha256"], "by": "demo seed"})
                if n >= 2:
                    to = [f"md@{self.domain}", f"gm.operations@{self.domain}"]
                    cur.execute("UPDATE report_runs SET status = 'distributed', distributed_at = %s, recipients = %s"
                                " WHERE id = %s", (dt.datetime.combine(day, dt.time(11, 45), BD), to, run["id"]))
                    audit.record(cur, self.tenant_id, self.users["mis"], "report.distributed", f"report_run:{run['id']}",
                                 {"to": to, "delivered": False, "by": "demo seed"})

    def recipients(self, report_type: str) -> None:
        with tx(self.tenant_id) as cur:
            for email in (f"md@{self.domain}", f"gm.operations@{self.domain}"):
                cur.execute("INSERT INTO report_recipients (tenant_id, report_type_id, email) VALUES (%s, %s, %s)",
                            (self.tenant_id, self.rt[report_type], email))

    def schedule(self, report_type: str, template: str, at: str) -> None:
        with tx(self.tenant_id) as cur:
            cur.execute("INSERT INTO report_schedules (tenant_id, report_type, template, run_at, created_by)"
                        " VALUES (%s, %s, %s, %s, %s)", (self.tenant_id, report_type, template, at, self.users["mis"]))

    def targets(self, monthly: dict[str, int]) -> None:
        with tx(self.tenant_id) as cur:
            first = TODAY.replace(day=1)
            prev = (first - dt.timedelta(days=1)).replace(day=1)
            for code, amount in monthly.items():
                for month, factor in ((prev, 0.97), (first, 1.0)):
                    cur.execute("INSERT INTO targets (tenant_id, branch_id, month, amount) VALUES (%s, %s, %s, %s)",
                                (self.tenant_id, self.branches[code], month, round(amount * factor, -3)))


def exists(domain: str) -> bool:
    with tx() as cur:
        cur.execute("SELECT 1 FROM auth_lookup(%s)", (f"admin@{domain}",))
        return cur.fetchone() is not None


# ---------- 1. supershop chain: daily sales, stock, bank deposits ----------

SKUS = [("A100", "Miniket rice 5 kg", "Rice", 450, 20), ("A110", "Chinigura rice 1 kg", "Rice", 160, 15),
        ("B200", "Soybean oil 1 L", "Oil", 190, 25), ("B210", "Soybean oil 5 L", "Oil", 920, 10),
        ("B220", "Mustard oil 500 ml", "Oil", 170, 10), ("C300", "Red lentils 1 kg", "Lentils", 130, 20),
        ("C310", "Mung dal 1 kg", "Lentils", 160, 10), ("D400", "Sugar 1 kg", "Grocery", 135, 30),
        ("D410", "Salt 1 kg", "Grocery", 42, 30), ("D420", "Atta 2 kg", "Grocery", 120, 20),
        ("E500", "Tea 400 g", "Beverage", 220, 15), ("E510", "Instant coffee 50 g", "Beverage", 310, 8),
        ("F600", "Powder milk 500 g", "Dairy", 450, 12), ("F610", "UHT milk 1 L", "Dairy", 110, 25),
        ("G700", "Eggs (12)", "Fresh", 155, 30), ("G710", "Potato 1 kg", "Fresh", 45, 40),
        ("G720", "Onion 1 kg", "Fresh", 95, 40), ("H800", "Detergent 1 kg", "Household", 210, 15),
        ("H810", "Dish soap 500 ml", "Household", 120, 15), ("H820", "Toilet tissue (4)", "Household", 140, 20),
        ("J900", "Biscuits 300 g", "Snacks", 90, 25), ("J910", "Noodles (8)", "Snacks", 180, 20),
        ("K100", "Toothpaste 150 g", "Personal care", 130, 15), ("K110", "Soap bar (3)", "Personal care", 150, 15)]
STORES = [("D01", "Dhanmondi", 1.3), ("D02", "Gulshan", 1.6), ("D03", "Mirpur", 1.0), ("D04", "Uttara", 1.2),
          ("D05", "Banani", 1.1), ("D06", "Mohammadpur", 0.8), ("C01", "Chattogram GEC", 1.1), ("S01", "Sylhet Zindabazar", 0.7)]
LAYOUTS = {  # each branch sends its own layout: (kind, header, mapping header row, sheet)
    "excel_title": ("xlsx", ["Item Code", "Qty", "Amount"], 3, "Data"),
    "bangla_csv": ("csv", ["কোড", "পরিমাণ", "টাকা"], 1, None),
    "units_excel": ("xlsx", ["SKU", "Units", "Sales (Tk)"], 3, "Data"),
    "pos_csv": ("csv", ["Product", "Quantity", "Net Sales"], 1, None),
}
STORE_LAYOUT = {"D01": "excel_title", "D02": "units_excel", "D03": "bangla_csv", "D04": "pos_csv", "D05": "excel_title",
                "D06": "bangla_csv", "C01": "units_excel", "S01": "pos_csv"}


def supershop() -> Company | None:
    domain = "shapla-demo.local"
    if exists(domain):
        print(f"{domain}: already there, skipped")
        return None
    rnd = random.Random(101)
    co = Company("Shapla Supershop Ltd (Demo)", domain, "admin")
    co.add_branches([(c, n) for c, n, _ in STORES] + [("HQ", "Head office accounts")])
    stores = [c for c, _, _ in STORES]
    co.user("mis", "mis_officer")
    co.user("approver", "approver")
    co.user("md", "viewer")
    co.user("area.dhaka", "viewer", scope=["D01", "D02", "D03", "D04", "D05", "D06"])
    for code in stores + ["HQ"]:
        co.user(code.lower(), "submitter", branch=code)
    with tx(co.tenant_id) as cur:
        cur.executemany("INSERT INTO skus (tenant_id, code, code_norm, name, category, unit_price, reorder_level)"
                        " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        [(co.tenant_id, c, c, n, cat, p, r) for c, n, cat, p, r in SKUS])
    co.report_type("daily_sales", "Daily sales", "10:00", [
        {"name": "sku", "label": "Item code", "type": "text", "required": True, "lookup": "sku"},
        {"name": "qty", "label": "Qty", "type": "integer", "min": 0},
        {"name": "amount", "label": "Amount", "type": "number", "required": True, "min": 0}], ["sku"], expected=stores)
    co.report_type("stock", "Closing stock", "23:00", [
        {"name": "sku", "label": "SKU", "type": "text", "required": True, "lookup": "sku"},
        {"name": "qty", "label": "Closing qty", "type": "number", "required": True}], ["sku"], expected=stores)
    co.report_type("bank", "Bank deposits", "18:00", [
        {"name": "branch", "label": "Branch", "type": "text", "required": True},
        {"name": "ref", "label": "Reference", "type": "text"},
        {"name": "amount", "label": "Amount", "type": "number", "required": True}], expected=["HQ"])
    for code in stores:
        kind, header, row, sheet = LAYOUTS[STORE_LAYOUT[code]]
        co.mapping(code, "daily_sales", dict(zip(("sku", "qty", "amount"), header)), row, sheet)
        co.mapping(code, "stock", {"sku": "SKU", "qty": "Closing qty"})
    co.mapping("HQ", "bank", {"branch": "Branch", "ref": "Reference", "amount": "Amount"})
    price = {c: p for c, _, _, p, _ in SKUS}
    daily_avg = {}
    stock = {(s, c): r * 4 for s in stores for c, *_, r in SKUS}
    deposits_by_day: dict[dt.date, list] = {}
    for n in range(DAYS - 1, -1, -1):
        day = TODAY - dt.timedelta(n)
        weekend = 1.35 if day.weekday() in (3, 4) else 1.0  # Thursday/Friday evenings are busiest
        trend = 1 + (DAYS - n) * 0.002
        deposits = []
        for code, _, size in STORES:
            if n > 0 and rnd.random() < 0.03:
                continue  # this branch never sent that day
            if n == 0 and code in ("D04", "S01", "C01"):
                continue  # not in yet today
            picked = rnd.sample(SKUS, rnd.randint(9, 15))
            lines = []
            for c, *_ in picked:
                qty = max(1, int(rnd.gauss(14, 6) * size * weekend * trend))
                lines.append([c, qty, round(qty * price[c] * rnd.uniform(0.96, 1.0))])
            kind, header, _, _ = LAYOUTS[STORE_LAYOUT[code]]
            bad = n > 0 and rnd.random() < 0.035
            sent = [r[:] for r in lines]
            if bad:  # a typo the validation catches: negative quantity or a product code that does not exist
                if rnd.random() < 0.5:
                    sent[0][1] = -sent[0][1]
                else:
                    sent[0][0] = "ZZ" + sent[0][0][2:]
            late = rnd.random() < 0.12
            at = dt.time(rnd.randint(10, 12), rnd.randint(5, 55)) if late else dt.time(rnd.randint(8, 9), rnd.randint(0, 59))

            def payload(rows):
                if kind == "xlsx":
                    return xlsx(f"{code} daily sales {day}", header, rows, [1, 2])
                return csv_text(header, rows, bangla_digits=STORE_LAYOUT[code] == "bangla_csv")
            outcome = co.submit(code, "daily_sales", day, at, f"{code}_sales_{day}.{kind}", kind, payload(sent))
            if bad:  # most branches fix it and send again the same day
                if rnd.random() < 0.75:
                    fix = (dt.datetime.combine(day, at) + dt.timedelta(minutes=rnd.randint(25, 90))).time()
                    outcome = co.submit(code, "daily_sales", day, fix, f"{code}_sales_{day}_v2.{kind}", kind, payload(lines))
            if outcome == "accepted":
                total = sum(r[2] for r in lines)
                daily_avg.setdefault(code, []).append(total)
                deposits.append((code, total))
            # closing stock for the last three weeks
            if n < 21:
                rows = []
                for c, *_, reorder in SKUS:
                    sold = sum(r[1] for r in lines if r[0] == c)
                    level = stock[(code, c)] - sold
                    if level < reorder and rnd.random() < 0.6:
                        level += reorder * 4  # restocked
                    stock[(code, c)] = level
                    rows.append([c, level])
                co.submit(code, "stock", day, dt.time(22, rnd.randint(0, 50)), f"{code}_stock_{day}.csv", "csv",
                          csv_text(["SKU", "Closing qty"], rows))
        deposits_by_day[day] = deposits
    # Bank deposits for the last 30 days, uploaded by head office the next morning: mostly matching the sales,
    # sometimes split in two, short by a few thousand, or not banked at all.
    for n in range(30, 0, -1):
        day = TODAY - dt.timedelta(n)
        rows, ref = [], 7000 + n * 20
        for code, total in deposits_by_day.get(day, []):
            r = rnd.random()
            if r < 0.04:
                continue
            if r < 0.12:
                half = round(total * 0.6)
                rows += [[code, f"DEP-{ref}", half], [code, f"DEP-{ref + 1}", total - half]]
                ref += 2
                continue
            amount = total - rnd.choice((500, 1000, 1500, 2500)) if r < 0.18 else total
            rows.append([code, f"DEP-{ref}", amount])
            ref += 1
        co.submit("HQ", "bank", day, dt.time(17, 10), f"bank_export_{day}.csv", "csv",
                  csv_text(["Branch", "Reference", "Amount"], rows))
    co.targets({c: round(sum(v) / len(v) * 30 * 1.06, -3) for c, v in daily_avg.items()})
    co.kpis([("daily_sales", "Daily sales", "daily_sales", "amount", "sum", "Tk"),
             ("lines", "Lines sold", "daily_sales", None, "count", "lines"),
             ("avg_line", "Average line value", "daily_sales", "amount", "avg", "Tk"),
             ("target_ach", "MTD target achievement", "daily_sales", "amount", "achievement", "%")],
            [("daily_sales", "<", 30000, "branch", "warn"), ("target_ach", "<", 95, "total", "critical")])
    co.check_kpis()
    with tx(co.tenant_id) as cur:
        cur.execute("INSERT INTO recon_defs (tenant_id, code, name, left_side, right_side, tolerance_abs)"
                    " VALUES (%s, 'sales_vs_bank', 'Branch sales vs bank deposits', %s, %s, 1)",
                    (co.tenant_id, json.dumps({"report_type": "daily_sales", "amount_field": "amount", "branch_field": None,
                                               "label": "Branch sales"}),
                     json.dumps({"report_type": "bank", "amount_field": "amount", "branch_field": "branch",
                                 "label": "Bank deposits"})))
    from .recon_api import RunIn, run
    for n in range(7, 0, -1):
        run(RunIn(recon="sales_vs_bank", business_date=TODAY - dt.timedelta(n)), co.as_user("mis", "mis_officer"))
    co.recipients("daily_sales")
    co.recipients("stock")
    co.reports("daily_sales", "sales_flash", range(7, -1, -1))
    co.reports("stock", "stock_position", range(1, 0, -1))
    co.schedule("daily_sales", "sales_flash", "11:00")
    return co


# ---------- 2. garments group: production and headcount ----------

UNITS = [("G1", "Gazipur Unit-1", 12), ("G2", "Gazipur Unit-2", 10), ("N1", "Narayanganj Unit", 8)]
DEPTS = [("Cutting", 140), ("Sewing", 620), ("Finishing", 210), ("Quality", 60), ("Maintenance", 25)]


def garments() -> Company | None:
    domain = "nodi-demo.local"
    if exists(domain):
        print(f"{domain}: already there, skipped")
        return None
    from .business_models import apply_model
    rnd = random.Random(202)
    co = Company("Nodi Apparels Ltd (Demo)", domain, "admin")
    co.add_branches([(c, n) for c, n, _ in UNITS])
    co.user("mis", "mis_officer")
    co.user("approver", "approver")
    co.user("gm", "viewer")
    for code, _, _ in UNITS:
        co.user(code.lower(), "submitter", branch=code)
    apply_model("garments", co.as_user("mis", "mis_officer"))
    with tx(co.tenant_id) as cur:
        cur.execute("SELECT id, code FROM report_types")
        co.rt = {r["code"]: str(r["id"]) for r in cur.fetchall()}
    prod_layouts = {
        "G1": ("xlsx", ["Line", "Style", "Target", "Output", "QC Checked", "Defects", "Reject", "Operator"], 3, "Data"),
        "G2": ("csv", ["লাইন", "স্টাইল", "টার্গেট", "উৎপাদন", "চেক", "ত্রুটি", "বাতিল", "অপারেটর"], 1, None),
        "N1": ("csv", ["line", "style", "target_qty", "produced_qty", "checked_qty", "defects", "rejected_qty", "operators"],
               1, None),
    }
    fields = ["line", "style", "target_qty", "produced_qty", "checked_qty", "defects", "rejected_qty", "operators"]
    for code, (kind, header, row, sheet) in prod_layouts.items():
        co.mapping(code, "production", dict(zip(fields, header)), row, sheet)
        co.mapping(code, "headcount", {f: f for f in ("department", "on_roll", "present", "absent", "leave", "late")})
    styles = ["POLO-2231", "TEE-1180", "HOOD-0904", "JOG-5512", "TANK-3307", "CARD-7710"]
    for n in range(DAYS - 1, -1, -1):
        day = TODAY - dt.timedelta(n)
        if day.weekday() == 4:
            continue  # Friday: weekly holiday, no files expected
        for code, _, lines in UNITS:
            if n > 0 and rnd.random() < 0.02:
                continue
            if n == 0 and code == "N1":
                continue
            kind, header, _, _ = prod_layouts[code]
            quality_issue = code == "N1" and 18 <= n <= 22  # a bad week on one style at Narayanganj
            rows = []
            for i in range(1, lines + 1):
                target = rnd.choice((900, 1000, 1100, 1200))
                made = int(target * rnd.uniform(0.82, 1.04))
                bad = quality_issue and i <= 3
                rejected = int(made * (rnd.uniform(0.06, 0.09) if bad else rnd.uniform(0.008, 0.035)))
                defects = int(made * (rnd.uniform(0.09, 0.14) if bad else rnd.uniform(0.02, 0.06)))  # end-line QC checks all
                rows.append([f"L{i:02d}", styles[(i + n // 7) % len(styles)], target, made, made, defects, rejected,
                             rnd.randint(28, 36)])
            data = (xlsx(f"{code} production {day}", header, rows, [2, 3, 4, 5, 6]) if kind == "xlsx"
                    else csv_text(header, rows, bangla_digits=code == "G2"))
            co.submit(code, "production", day, dt.time(9, rnd.randint(0, 59)), f"{code}_production_{day}.{kind}", kind, data)
            hc = []
            for dept, size in DEPTS:
                roll = int(size * {"G1": 1.0, "G2": 0.85, "N1": 0.7}[code])
                present = int(roll * rnd.uniform(0.86, 0.97) * (0.9 if day.weekday() == 5 and rnd.random() < 0.3 else 1))
                leave = int((roll - present) * rnd.uniform(0.2, 0.5))
                absent = roll - present - leave
                if rnd.random() < 0.03:
                    absent += 2  # a counting slip: present + absent + leave no longer equals on roll (a warning)
                hc.append([dept, roll, present, absent, leave, int(present * rnd.uniform(0.01, 0.05))])
            co.submit(code, "headcount", day, dt.time(10, rnd.randint(0, 40)), f"{code}_headcount_{day}.csv", "csv",
                      csv_text(["department", "on_roll", "present", "absent", "leave", "late"], hc))
    co.kpis([], [("prod_rejection", ">", 5, "branch", "warn"), ("prod_dhu", ">", 8, "branch", "warn"),
                 ("attendance_rate", "<", 88, "branch", "critical"),
                 ("prod_achievement", "<", 90, "total", "warn")])
    co.check_kpis()
    return co


# ---------- 3. distributor: Tally sales vouchers from depots ----------

DEPOTS = [("DHK", "Dhaka depot", 1.5), ("BOG", "Bogura depot", 0.9), ("KHL", "Khulna depot", 1.0), ("CUM", "Cumilla depot", 0.8)]
SHOPS = ["Rahim Store", "Karim Traders", "Ma Enterprise", "Bismillah Store", "Shah Ali Bazar", "Nur Traders",
         "Bhai Bhai Store", "Fatema Enterprise", "Alif Traders", "Janata Store", "Mollah Bazar", "Nabil Enterprise"]


def distributor() -> Company | None:
    domain = "sobuj-demo.local"
    if exists(domain):
        print(f"{domain}: already there, skipped")
        return None
    from .connector import TALLY_TYPES
    rnd = random.Random(303)
    co = Company("Sobuj Distribution Ltd (Demo)", domain, "admin")
    co.add_branches([(c, n) for c, n, _ in DEPOTS])
    co.user("mis", "mis_officer")
    co.user("approver", "approver")
    co.user("md", "viewer")
    for code, _, _ in DEPOTS:
        co.user(code.lower(), "submitter", branch=code)
    for code, (name, key_fields, fields) in TALLY_TYPES.items():
        co.report_type(code, name, "23:00", fields, key_fields)
    for code, _, _ in DEPOTS:
        co.mapping(code, "tally_sales", {"voucher_no": "voucher_no", "party": "party", "amount": "amount"})
    totals: dict[str, list] = {}
    voucher = 10000
    for n in range(DAYS - 1, -1, -1):
        day = TODAY - dt.timedelta(n)
        if day.weekday() == 4:
            continue
        for code, _, size in DEPOTS:
            if n == 0 and code == "BOG":
                continue
            rows = []
            for _ in range(int(rnd.randint(15, 35) * size)):
                voucher += 1
                rows.append([f"SV-{code}-{voucher}", rnd.choice(SHOPS), round(rnd.uniform(4000, 60000), -1)])
            if n > 0 and rnd.random() < 0.03:
                rows.append(rows[0][:])  # the same voucher twice: refused, then the agent re-sends a clean export
                co.submit(code, "tally_sales", day, dt.time(23, 5), f"tally_sales_{code}_{day}.csv", "csv",
                          csv_text(["voucher_no", "party", "amount"], rows))
                rows.pop()
            outcome = co.submit(code, "tally_sales", day, dt.time(23, 20), f"tally_sales_{code}_{day}.csv", "csv",
                                csv_text(["voucher_no", "party", "amount"], rows))
            if outcome == "accepted":
                totals.setdefault(code, []).append(sum(r[2] for r in rows))
    co.targets({c: round(sum(v) / len(v) * 26 * 1.05, -3) for c, v in totals.items()})
    co.kpis([("dist_sales", "Depot sales", "tally_sales", "amount", "sum", "Tk"),
             ("vouchers", "Sales vouchers", "tally_sales", None, "count", "vouchers"),
             ("dist_target", "MTD target achievement", "tally_sales", "amount", "achievement", "%")],
            [("dist_sales", "<", 300000, "branch", "warn"), ("dist_target", "<", 95, "total", "critical")])
    co.check_kpis()
    co.recipients("tally_sales")
    co.reports("tally_sales", "sales_flash", range(6, 0, -1))
    co.schedule("tally_sales", "sales_flash", "08:30")
    return co


def main() -> None:
    notify_send = notify.send_email
    kpi.send_email = lambda *a, **k: False  # demo alerts are recorded, not emailed
    started = dt.datetime.now()
    made = [c for c in (supershop(), garments(), distributor()) if c]
    kpi.send_email = notify_send
    print(f"\nDone in {(dt.datetime.now() - started).seconds} s. Password for every login: {PASSWORD}")
    for co in made:
        print(f"\n{co.name}: {co.files} files")
        print(f"  admin@{co.domain} (admin), mis@{co.domain} (MIS officer), approver@{co.domain} (approver)")
        extra = [e for e in co.users if e not in ("mis", "approver")]
        print("  also: " + ", ".join(f"{e}@{co.domain}" for e in extra))


if __name__ == "__main__":
    main()
