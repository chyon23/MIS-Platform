"""Month close, the selling-day calendar in target pacing, and party dues ageing."""
import os
import tempfile
import unittest

import psycopg2

from tests.helpers import fresh_db, reset_pool


def setUpModule():
    global STORAGE, OWNER
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    OWNER = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(OWNER, "Cal Co", "admin@cal.test", "password-cal-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class CalendarAndDues(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        login = lambda e, p: {"Authorization": "Bearer " + c.post("/auth/login", json={"email": e, "password": p}).json()["token"]}
        h = login("admin@cal.test", "password-cal-123")
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        cls.b = {k: c.post("/branches", headers=cls.h, json={"code": k, "name": k}).json()["id"] for k in ("D1", "D2")}
        assert c.post("/models/distributor", headers=cls.h).status_code == 200
        c.post("/users", headers=cls.h, json={"email": "dsr@cal.test", "password": "long-pass-123", "role": "submitter",
                                              "branch_id": cls.b["D1"]})
        cls.sub = login("dsr@cal.test", "long-pass-123")
        with psycopg2.connect(OWNER) as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM tenants WHERE name = 'Cal Co'")
            cls.tenant = cur.fetchone()[0]

    def send(self, rt, day, rows, headers=None, branch=None):
        body = {"report_type": rt, "business_date": day, "rows": rows}
        if branch:
            body["branch_id"] = self.b[branch]
        return self.c.post("/chat/submit", headers=headers or self.sub, json=body)

    def test_month_close(self):
        self.assertEqual(self.c.put("/setup/period-close", headers=self.h, json={"closed_through": "2099-01-01"}).status_code, 422)
        self.assertEqual(self.c.put("/setup/period-close", headers=self.h, json={"closed_through": "2026-11-30"}).status_code, 200)
        r = self.send("dsr_sales", "2026-11-20", [{"dsr": "Rasel", "amount": "5000"}])
        self.assertEqual(r.status_code, 422)
        self.assertIn("closed", r.json()["detail"])
        self.assertEqual(self.send("dsr_sales", "2026-12-01", [{"dsr": "Rasel", "amount": "5000"}]).status_code, 201)
        r = self.send("dsr_sales", "2026-11-20", [{"dsr": "Rasel", "amount": "5000"}], self.h, "D1")  # MIS may
        self.assertEqual(r.status_code, 201, r.text)
        audit = self.c.get("/audit", headers=self.h).json()
        rows = audit["rows"] if isinstance(audit, dict) else audit
        self.assertTrue(any(a["action"] == "submission.received" and a["details"].get("closed_period") for a in rows))
        self.c.put("/setup/period-close", headers=self.h, json={"closed_through": None})
        self.assertEqual(self.send("dsr_sales", "2026-11-21", [{"dsr": "Rasel", "amount": "5000"}]).status_code, 201)

    def test_selling_days_in_pacing(self):
        from app.db import tx
        from app.reports import sales_flash
        # October 2026: Fridays off and one holiday (20th) leave 25 selling days; by the 10th, 8 of them have passed
        r = self.c.put("/setup/calendar", headers=self.h, json={"weekly_off": [5], "holidays": [{"day": "2026-10-20",
                                                                                              "name": "Puja"}]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.c.get("/setup/calendar", headers=self.h).json()["weekly_off"], [5])
        self.c.post("/masters/targets/upload", headers=self.h,
                    files={"file": ("t.csv", b"Branch code,Month,Target amount\nD1,2026-10,2500000\n")})
        self.assertEqual(self.send("dsr_sales", "2026-10-10", [{"dsr": "Rasel", "amount": "400000"}]).status_code, 201)
        with tx(self.tenant) as cur:
            s = sales_flash(cur, "dsr_sales", __import__("datetime").date(2026, 10, 10))["summary"]
        d1 = next(r for r in s["rows"] if r["branch_code"] == "D1")
        self.assertEqual((s["selling_days"], s["selling_days_elapsed"]), (25, 8))
        self.assertEqual((d1["mtd_target"], d1["achievement_pct"]), ("800000.00", "50.0"))
        self.assertEqual(d1["need_per_day"], "123529.41")  # (2,500,000 - 400,000) over the 17 selling days left
        self.c.put("/setup/calendar", headers=self.h, json={"weekly_off": [], "holidays": []})

    def test_dues_ageing(self):
        day = "2026-12-20"
        rows = [{"party": "Janata Store", "invoice_no": "INV-1", "invoice_date": "2026-12-10", "dsr": "Rasel", "due_amount": "1000"},
                {"party": "Janata Store", "invoice_no": "INV-2", "invoice_date": "2026-11-05", "dsr": "Rasel", "due_amount": "2000"},
                {"party": "Mayer Doa", "invoice_no": "INV-3", "invoice_date": "2026-08-01", "dsr": "Kamal", "due_amount": "500"}]
        self.assertEqual(self.send("party_dues", day, rows).json()["processing"], "accepted")
        r = self.send("party_dues", "2026-12-01", [{"party": "Old", "invoice_no": "X", "invoice_date": "2026-11-01",
                                                    "due_amount": "9"}], self.h, "D2")
        self.assertEqual(r.status_code, 201, r.text)
        a = self.c.get("/dues/ageing", headers=self.h, params={"as_of": day}).json()
        self.assertEqual(a["total"], {"d0_30": "1000.00", "d31_60": "2000.00", "d61_90": "0.00", "d90_plus": "500.00",
                                      "total": "3500.00"})
        self.assertEqual(a["stale"], [{"branch": "D2", "as_of": "2026-12-01"}])  # 19 days old: not mixed in
        self.assertEqual([p["party"] for p in a["parties"]], ["Mayer Doa", "Janata Store"])  # 90+ first
        self.assertEqual([(x["dsr"], x["overdue"], x["oldest_days"]) for x in a["dsrs"]],
                         [("Rasel", "2000.00", 45), ("Kamal", "500.00", 141)])
        self.assertEqual(self.c.get("/dues/ageing", headers=self.sub).status_code, 403)  # submitters don't read it


if __name__ == "__main__":
    unittest.main()
