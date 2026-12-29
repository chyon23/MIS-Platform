"""Demo data: one fictional company per business MIS model (docs/MIS_MODELS.md), about two months of history.

Each company is set up by applying its model, then every branch file goes through the real pipeline: stored, mapped,
validated and audited like a real upload (some late, rejected and re-sent, or missing). KPIs, alerts,
reconciliations and reports are made by the same functions the API uses. Companies, people and numbers are invented.
Never run this against a real customer database.

Usage (from backend/):  python -m app.seed_companies          (skips a company that already exists)
Logins: printed at the end; password for all is DEMO_PASSWORD (default demo-pass-123).
Admins and approvers set up two-step sign-in with their own authenticator app on first login.
"""
import datetime as dt
import io
import json
import os
import random
import sys
from urllib.parse import urlparse

import xlsxwriter

from . import audit, kpi, notify
from .bootstrap import create_tenant
from .business_models import apply_model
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

def xlsx(title: str, header: list, rows: list) -> bytes:
    """A typical branch workbook: a cover sheet, a title row, then the table."""
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    wb.add_worksheet("Cover").write(0, 0, "Prepared by branch accounts")
    ws = wb.add_worksheet("Data")
    ws.write(0, 0, title)
    ws.write_row(2, 0, header)
    for i, row in enumerate(rows, start=3):
        ws.write_row(i, 0, row)
    wb.close()
    return buf.getvalue()


def csv_text(header: list, rows: list, bangla_digits: bool = False) -> bytes:
    def cell(v):
        s = "" if v is None else (f"{v:,}" if isinstance(v, int) and abs(v) >= 1000 and not bangla_digits else str(v))
        s = s.translate(BN) if bangla_digits else s
        return f'"{s}"' if "," in s else s
    return ("\n".join([",".join(header)] + [",".join(cell(v) for v in r) for r in rows]) + "\n").encode()


def layout_file(layout: tuple, title: str, rows: list) -> tuple[str, bytes]:
    kind, header, _, _, bangla = layout
    return kind, (xlsx(title, header, rows) if kind == "xlsx" else csv_text(header, rows, bangla))


class Company:
    def __init__(self, name: str, domain: str, model: str):
        self.name, self.domain = name, domain
        self.tenant_id, _ = create_tenant(os.environ["OWNER_DATABASE_URL"], name, f"admin@{domain}", PASSWORD)
        with tx(self.tenant_id) as cur:
            cur.execute("SELECT id FROM users WHERE email = %s", (f"admin@{domain}",))
            self.admin_id = str(cur.fetchone()["id"])
        self.branches: dict[str, str] = {}
        self.users: dict[str, str] = {}
        self.files = 0
        self.user("mis", "mis_officer")
        self.user("approver", "approver")
        self.user("md", "viewer")
        apply_model(model, self.as_user("mis", "mis_officer"))
        with tx(self.tenant_id) as cur:
            cur.execute("SELECT id, code FROM report_types")
            self.rt = {r["code"]: str(r["id"]) for r in cur.fetchall()}

    def user(self, local: str, role: str, branch: str | None = None, scope: list[str] | None = None) -> None:
        with tx(self.tenant_id) as cur:
            cur.execute("INSERT INTO users (tenant_id, email, password_hash, role, branch_id, branch_scope)"
                        " VALUES (%s, %s, %s, %s, %s, %s::uuid[]) RETURNING id",
                        (self.tenant_id, f"{local}@{self.domain}", hash_password(PASSWORD), role,
                         self.branches.get(branch) if branch else None,
                         [self.branches[b] for b in scope] if scope else None))
            uid = str(cur.fetchone()["id"])
            audit.record(cur, self.tenant_id, self.admin_id, "user.created", f"user:{uid}", {"role": role, "by": "demo seed"})
        self.users[local] = uid

    def as_user(self, local: str, role: str) -> User:
        return User(id=self.users.get(local, self.admin_id), tenant_id=str(self.tenant_id), email=f"{local}@{self.domain}",
                    role=role, mfa=True)

    def add_branches(self, items: list[tuple[str, str]], senders: bool = True) -> None:
        with tx(self.tenant_id) as cur:
            for code, name in items:
                cur.execute("INSERT INTO branches (tenant_id, code, name) VALUES (%s, %s, %s) RETURNING id",
                            (self.tenant_id, code, name))
                self.branches[code] = str(cur.fetchone()["id"])
            audit.record(cur, self.tenant_id, self.admin_id, "setup.branches_imported", None,
                         {"created": [c for c, _ in items], "by": "demo seed"})
        if senders:
            for code, _ in items:
                self.user(code.lower(), "submitter", branch=code)

    def expect(self, report_type: str, codes: list[str]) -> None:
        """Who sends this report (Setup > Report types > who sends it)."""
        with tx(self.tenant_id) as cur:
            cur.execute("UPDATE report_types SET expected_branches = %s::uuid[] WHERE code = %s",
                        ([self.branches[c] for c in codes], report_type))

    def mapping(self, branch: str, report_type: str, fields: list[str], layout: tuple) -> None:
        _, header, header_row, sheet, _ = layout
        with tx(self.tenant_id) as cur:
            cur.execute("INSERT INTO mappings (tenant_id, branch_id, report_type_id, version, sheet, header_row, columns,"
                        " created_by) VALUES (%s, %s, %s, 1, %s, %s, %s, %s)",
                        (self.tenant_id, self.branches[branch], self.rt[report_type], sheet, header_row,
                         json.dumps(dict(zip(fields, header))), self.users["mis"]))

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

    def send(self, branch: str, report_type: str, day: dt.date, at: dt.time, layout: tuple, rows: list,
             bad_rows: list | None = None, rnd: random.Random | None = None) -> str:
        """Send rows in the branch's layout; with bad_rows, first a faulty file, then (usually) the fixed one."""
        name = f"{branch}_{report_type}_{day}"
        if bad_rows is not None:
            kind, data = layout_file(layout, f"{branch} {report_type} {day}", bad_rows)
            self.submit(branch, report_type, day, at, f"{name}.{kind}", kind, data)
            if rnd and rnd.random() > 0.75:
                return "rejected"  # never fixed that day
            at = (dt.datetime.combine(day, at) + dt.timedelta(minutes=rnd.randint(25, 90) if rnd else 40)).time()
            name += "_v2"
        kind, data = layout_file(layout, f"{branch} {report_type} {day}", rows)
        return self.submit(branch, report_type, day, at, f"{name}.{kind}", kind, data)

    def thresholds(self, items: list[tuple]) -> None:
        with tx(self.tenant_id) as cur:
            for code, op, value, scope, severity in items:
                cur.execute("INSERT INTO kpi_thresholds (tenant_id, kpi_code, op, value, scope, severity, notify)"
                            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                            (self.tenant_id, code, op, value, scope, severity, [f"ops@{self.domain}"]))

    def check_kpis(self, days: int = 21) -> None:
        for n in range(days, -1, -1):
            with tx(self.tenant_id) as cur:
                kpi.check(cur, self.tenant_id, TODAY - dt.timedelta(n))

    def reports(self, report_type: str, template: str, days: range, field: str | None = None) -> None:
        """Build, approve and send the report for each past day, as the MIS officer and the approver would."""
        from .report_runs import GenerateIn, build_run
        from .reports import RendererUnavailable
        for n in days:
            day = TODAY - dt.timedelta(n)
            body = GenerateIn(report_type=report_type, business_date=day, template=template,
                              **({"amount_field": field} if field else {}))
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
                    to = [f"md@{self.domain}"]
                    cur.execute("UPDATE report_runs SET status = 'distributed', distributed_at = %s, recipients = %s"
                                " WHERE id = %s", (dt.datetime.combine(day, dt.time(11, 45), BD), to, run["id"]))
                    audit.record(cur, self.tenant_id, self.users["mis"], "report.distributed", f"report_run:{run['id']}",
                                 {"to": to, "delivered": False, "by": "demo seed"})

    def recipients(self, report_type: str) -> None:
        with tx(self.tenant_id) as cur:
            cur.execute("INSERT INTO report_recipients (tenant_id, report_type_id, email) VALUES (%s, %s, %s)",
                        (self.tenant_id, self.rt[report_type], f"md@{self.domain}"))

    def schedule(self, report_type: str, template: str, at: str, field: str | None = None) -> None:
        with tx(self.tenant_id) as cur:
            cur.execute("INSERT INTO report_schedules (tenant_id, report_type, template, options, run_at, created_by)"
                        " VALUES (%s, %s, %s, %s, %s, %s)",
                        (self.tenant_id, report_type, template,
                         json.dumps({"amount_field": field} if field else {}), at, self.users["mis"]))

    def targets(self, monthly: dict[str, float]) -> None:
        with tx(self.tenant_id) as cur:
            first = TODAY.replace(day=1)
            prev = (first - dt.timedelta(days=1)).replace(day=1)
            for code, amount in monthly.items():
                for month, factor in ((prev, 0.97), (first, 1.0)):
                    cur.execute("INSERT INTO targets (tenant_id, branch_id, month, amount) VALUES (%s, %s, %s, %s)",
                                (self.tenant_id, self.branches[code], month, round(amount * factor, -3)))

    def skus(self, items: list[tuple]) -> None:
        with tx(self.tenant_id) as cur:
            cur.executemany("INSERT INTO skus (tenant_id, code, code_norm, name, category, unit_price, reorder_level)"
                            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                            [(self.tenant_id, c, c, n, cat, p, r) for c, n, cat, p, r in items])

    def stock_files(self, branches: list[str], items: list[tuple], days: int, rnd: random.Random) -> None:
        """Closing stock for the last `days` days: falls with sales, restocked when low."""
        layout = ("csv", ["SKU", "Closing qty"], 1, None, False)
        for b in branches:
            self.mapping(b, "stock", ["sku", "qty"], layout)
        level = {(b, c): r * 4 for b in branches for c, *_, r in items}
        for n in range(days, -1, -1):
            day = TODAY - dt.timedelta(n)
            for b in branches:
                rows = []
                for c, *_, reorder in items:
                    level[(b, c)] -= rnd.randint(0, reorder)
                    if level[(b, c)] < reorder and rnd.random() < 0.6:
                        level[(b, c)] += reorder * 4
                    rows.append([c, level[(b, c)]])
                self.send(b, "stock", day, dt.time(22, rnd.randint(0, 50)), layout, rows)


    def pos_files(self, layouts: dict[str, tuple], items: list[tuple], days: int, rnd: random.Random) -> None:
        """POS line exports: an item scanned twice on one bill, some returns (negative lines), now and then a return
        keyed with a positive amount (flagged by qty x price = amount)."""
        for b, layout in layouts.items():
            self.mapping(b, "pos_lines", layout[5], layout[:5])
        for n in range(days, -1, -1):
            day = TODAY - dt.timedelta(n)
            for b, layout in layouts.items():
                rows, bill = [], 1000 * (days - n + 1)
                for _ in range(rnd.randint(90, 130)):
                    bill += 1
                    picks = rnd.sample(items, rnd.randint(1, 5))
                    if rnd.random() < 0.15:
                        picks.append(picks[0])  # scanned twice: a normal second line, not a duplicate
                    for line, (code, _, _, price, _) in enumerate(picks, start=1):
                        qty = rnd.randint(1, 3)
                        rows.append([f"B-{bill}", line, code, qty, price, qty * price])
                for r in range(rnd.randint(1, 4)):
                    code, _, _, price, _ = rnd.choice(items)
                    amount = -price if rnd.random() > 0.05 else price  # rare slip: return keyed as a sale amount
                    rows.append([f"R-{bill + r + 1}", 1, code, -1, price, amount])
                if "line_no" not in layout[5]:
                    rows = [[r[0], *r[2:]] for r in rows]
                self.send(b, "pos_lines", day, dt.time(23, rnd.randint(0, 25)), layout[:5], rows)

    def memo_files(self, branches: list[str], items: list[tuple], days: int, rnd: random.Random) -> None:
        """Shop order memos as the reader would turn them into rows: the memo's written total on its first line,
        now and then a DSR's own arithmetic slip (qty x rate != amount), and once a memo number sent again the
        next day (the duplicate check flags it)."""
        fields = ["memo_no", "line_no", "dsr", "party", "sku", "qty", "rate", "amount", "memo_total"]
        layout = ("csv", fields, 1, None, False)
        for b in branches:
            self.mapping(b, "order_memo", fields, layout)
        self.expect("order_memo", branches)
        last: dict[str, list] = {}
        for n in range(days, -1, -1):
            day = TODAY - dt.timedelta(n)
            if day.weekday() == 4:
                continue
            for i, b in enumerate(branches):
                rows, memo = [], 7000 + 1000 * i + 20 * (days - n)
                for _ in range(rnd.randint(8, 14)):
                    memo += 1
                    dsr, shop = rnd.choice(DSR_NAMES[:5]), rnd.choice(SHOPS)
                    lines = []
                    for code, _, _, price, _ in rnd.sample(items, rnd.randint(2, 5)):
                        qty = rnd.choice([6, 10, 12, 24, 36, 48])
                        lines.append([qty, price, qty * price + (100 if rnd.random() < 0.02 else 0), code])
                    total = sum(x[2] for x in lines)  # the total as written, slips included
                    rows += [[f"{b}-{memo}", k, dsr, shop, code, qty, price, amount, total if k == 1 else ""]
                             for k, (qty, price, amount, code) in enumerate(lines, start=1)]
                if n == 3 and b in last:
                    rows += [[r[0], 100 + r[1], *r[2:]] for r in last[b][:2]]  # yesterday's memo again: a copy
                last[b] = rows
                self.send(b, "order_memo", day, dt.time(21, rnd.randint(0, 50)), layout, rows)


def exists(domain: str) -> bool:
    with tx() as cur:
        cur.execute("SELECT 1 FROM auth_lookup(%s)", (f"admin@{domain}",))
        return cur.fetchone() is not None


def weekend(day: dt.date) -> float:
    return 1.35 if day.weekday() in (3, 4) else 1.0  # Thursday and Friday evenings are busiest


# ---------- 1. retail chain / supershop ----------

GROCERY = [("A100", "Miniket rice 5 kg", "Rice", 450, 20), ("A110", "Chinigura rice 1 kg", "Rice", 160, 15),
           ("B200", "Soybean oil 1 L", "Oil", 190, 25), ("B210", "Soybean oil 5 L", "Oil", 920, 10),
           ("C300", "Red lentils 1 kg", "Lentils", 130, 20), ("D400", "Sugar 1 kg", "Grocery", 135, 30),
           ("D410", "Salt 1 kg", "Grocery", 42, 30), ("E500", "Tea 400 g", "Beverage", 220, 15),
           ("F600", "Powder milk 500 g", "Dairy", 450, 12), ("G700", "Eggs (12)", "Fresh", 155, 30),
           ("H800", "Detergent 1 kg", "Household", 210, 15), ("J900", "Biscuits 300 g", "Snacks", 90, 25)]
STORES = [("D01", "Dhanmondi", 1.3), ("D02", "Gulshan", 1.6), ("D03", "Mirpur", 1.0), ("D04", "Uttara", 1.2),
          ("D05", "Banani", 1.1), ("D06", "Mohammadpur", 0.8), ("C01", "Chattogram GEC", 1.1), ("S01", "Sylhet Zindabazar", 0.7)]
STORE_DAY_FIELDS = ["bills", "net_sales", "discount", "returns", "cash", "card", "mfs"]
# (file kind, header as the store's system exports it, header row, sheet, Bangla digits)
STORE_LAYOUTS = {
    "excel": ("xlsx", ["Bills", "Net Sales", "Discount", "Returns", "Cash", "Card", "bKash/Nagad"], 3, "Data", False),
    "bangla": ("csv", ["বিল সংখ্যা", "নিট বিক্রি", "ছাড়", "ফেরত", "নগদ", "কার্ড", "বিকাশ/নগদ"], 1, None, True),
    "pos": ("csv", ["No. of Invoices", "Net Sale", "Disc", "Return", "Cash Amt", "Card Amt", "MFS Amt"], 1, None, False),
}
# POS exports for the two stores with a POS: one with line numbers, one without (repeat check then off)
POS_LAYOUTS = {
    "D01": ("csv", ["Invoice No", "Line", "Item Code", "Qty", "Rate", "Line Total"], 1, None, False,
            ["bill_no", "line_no", "sku", "qty", "price", "amount"]),
    "D02": ("xlsx", ["Bill", "Item", "Qty", "Price", "Amount"], 3, "Data", False, ["bill_no", "sku", "qty", "price", "amount"]),
}
STORE_LAYOUT = {"D01": "excel", "D02": "pos", "D03": "bangla", "D04": "pos", "D05": "excel", "D06": "bangla",
                "C01": "pos", "S01": "excel"}


def retail() -> Company | None:
    domain = "shapla-demo.local"
    if exists(domain):
        print(f"{domain}: already there, skipped")
        return None
    rnd = random.Random(101)
    co = Company("Shapla Supershop Ltd (Demo)", domain, "retail")
    co.add_branches([(c, n) for c, n, _ in STORES] + [("HQ", "Head office accounts")])
    stores = [c for c, _, _ in STORES]
    co.user("area.dhaka", "viewer", scope=["D01", "D02", "D03", "D04", "D05", "D06"])
    co.expect("store_day", stores)
    co.expect("stock", stores)
    co.expect("bank", ["HQ"])
    co.skus(GROCERY)
    bank_layout = ("csv", ["Branch", "Reference", "Amount"], 1, None, False)
    co.mapping("HQ", "bank", ["branch", "ref", "amount"], bank_layout)
    for code in stores:
        co.mapping(code, "store_day", STORE_DAY_FIELDS, STORE_LAYOUTS[STORE_LAYOUT[code]])
    sales: dict[str, list] = {}
    cash_by_day: dict[dt.date, list] = {}
    for n in range(DAYS - 1, -1, -1):
        day = TODAY - dt.timedelta(n)
        for code, _, size in STORES:
            if (n > 0 and rnd.random() < 0.03) or (n == 0 and code in ("D04", "C01", "S01")):
                continue  # never sent that day, or not in yet today
            net = round(220000 * size * weekend(day) * (1 + (DAYS - n) * 0.002) * rnd.uniform(0.85, 1.15))
            bills = round(net / rnd.uniform(650, 900))
            returns_share = rnd.uniform(0.025, 0.04) if code == "D06" and 8 <= n <= 14 else rnd.uniform(0.004, 0.015)
            cash = round(net * rnd.uniform(0.55, 0.65))
            card = round(net * rnd.uniform(0.15, 0.25))
            mfs = net - cash - card
            if rnd.random() < 0.04:
                mfs += rnd.choice((500, 1000))  # a slip: cash + card + bKash/Nagad no longer equals net sales (warning)
            row = [bills, net, round(net * rnd.uniform(0.01, 0.03)), round(net * returns_share), cash, card, mfs]
            bad = [[row[0], None, *row[2:]]] if n > 0 and rnd.random() < 0.03 else None  # net sales left blank
            at = (dt.time(rnd.randint(10, 12), rnd.randint(5, 55)) if rnd.random() < 0.12
                  else dt.time(rnd.randint(8, 9), rnd.randint(0, 59)))  # some stores are late
            if co.send(code, "store_day", day, at, STORE_LAYOUTS[STORE_LAYOUT[code]], [row], bad, rnd) == "accepted":
                sales.setdefault(code, []).append(net)
                cash_by_day.setdefault(day, []).append((code, cash))
    co.stock_files(stores, GROCERY, 20, rnd)
    co.expect("pos_lines", list(POS_LAYOUTS))
    co.pos_files(POS_LAYOUTS, GROCERY, 14, rnd)
    # Head office uploads bank deposits the next afternoon: mostly matching store cash, sometimes split, short or missing.
    for n in range(30, 0, -1):
        day = TODAY - dt.timedelta(n)
        rows, ref = [], 7000 + n * 20
        for code, cash in cash_by_day.get(day, []):
            r = rnd.random()
            if r < 0.04:
                continue
            if r < 0.12:
                part = round(cash * 0.6)
                rows += [[code, f"DEP-{ref}", part], [code, f"DEP-{ref + 1}", cash - part]]
                ref += 2
                continue
            rows.append([code, f"DEP-{ref}", cash - rnd.choice((500, 1000, 2500)) if r < 0.18 else cash])
            ref += 1
        co.send("HQ", "bank", day, dt.time(17, 10), bank_layout, rows)
    co.targets({c: sum(v) / len(v) * 30 * 1.06 for c, v in sales.items()})
    co.thresholds([("store_return_pct", ">", 2, "branch", "warn"), ("store_target", "<", 95, "total", "critical")])
    co.check_kpis()
    from .recon_api import RunIn, run
    for n in range(7, 0, -1):
        run(RunIn(recon="store_cash_vs_bank", business_date=TODAY - dt.timedelta(n)), co.as_user("mis", "mis_officer"))
    for rt in ("store_day", "stock"):
        co.recipients(rt)
    co.reports("store_day", "sales_flash", range(7, -1, -1), "net_sales")
    co.reports("stock", "stock_position", range(1, 0, -1))
    co.reports("store_day", "daily_summary", range(1, 0, -1))
    co.reports("pos_lines", "daily_summary", range(1, 0, -1))
    co.schedule("store_day", "sales_flash", "11:00", "net_sales")
    return co


# ---------- 2. FMCG distributor ----------

FMCG = [("S100", "Bath soap 100 g", "Soap", 45, 200), ("S110", "Beauty soap 150 g", "Soap", 75, 150),
        ("P200", "Shampoo sachet (12)", "Hair care", 60, 120), ("T300", "Toothpaste 100 g", "Oral care", 95, 100),
        ("D400", "Detergent 500 g", "Laundry", 110, 120), ("B500", "Cream biscuit 120 g", "Biscuit", 30, 300),
        ("N600", "Instant noodles 4-pack", "Noodles", 85, 150), ("J700", "Mango juice 250 ml", "Beverage", 25, 250)]
DEPOTS = [("DHK", "Dhaka depot", 1.5), ("BOG", "Bogura depot", 0.9), ("KHL", "Khulna depot", 1.0), ("CUM", "Cumilla depot", 0.8)]
DSR_FIELDS = ["dsr", "route", "visits", "orders", "lines", "amount", "returns"]
DSR_LAYOUTS = {
    "dms": ("csv", ["DSR", "Route", "Visited", "Productive", "Lines", "Sales", "Return"], 1, None, False),
    "bangla": ("csv", ["ডিএসআর", "রুট", "ভিজিট", "অর্ডার", "লাইন", "বিক্রি", "ফেরত"], 1, None, True),
    "excel": ("xlsx", ["Salesman", "Route", "Outlets Visited", "Orders", "Lines", "Net Sales", "Returns"], 3, "Data", False),
}
DEPOT_LAYOUT = {"DHK": "dms", "BOG": "bangla", "KHL": "excel", "CUM": "dms"}
COLLECTION_LAYOUT = ("csv", ["Party", "Invoice No", "Amount", "Mode"], 1, None, False)
SHOPS = ["Rahim Store", "Karim Traders", "Ma Enterprise", "Bismillah Store", "Shah Ali Bazar", "Nur Traders",
         "Bhai Bhai Store", "Fatema Enterprise", "Alif Traders", "Janata Store", "Mollah Bazar", "Nabil Enterprise"]
DSR_NAMES = ["Rafiq", "Jamal", "Sumon", "Rubel", "Kamal", "Shahin", "Milon", "Hasan", "Tareq"]


def distributor() -> Company | None:
    domain = "sobuj-demo.local"
    if exists(domain):
        print(f"{domain}: already there, skipped")
        return None
    rnd = random.Random(303)
    co = Company("Sobuj Distribution Ltd (Demo)", domain, "distributor")
    co.add_branches([(c, n) for c, n, _ in DEPOTS])
    depots = [c for c, _, _ in DEPOTS]
    co.skus(FMCG)
    for code in depots:
        co.mapping(code, "dsr_sales", DSR_FIELDS, DSR_LAYOUTS[DEPOT_LAYOUT[code]])
        co.mapping(code, "collections", ["party", "invoice_no", "amount", "mode"], COLLECTION_LAYOUT)
    sales: dict[str, list] = {}
    invoice = 50000
    for n in range(DAYS - 1, -1, -1):
        day = TODAY - dt.timedelta(n)
        if day.weekday() == 4:
            continue  # Friday: no market day
        for code, _, size in DEPOTS:
            if (n > 0 and rnd.random() < 0.02) or (n == 0 and code == "BOG"):
                continue
            team = DSR_NAMES[:max(4, round(7 * size))]
            rows = []
            for i, name in enumerate(team, start=1):
                visits = rnd.randint(35, 55)
                strike = rnd.uniform(0.45, 0.6) if code == "KHL" and 5 <= n <= 12 else rnd.uniform(0.6, 0.85)
                orders = round(visits * strike)
                lines = round(orders * rnd.uniform(2.0, 3.8))
                amount = round(lines * rnd.uniform(900, 1500), -1)
                rows.append([f"{code}-{i:02d} {name}", f"R-{code}-{i:02d}", visits, orders, lines, amount,
                             round(amount * rnd.uniform(0, 0.02), -1)])
            bad = rows + [rows[0][:]] if n > 0 and rnd.random() < 0.03 else None  # one DSR typed twice: refused
            if co.send(code, "dsr_sales", day, dt.time(20, rnd.randint(0, 55)), DSR_LAYOUTS[DEPOT_LAYOUT[code]],
                       rows, bad, rnd) == "accepted":
                total = sum(r[5] for r in rows)
                sales.setdefault(code, []).append(total)
                coll = []
                left = total * rnd.uniform(0.8, 1.0)  # retailers pay most of what was delivered two days ago
                while left > 0:
                    invoice += 1
                    amount = min(round(rnd.uniform(8000, 60000), -1), round(left, -1))
                    if amount <= 0:
                        break
                    coll.append([rnd.choice(SHOPS), f"INV-{invoice}", amount, rnd.choice(("cash", "cash", "bank", "bKash"))])
                    left -= amount
                co.send(code, "collections", day, dt.time(20, rnd.randint(30, 59)), COLLECTION_LAYOUT, coll)
    co.stock_files(depots, FMCG, 20, rnd)
    co.memo_files(["DHK", "CUM"], FMCG, 14, rnd)
    co.targets({c: sum(v) / len(v) * 26 * 1.05 for c, v in sales.items()})
    co.thresholds([("dsr_strike_rate", "<", 60, "branch", "warn"), ("dsr_target", "<", 95, "total", "critical")])
    co.check_kpis()
    for rt in ("dsr_sales", "stock"):
        co.recipients(rt)
    co.reports("dsr_sales", "sales_flash", range(6, 0, -1), "amount")
    co.reports("stock", "stock_position", range(1, 0, -1))
    co.reports("dsr_sales", "daily_summary", range(1, 0, -1))
    co.schedule("dsr_sales", "sales_flash", "08:30", "amount")
    return co


# ---------- 3. garments factory ----------

UNITS = [("G1", "Gazipur Unit-1", 12), ("G2", "Gazipur Unit-2", 10), ("N1", "Narayanganj Unit", 8)]
DEPTS = [("Cutting", 140), ("Sewing", 620), ("Finishing", 210), ("Quality", 60), ("Maintenance", 25)]
PRODUCTION_FIELDS = ["line", "style", "target_qty", "produced_qty", "checked_qty", "defects", "rejected_qty", "operators"]
PRODUCTION_LAYOUTS = {
    "G1": ("xlsx", ["Line", "Style", "Target", "Output", "QC Checked", "Defects", "Reject", "Operator"], 3, "Data", False),
    "G2": ("csv", ["লাইন", "স্টাইল", "টার্গেট", "উৎপাদন", "চেক", "ত্রুটি", "বাতিল", "অপারেটর"], 1, None, True),
    "N1": ("csv", PRODUCTION_FIELDS, 1, None, False),
}
HEADCOUNT_FIELDS = ["department", "on_roll", "present", "absent", "leave", "late"]
HEADCOUNT_LAYOUT = ("csv", HEADCOUNT_FIELDS, 1, None, False)
STYLES = ["POLO-2231", "TEE-1180", "HOOD-0904", "JOG-5512", "TANK-3307", "CARD-7710"]


def garments() -> Company | None:
    domain = "nodi-demo.local"
    if exists(domain):
        print(f"{domain}: already there, skipped")
        return None
    rnd = random.Random(202)
    co = Company("Nodi Apparels Ltd (Demo)", domain, "garments")
    co.add_branches([(c, n) for c, n, _ in UNITS])
    for code, _, _ in UNITS:
        co.mapping(code, "production", PRODUCTION_FIELDS, PRODUCTION_LAYOUTS[code])
        co.mapping(code, "headcount", HEADCOUNT_FIELDS, HEADCOUNT_LAYOUT)
    for n in range(DAYS - 1, -1, -1):
        day = TODAY - dt.timedelta(n)
        if day.weekday() == 4:
            continue  # Friday: weekly holiday, no files expected
        for code, _, lines in UNITS:
            if (n > 0 and rnd.random() < 0.02) or (n == 0 and code == "N1"):
                continue
            quality_issue = code == "N1" and 18 <= n <= 22  # a bad week on one style at Narayanganj
            rows = []
            for i in range(1, lines + 1):
                target = rnd.choice((900, 1000, 1100, 1200))
                made = int(target * rnd.uniform(0.82, 1.04))
                bad = quality_issue and i <= 3
                rows.append([f"L{i:02d}", STYLES[(i + n // 7) % len(STYLES)], target, made, made,  # end-line QC checks all
                             int(made * (rnd.uniform(0.09, 0.14) if bad else rnd.uniform(0.02, 0.06))),
                             int(made * (rnd.uniform(0.06, 0.09) if bad else rnd.uniform(0.008, 0.035))), rnd.randint(28, 36)])
            co.send(code, "production", day, dt.time(9, rnd.randint(0, 59)), PRODUCTION_LAYOUTS[code], rows)
            hc = []
            for dept, size in DEPTS:
                roll = int(size * {"G1": 1.0, "G2": 0.85, "N1": 0.7}[code])
                present = int(roll * rnd.uniform(0.86, 0.97))
                leave = int((roll - present) * rnd.uniform(0.2, 0.5))
                absent = roll - present - leave + (2 if rnd.random() < 0.03 else 0)  # a counting slip now and then
                hc.append([dept, roll, present, absent, leave, int(present * rnd.uniform(0.01, 0.05))])
            co.send(code, "headcount", day, dt.time(10, rnd.randint(0, 40)), HEADCOUNT_LAYOUT, hc)
    co.thresholds([("prod_rejection", ">", 5, "branch", "warn"), ("prod_dhu", ">", 8, "branch", "warn"),
                   ("attendance_rate", "<", 88, "branch", "critical"), ("prod_achievement", "<", 90, "total", "warn")])
    co.check_kpis()
    for rt in ("production", "headcount"):
        co.recipients(rt)
        co.reports(rt, "daily_summary", range(3, 0, -1))
    co.schedule("production", "daily_summary", "11:30")
    return co


# ---------- 4. restaurant chain ----------

OUTLETS = [("DHN", "Dhanmondi", 1.2), ("BNN", "Banani", 1.4), ("UTR", "Uttara", 1.0), ("CTG", "Chattogram", 0.9),
           ("SYL", "Sylhet", 0.7)]
OUTLET_FIELDS = ["bills", "covers", "net_sales", "discount", "food_cost", "wastage"]
OUTLET_LAYOUTS = {
    "pos": ("csv", ["Bills", "Covers", "Net Sales", "Discount", "Food Cost", "Wastage"], 1, None, False),
    "bangla": ("xlsx", ["বিল", "অতিথি", "নিট বিক্রি", "ছাড়", "খাবারের খরচ", "অপচয়"], 3, "Data", False),
}
OUTLET_LAYOUT = {"DHN": "pos", "BNN": "pos", "UTR": "bangla", "CTG": "pos", "SYL": "bangla"}


def restaurant() -> Company | None:
    domain = "annapurna-demo.local"
    if exists(domain):
        print(f"{domain}: already there, skipped")
        return None
    rnd = random.Random(404)
    co = Company("Annapurna Dine Ltd (Demo)", domain, "restaurant")
    co.add_branches([(c, n) for c, n, _ in OUTLETS])
    for code, _, _ in OUTLETS:
        co.mapping(code, "outlet_day", OUTLET_FIELDS, OUTLET_LAYOUTS[OUTLET_LAYOUT[code]])
    sales: dict[str, list] = {}
    for n in range(DAYS - 1, -1, -1):
        day = TODAY - dt.timedelta(n)
        for code, _, size in OUTLETS:
            if (n > 0 and rnd.random() < 0.03) or (n == 0 and code in ("CTG", "SYL")):
                continue
            bills = round(rnd.randint(250, 420) * size * weekend(day))
            net = round(bills * rnd.uniform(650, 1100))
            food = round(net * rnd.uniform(0.31, 0.37))
            waste_share = rnd.uniform(0.09, 0.12) if code == "UTR" and 10 <= n <= 14 else rnd.uniform(0.03, 0.06)
            row = [bills, round(bills * rnd.uniform(1.8, 2.6)), net, round(net * rnd.uniform(0.02, 0.06)), food,
                   round(food * waste_share)]
            bad = [[row[0], row[1], None, *row[3:]]] if n > 0 and rnd.random() < 0.03 else None
            if co.send(code, "outlet_day", day, dt.time(rnd.randint(9, 11), rnd.randint(0, 59)),
                       OUTLET_LAYOUTS[OUTLET_LAYOUT[code]], [row], bad, rnd) == "accepted":
                sales.setdefault(code, []).append(net)
    co.targets({c: sum(v) / len(v) * 30 * 1.05 for c, v in sales.items()})
    co.thresholds([("outlet_food_cost_pct", ">", 36, "branch", "warn"), ("outlet_wastage_pct", ">", 8, "branch", "warn")])
    co.check_kpis()
    co.recipients("outlet_day")
    co.reports("outlet_day", "sales_flash", range(7, -1, -1), "net_sales")
    co.reports("outlet_day", "daily_summary", range(1, 0, -1))
    co.schedule("outlet_day", "sales_flash", "11:30", "net_sales")
    return co


def _local_only() -> None:
    # The demo logins and password are public in the repo: never seed a database a server exposes.
    for var in ("DATABASE_URL", "OWNER_DATABASE_URL"):
        if urlparse(os.environ.get(var, "")).hostname not in ("localhost", "127.0.0.1", "::1"):
            sys.exit(f"Refusing: {var} is not a local database. Demo companies run only on localhost, never on a server.")


def main() -> None:
    _local_only()
    notify_send = notify.send_email
    kpi.send_email = lambda *a, **k: False  # demo alerts are recorded, not emailed
    started = dt.datetime.now()
    made = [c for c in (retail(), distributor(), garments(), restaurant()) if c]
    kpi.send_email = notify_send
    print(f"\nDone in {(dt.datetime.now() - started).seconds} s. Password for every login: {PASSWORD}")
    for co in made:
        print(f"\n{co.name}: {co.files} files")
        print("  " + ", ".join(f"{u}@{co.domain}" for u in ["admin", *co.users]))


if __name__ == "__main__":
    main()
