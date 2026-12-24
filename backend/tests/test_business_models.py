"""Business MIS models: applying each, the 'per' calculation, and the daily summary report."""
import datetime as dt
import io
import os
import tempfile
import unittest

from python_calamine import CalamineWorkbook

from tests.helpers import fresh_db, reset_pool

DAY = dt.date(2026, 12, 10)


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    os.environ.pop("PDF_RENDERER_URL", None)
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Model Co", "admin@md.test", "password-md-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class Models(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": "admin@md.test",
                                                                       "password": "password-md-123"}).json()["token"]}
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        cls.b = {k: c.post("/branches", headers=cls.h, json={"code": k, "name": k}).json()["id"] for k in ("R1", "R2", "R3")}
        for key in ("retail", "distributor", "garments", "restaurant"):
            r = c.post(f"/models/{key}", headers=cls.h)
            assert r.status_code == 200, r.text
        cols = ["bills", "covers", "net_sales", "discount", "food_cost", "wastage"]
        for k in ("R1", "R2"):
            c.post("/mappings", headers=cls.h, json={"branch_id": cls.b[k], "report_type": "outlet_day", "header_row": 1,
                                                     "columns": {f: f for f in cols}})
        for k, line in (("R1", "100,180,50000,1000,15000,600"), ("R2", "300,420,90000,0,36000,1800")):
            r = c.post("/submissions", headers=cls.h, files={"file": ("d.csv", (",".join(cols) + "\n" + line + "\n").encode())},
                       data={"report_type": "outlet_day", "business_date": str(DAY), "branch_id": cls.b[k]})
            assert r.json()["processing"] == "accepted", r.text

    def test_catalog(self):
        models = {m["key"]: m for m in self.c.get("/models", headers=self.h).json()}
        self.assertEqual(sorted(models), ["distributor", "garments", "restaurant", "retail"])
        self.assertTrue(all(m["applied"] for m in models.values()))
        self.assertEqual(self.c.post("/models/retail", headers=self.h).json()["created"], [])  # never twice
        self.assertEqual(self.c.post("/models/nope", headers=self.h).status_code, 404)

    def test_shared_and_head_office_report_types(self):
        types = {t["code"]: t for t in self.c.get("/report-types", headers=self.h).json()}
        self.assertIn("stock", types)  # retail and distributor share it, created once
        board = self.c.get("/status", headers=self.h, params={"report_type": "bank", "date": str(DAY)}).json()
        self.assertEqual(board["branches"], [])  # head-office report: no branch expected until the admin picks one
        defs = self.c.get("/recon/defs", headers=self.h).json()
        self.assertEqual([d["code"] for d in defs], ["store_cash_vs_bank"])

    def test_per_and_ratio(self):
        v = {k["code"]: k for k in self.c.get("/kpis/values", headers=self.h, params={"business_date": str(DAY)}).json()}
        self.assertEqual(v["outlet_avg_check"]["total"], "350")  # 140,000 / 400 bills (per, no x100)
        self.assertEqual({b["branch_code"]: b["value"] for b in v["outlet_avg_check"]["branches"]},
                         {"R1": "500", "R2": "300", "R3": None})
        self.assertEqual(v["outlet_food_cost_pct"]["total"], "36.4286")  # 51,000 / 140,000 x 100, weighted
        self.assertEqual(v["outlet_wastage_pct"]["total"], "4.7059")  # 2,400 / 51,000 x 100

    def test_daily_summary_report(self):
        r = self.c.post("/reports/runs", headers=self.h,
                        json={"report_type": "outlet_day", "business_date": str(DAY), "template": "daily_summary"})
        self.assertEqual(r.status_code, 201, r.text)
        run = next(x for x in self.c.get("/reports/runs", headers=self.h,
                                        params={"report_type": "outlet_day", "business_date": str(DAY)}).json())
        s = run["summary"]
        self.assertEqual((s["branches_reported"], s["branches_total"]), (2, 3))
        self.assertEqual(s["total"]["outlet_sales"], "140000")
        r3 = next(x for x in s["rows"] if x["branch_code"] == "R3")
        self.assertEqual((r3["day_status"], r3["outlet_sales"]), ("missing", None))  # never 0
        data = self.c.get(f"/reports/runs/{run['id']}/file", headers=self.h).content
        sheet = CalamineWorkbook.from_filelike(io.BytesIO(data)).get_sheet_by_name("Summary").to_python()
        flat = [str(c) for row in sheet for c in row]
        self.assertIn("MISSING", flat)
        self.assertIn("TOTAL", flat)
        bad = self.c.post("/reports/runs", headers=self.h,
                          json={"report_type": "bank", "business_date": str(DAY), "template": "daily_summary"})
        self.assertEqual(bad.status_code, 422)  # no KPIs on that report type

    def test_per_kpi_from_the_form(self):
        r = self.c.post("/kpis", headers=self.h, json={"code": "units_per_bill", "name": "Covers per bill",
                                                       "report_type": "outlet_day", "field": "covers", "agg": "per",
                                                       "denominator": "bills"})
        self.assertEqual(r.status_code, 201, r.text)
        bad = self.c.post("/kpis", headers=self.h, json={"code": "x", "name": "x", "report_type": "outlet_day",
                                                         "field": "covers", "agg": "per", "denominator": "nope"})
        self.assertEqual(bad.status_code, 422)


if __name__ == "__main__":
    unittest.main()
