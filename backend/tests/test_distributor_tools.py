"""Distributor tools: target pacing, the DSR leaderboard with its odd-day flag, memo numbers sent twice,
and the monthly MIS pack."""
import datetime as dt
import os
import tempfile
import unittest
from decimal import Decimal

from tests.helpers import fresh_db, reset_pool

MONTH = [dt.date(2026, 11, d) for d in range(1, 31)]
LAST = MONTH[-1]
DSR = "dsr,route,visits,orders,lines,amount,returns\n"


def rafiq(day: dt.date) -> int:
    return 100 if day == LAST else 1000 + (day.day % 3) * 10  # an ordinary month, then one very low day


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    os.environ["PDF_RENDERER_URL"] = ""  # Excel only
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Dist Co", "admin@dist.test", "password-di-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class DistributorTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": "admin@dist.test",
                                                                       "password": "password-di-123"}).json()["token"]}
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        cls.b = {k: c.post("/branches", headers=cls.h, json={"code": k, "name": k}).json()["id"] for k in ("D1", "D2")}
        assert c.post("/models/distributor", headers=cls.h).status_code == 200
        names = ["dsr", "route", "visits", "orders", "lines", "amount", "returns"]
        memo = ["memo_no", "line_no", "party", "sku", "qty", "rate", "amount"]
        for k in cls.b:
            c.post("/mappings", headers=cls.h, json={"branch_id": cls.b[k], "report_type": "dsr_sales", "header_row": 1,
                                                     "columns": {n: n for n in names}})
            c.post("/mappings", headers=cls.h, json={"branch_id": cls.b[k], "report_type": "order_memo", "header_row": 1,
                                                     "columns": {n: n for n in memo}})
        c.post("/masters/targets/upload", headers=cls.h,
               files={"file": ("t.csv", b"Branch code,Month,Target amount\nD1,2026-11,60000\n")})
        for day in MONTH:
            cls.send("D1", "dsr_sales", day, DSR + f"Rafiq,R1,40,30,60,{rafiq(day)},0\nKamal,R2,40,20,30,500,0\n")

    @classmethod
    def send(cls, branch, report, day, text):
        r = cls.c.post("/submissions", headers=cls.h, files={"file": ("f.csv", text.encode())},
                       data={"report_type": report, "business_date": str(day), "branch_id": cls.b[branch]})
        assert r.status_code == 201, r.text
        return r.json()

    def test_pacing(self):
        day = dt.date(2026, 11, 20)
        v = next(k for k in self.c.get("/kpis/values", headers=self.h, params={"business_date": str(day)}).json()
                 if k["code"] == "dsr_target")
        mtd = sum(Decimal(rafiq(d) + 500) for d in MONTH[:20])
        self.assertEqual(Decimal(v["pacing"]["projected"]), (mtd * 30 / 20).quantize(Decimal("0.01")))
        self.assertEqual(Decimal(v["pacing"]["need_per_day"]), ((60000 - mtd) / 10).quantize(Decimal("0.01")))
        self.assertEqual(v["pacing"]["days_left"], 10)
        self.assertIsNone(next(k for k in self.c.get("/kpis/values", headers=self.h, params={"business_date": str(day)}).json()
                               if k["code"] == "dsr_sales")["pacing"])  # only target KPIs have a pace

    def test_people_ranking(self):
        r = self.c.get("/ranking/people", headers=self.h, params={"end": str(LAST), "days": 30}).json()
        self.assertEqual(r["report_type"], "dsr_sales")
        top, second = r["people"]
        self.assertEqual((top["name"], top["rank"], top["days"], second["name"]), ("Rafiq", 1, 30, "Kamal"))
        self.assertEqual(Decimal(top["amount"]), sum(Decimal(rafiq(d)) for d in MONTH))
        self.assertEqual((top["strike_rate"], top["lines_per_call"]), (75.0, 2.0))
        self.assertEqual((top["last_day"], top["signal"]["direction"]), ("100", "low"))  # far below his usual day
        self.assertIsNone(second["signal"])                                            # Kamal's day is ordinary

    def test_memo_sent_twice(self):
        memo = "memo_no,line_no,party,sku,qty,rate,amount\nM-77,1,Janata,S100,2,45,90\n"
        first = self.send("D1", "order_memo", dt.date(2026, 11, 10), memo)
        self.assertNotIn("seen_before", [i["code"] for i in first["issues"]])
        fixed = self.send("D1", "order_memo", dt.date(2026, 11, 10), memo)  # a corrected resubmission of the same day
        self.assertNotIn("seen_before", [i["code"] for i in fixed["issues"]])
        again = self.send("D2", "order_memo", dt.date(2026, 11, 11), memo)
        self.assertEqual(again["processing"], "accepted")  # a warning, not a block
        seen = next(i for i in again["issues"] if i["code"] == "seen_before")
        self.assertEqual((seen["value"], seen["date"], seen["branch"]), ("M-77", "2026-11-10", "D1"))

    def test_monthly_pack(self):
        r = self.c.post("/reports/runs", headers=self.h, json={"report_type": "dsr_sales", "business_date": str(LAST),
                                                                "template": "monthly_pack"})
        self.assertEqual(r.status_code, 201, r.text)
        run = next(x for x in self.c.get("/reports/runs", headers=self.h,
                                          params={"report_type": "dsr_sales", "business_date": str(LAST)}).json()
                   if x["id"] == r.json()["id"])
        s = run["summary"]
        self.assertEqual((s["month"], s["days_elapsed"], s["people"][0]["name"]), ("November 2026", 30, "Rafiq"))
        d1 = next(x for x in s["rows"] if x["branch_code"] == "D1")
        self.assertEqual((d1["days_reported"], d1["target"]), (30, "60000.00"))
        self.assertEqual({x["code"] for x in s["discipline"]}, {"D1"})  # D2 had nothing expected in November
        xlsx = self.c.get(f"/reports/runs/{run['id']}/file", headers=self.h)
        self.assertTrue(xlsx.content.startswith(b"PK"))


if __name__ == "__main__":
    unittest.main()
