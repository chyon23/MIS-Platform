"""Field operations by rule: missing DSRs, beat plan vs check-ins, cash in hand, exceptions, scheme claim, expiry
and returns, and the model adding new optional fields to a company that already has it."""
import datetime as dt
import os
import tempfile
import unittest

import psycopg2

from tests.helpers import fresh_db, reset_pool

TODAY = dt.datetime.now(dt.timezone(dt.timedelta(hours=6))).date()
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def setUpModule():
    global STORAGE, OWNER
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    OWNER = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(OWNER, "Ops Co", "admin@ops.test", "password-op-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


def owner_sql(sql, args=()):
    with psycopg2.connect(OWNER) as conn, conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall() if cur.description else None


class FieldOps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        login = lambda e, p: {"Authorization": "Bearer " + c.post("/auth/login", json={"email": e, "password": p}).json()["token"]}
        h = login("admin@ops.test", "password-op-123")
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        cls.branch = c.post("/branches", headers=cls.h, json={"code": "OP1", "name": "Ops depot"}).json()["id"]
        assert c.post("/models/distributor", headers=cls.h).status_code == 200
        c.post("/masters/skus/upload", headers=cls.h, files={"file": ("s.csv", b"Code,Name,Unit price\nCK250,Coke 250ml,480\nSP250,Sprite 250ml,400\n")})
        c.post("/users", headers=cls.h, json={"email": "dsr@ops.test", "password": "long-pass-123", "role": "submitter",
                                              "branch_id": cls.branch})
        cls.sub = login("dsr@ops.test", "long-pass-123")

    def send(self, rt, day, rows):
        r = self.c.post("/chat/submit", headers=self.h, json={"branch_id": self.branch, "report_type": rt,
                                                               "business_date": str(day), "rows": rows})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["processing"], "accepted", r.text)

    def upload(self, kind, csv):
        r = self.c.post(f"/masters/{kind}/upload", headers=self.h, files={"file": (f"{kind}.csv", csv.encode())}).json()
        self.assertTrue(r["saved"], r)

    def memo(self, day, memo, party, sku, qty, dsr="Rasel", free=""):
        self.send("order_memo", day, [{"memo_no": memo, "line_no": "1", "dsr": dsr, "party": party, "sku": sku,
                                       "qty": str(qty), "rate": "100", "amount": str(qty * 100), "free_qty": str(free)}])

    def test_1_missing_dsrs_and_reminder(self):
        self.send("dsr_sales", TODAY - dt.timedelta(days=3), [{"dsr": "Mitu", "amount": "100"}, {"dsr": "Kamal", "amount": "100"}])
        self.send("dsr_sales", TODAY, [{"dsr": "mitu", "amount": "100"}])
        self.upload("dsr_targets", f"Branch code,DSR,Month,Target amount\nOP1,Jamal,{TODAY:%Y-%m},1000\n")
        missing = self.c.get("/field/missing-dsrs", headers=self.h).json()["missing"]
        self.assertEqual([m["dsr"] for m in missing], ["Jamal", "Kamal"])  # Mitu reported (any case)
        owner_sql("UPDATE report_types SET cutoff = '00:00' WHERE code = 'dsr_sales'")
        from app import jobs
        sent = [x for x in jobs.remind() if "dsrs" in x]
        self.assertEqual((sent[0]["branch"], sent[0]["dsrs"]), ("OP1", ["Jamal", "Kamal"]))
        self.assertFalse([x for x in jobs.remind() if "dsrs" in x])  # once a day

    def test_2_beat_plan_and_checkin(self):
        day = DAY_NAMES[TODAY.weekday()]
        bad = self.c.post("/masters/beat_plans/upload", headers=self.h, files={"file": ("b.csv", b"Branch code,DSR,Day,Party\nOP1,X,Someday,S\n")}).json()
        self.assertEqual(bad["issues"][0]["code"], "not_weekday")
        self.upload("beat_plans", f"Branch code,DSR,Day,Party\nOP1,Beat Boy,{day},Shop A\nOP1,Beat Boy,{day},Shop B\nOP1,Beat Boy,{day},Shop C\n")
        ok = self.c.post("/field/checkin", headers=self.sub, json={"dsr": "Beat Boy", "party": "shop a", "lat": 23.81, "lon": 90.41,
                                                                    "accuracy_m": 15})
        self.assertEqual(ok.status_code, 201, ok.text)
        self.c.post("/field/checkin", headers=self.sub, json={"dsr": "Beat Boy", "party": "Shop D"})  # no location shared
        self.assertEqual(self.c.post("/field/checkin", headers=self.sub, json={"dsr": "Beat Boy", "party": "X", "lat": 200}).status_code, 422)
        self.memo(TODAY, "B-1", "Shop A", "CK250", 1, dsr="Beat Boy")
        row = next(x for x in self.c.get("/field/beat", headers=self.h).json()["dsrs"] if x["dsr"] == "Beat Boy")
        self.assertEqual((row["planned"], row["visited"], row["ordered"]), (3, 1, 1))
        self.assertEqual((row["not_visited"], row["visited_no_order"], row["outside_plan"], row["not_located"]),
                         (["Shop B", "Shop C"], ["Shop D"], ["Shop D"], 1))
        self.assertIn("Beat Boy", self.c.get("/insights/dsrs", headers=self.sub).json())
        today = self.c.get("/field/beat/today", headers=self.sub, params={"dsr": "beat boy"}).json()["shops"]
        self.assertEqual([(s["party"], s["visited"]) for s in today], [("Shop A", True), ("Shop B", False), ("Shop C", False)])

    def test_3_cash_in_hand(self):
        d = lambda n: TODAY - dt.timedelta(days=n)
        self.send("collections", d(5), [{"party": "P1", "amount": "1000", "mode": "cash", "dsr": "Cashy"}])
        self.send("collections", d(2), [{"party": "P2", "amount": "500", "mode": "bKash", "dsr": "Cashy"}])  # not in hand
        self.send("collections", d(1), [{"party": "P3", "amount": "700", "mode": "", "dsr": "Cashy"}])
        self.send("deposits", d(3), [{"dsr": "cashy", "amount": "600", "mode": "bank"}])
        x = next(c for c in self.c.get("/field/cash", headers=self.h).json()["dsrs"] if c["dsr"] == "Cashy")
        self.assertEqual((x["collected"], x["deposited"], x["in_hand"], x["oldest_day"], x["days_held"]),
                         ("1700.00", "600.00", "1100.00", str(d(5)), 5))  # the 600 paid off the oldest 1000 first

    def test_4_exceptions(self):
        for w in range(1, 5):
            self.send("dsr_sales", TODAY - dt.timedelta(weeks=w), [{"dsr": "Dropper", "amount": "10000", "returns": "100"}])
        self.send("dsr_sales", TODAY, [{"dsr": "Dropper", "amount": "5000", "returns": "600"},
                                       {"dsr": "mitu", "amount": "100"}])  # keep test 1's row for today
        old, now = TODAY - dt.timedelta(days=30), TODAY
        self.send("party_dues", old, [{"party": "Risky", "invoice_no": "R-1", "invoice_date": str(old), "due_amount": "5000"}])
        self.send("party_dues", now, [{"party": "Risky", "invoice_no": "R-1", "invoice_date": str(old), "due_amount": "5000"},
                                      {"party": "Risky", "invoice_no": "R-2", "invoice_date": str(now), "due_amount": "4000"}])
        self.memo(TODAY - dt.timedelta(days=45), "R-M1", "Risky", "SP250", 100)
        self.memo(TODAY - dt.timedelta(days=5), "R-M2", "Risky", "SP250", 20)
        items = self.c.get("/field/exceptions", headers=self.h).json()["items"]
        kinds = {(i["kind"], i["who"]) for i in items}
        self.assertIn(("sales_drop", "Dropper"), kinds)
        self.assertIn(("returns_high", "Dropper"), kinds)
        self.assertIn(("shop_risk", "Risky"), kinds)
        drop = next(i for i in items if i["kind"] == "sales_drop")
        self.assertEqual((drop["usual"], drop["change_pct"]), ("10000.00", -50.0))

    def test_5_scheme_claim(self):
        first = TODAY.replace(day=1)
        last = (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        self.upload("schemes", f"Scheme code,Name,SKU,Buy qty,Free qty,From,To,Claim per free unit\n"
                               f"SC1,Buy 10 get 1,CK250,10,1,{first},{last},\n")
        bad = self.c.post("/masters/schemes/upload", headers=self.h, files={"file": ("s.csv", (
            f"Scheme code,Name,SKU,Buy qty,Free qty,From,To\nSC2,x,NOPE,10,1,{first},{last}\n").encode())}).json()
        self.assertFalse(bad["saved"])  # unknown SKU
        self.memo(first, "S-1", "Shop S", "CK250", 25, free=2)   # allows 2, gave 2
        self.memo(first, "S-2", "Shop T", "CK250", 12, free=2)   # allows 1, gave 2: 1 over
        sc = next(s for s in self.c.get("/field/scheme-claim", headers=self.h).json()["schemes"] if s["code"] == "SC1")
        self.assertEqual((sc["allowed"], sc["given"], sc["over_given"], sc["claim_rate"], sc["claim"]),
                         ("3", "4", "1", "480.00", "1440.00"))  # 3 free units claimable at the list price
        x = self.c.get("/field/scheme-claim.xlsx", headers=self.h)
        self.assertEqual(x.status_code, 200)
        self.assertTrue(x.content.startswith(b"PK"))

    def test_6_expiry_and_returns(self):
        self.send("stock_batches", TODAY, [{"sku": "CK250", "batch": "B1", "expiry": str(TODAY + dt.timedelta(days=20)), "qty": "5"},
                                           {"sku": "SP250", "batch": "B2", "expiry": str(TODAY + dt.timedelta(days=200)), "qty": "9"}])
        exp = self.c.get("/field/expiry", headers=self.h).json()["items"]
        self.assertEqual([(e["sku"], e["batch"], e["days_left"]) for e in exp], [("CK250", "B1", 20)])
        self.send("returns", TODAY, [{"party": "A", "sku": "CK250", "batch": "B1", "qty": "2", "reason": "Damage"},
                                     {"party": "B", "sku": "CK250", "batch": "B1", "qty": "1", "reason": "damage"}])
        ret = self.c.get("/field/returns", headers=self.h).json()["items"]
        self.assertEqual([(r["sku"], r["name"], r["reason"], r["qty"], r["shops"]) for r in ret],
                         [("CK250", "Coke 250ml", "damage", "3", 2)])
        self.assertEqual(self.c.get("/field/returns.xlsx", headers=self.h).status_code, 200)

    def test_7_model_adds_new_fields(self):
        owner_sql("UPDATE report_types SET fields = (SELECT jsonb_agg(f) FROM jsonb_array_elements(fields) f"
                  " WHERE f->>'name' <> 'dsr') WHERE code = 'collections'")
        created = self.c.post("/models/distributor", headers=self.h).json()["created"]
        self.assertIn("field:collections.dsr", created)
        self.assertEqual(self.c.post("/models/distributor", headers=self.h).json()["created"], [])

    def test_8_summary_and_retention(self):
        body = self.c.get("/setup/summary/preview", headers=self.h).json()["body"]
        self.assertIn("Cash held 3+ days", body)  # Cashy's money from 5 days ago
        from app import jobs
        self.assertTrue(owner_sql("SELECT 1 FROM visits"))
        jobs.purge_files(dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=200))
        self.assertFalse(owner_sql("SELECT 1 FROM visits"))  # check-ins go with the retention period


if __name__ == "__main__":
    unittest.main()
