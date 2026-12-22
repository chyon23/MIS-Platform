"""Stock position: figures, alerts, Excel/PDF, and the same approval workflow as the sales flash."""
import datetime as dt
import io
import os
import tempfile
import unittest
from unittest import mock

import httpx
from python_calamine import CalamineWorkbook

from tests.helpers import fresh_db, reset_pool

DAY = dt.date(2026, 12, 10)
PREV = DAY - dt.timedelta(days=1)
REAL_RENDERER = os.environ.get("PDF_RENDERER_URL")


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    os.environ["PDF_RENDERER_URL"] = ""  # Excel only here; the real renderer is exercised in test_pdf_renders
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Stock T", "admin@t.test", "password-t-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()
    os.environ["PDF_RENDERER_URL"] = REAL_RENDERER or ""


class Stock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": "admin@t.test",
                                                                       "password": "password-t-123"}).json()["token"]}
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h,
                                                      json={"code": totp(secret)}).json()["token"]}
        c.post("/users", headers=cls.h, json={"email": "mis@t.test", "password": "long-pass-123", "role": "mis_officer"})
        cls.mis = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": "mis@t.test",
                                                                             "password": "long-pass-123"}).json()["token"]}
        cls.b = {code: c.post("/branches", headers=cls.h, json={"code": code, "name": f"Branch {code}"}).json()["id"]
                 for code in ("S1", "S2", "S3", "S4")}
        r = c.post("/masters/skus/upload", headers=cls.h, files={"file": ("s.csv", (
            "Code,Name,Unit price,Reorder level\nP1,Rice,10,5\nP2,Oil,100,\nP3,Salt,,2\n").encode())})
        assert r.json()["saved"], r.text
        c.post("/report-types", headers=cls.h, json={"code": "stock", "name": "Closing stock", "cutoff": "22:00",
                                                     "fields": [{"name": "sku", "type": "text", "required": True},
                                                                {"name": "qty", "type": "number", "required": True}]})
        for code in ("S1", "S2", "S3"):
            c.post("/mappings", headers=cls.h, json={"branch_id": cls.b[code], "report_type": "stock", "header_row": 1,
                                                     "columns": {"sku": "sku", "qty": "qty"}})
        cls.send("S1", PREV, "sku,qty\nP1,10\nP2,1\n")
        cls.send("S1", DAY, "sku,qty\nP1,3\nP1,2\nP2,2\nP3,0\n")  # P1 lines add up to 5 = reorder level: low
        cls.send("S2", DAY, "sku,qty\nP2,-1\nX9,5\n")             # negative stock and an unknown SKU
        cls.send("S3", DAY, "sku,qty\nP1,abc\n")                  # rejected: NOT ACCEPTED
        # S4 sends nothing: MISSING

    @classmethod
    def send(cls, branch, day, text):
        r = cls.c.post("/submissions", headers=cls.h, files={"file": ("s.csv", text.encode())},
                       data={"report_type": "stock", "business_date": str(day), "branch_id": cls.b[branch]})
        assert r.status_code == 201, r.text

    def generate(self, template="stock_position"):
        return self.c.post("/reports/runs", headers=self.mis, json={"report_type": "stock", "business_date": str(DAY),
                                                                    "template": template})

    def test_figures_and_files(self):
        r = self.generate()
        self.assertEqual(r.status_code, 201, r.text)
        run = r.json()
        runs = self.c.get("/reports/runs", headers=self.h, params={"report_type": "stock", "business_date": str(DAY)}).json()
        listed = next(x for x in runs if x["id"] == run["id"])
        self.assertEqual(listed["template"], "stock_position")
        s = listed["summary"]
        rows = {x["branch_code"]: x for x in s["rows"]}
        s1 = rows["S1"]
        self.assertEqual((s1["sku_count"], s1["qty"], s1["value"], s1["unpriced"]), (3, "7.00", "250.00", 1))
        self.assertEqual((s1["low"], s1["zero"], s1["negative"], s1["prev_date"], s1["value_change"]),
                         (1, 1, 0, str(PREV), "50.00"))
        self.assertEqual((rows["S2"]["negative"], rows["S2"]["unknown"], rows["S2"]["value"]), (1, 1, "-100.00"))
        self.assertEqual((rows["S3"]["day_status"], rows["S4"]["day_status"]), ("not_accepted", "missing"))
        self.assertEqual(s["total"], {"qty": "11.00", "value": "150.00", "low": 1, "zero": 1, "negative": 1, "unknown": 1})
        self.assertEqual([(a["branch_code"], a["sku"], a["kind"]) for a in s["alerts"]],
                         [("S2", "P2", "negative"), ("S1", "P3", "zero"), ("S1", "P1", "low")])
        self.assertNotIn("all_alerts", s)

        f = self.c.get(f"/reports/runs/{run['id']}/file", headers=self.h)
        wb = CalamineWorkbook.from_filelike(io.BytesIO(f.content))
        stock = [str(v) for row in wb.get_sheet_by_name("Stock").to_python() for v in row]
        self.assertIn("MISSING", stock)
        self.assertIn("NOT ACCEPTED", stock)
        alerts = wb.get_sheet_by_name("Alerts").to_python()
        self.assertEqual([row[5] for row in alerts[1:]], ["NEGATIVE (check data)", "OUT OF STOCK", "LOW"])
        self.assertEqual(alerts[2][2], "Salt")

    def test_workflow_and_email(self):
        self.assertEqual(self.generate("sales_flash").status_code, 422)  # no amount field in a stock report
        run = self.generate().json()
        self.c.put("/reports/recipients/stock", headers=self.h, json={"emails": ["ops@t.test"]})
        self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/approve", headers=self.h,
                                     json={"sha256": run["sha256"]}).json()["status"], "approved")  # admin, not the maker
        with mock.patch("app.report_runs.send_email", return_value=False) as send:
            self.c.post(f"/reports/runs/{run['id']}/distribute", headers=self.mis)
        body = send.call_args.args[2]
        self.assertIn("Stock value: 150.00", body)
        self.assertIn("Negative (check data): 1", body)

    @unittest.skipUnless(REAL_RENDERER, "PDF renderer not configured")
    def test_pdf_renders(self):
        try:
            httpx.get(f"{REAL_RENDERER}/health", timeout=3)
        except httpx.HTTPError:
            self.skipTest("PDF renderer container not running")
        from app.db import tx
        from app.reports import render_pdf
        from app.stock_report import stock_html, stock_position
        tenant = self.c.get("/me", headers=self.h).json()["tenant_id"]
        with tx(tenant) as cur:
            result = stock_position(cur, "stock", DAY)
        html = stock_html(result["summary"], result["inputs"], 1, dt.datetime.now(dt.timezone.utc), "0" * 64)
        with mock.patch.dict(os.environ, {"PDF_RENDERER_URL": REAL_RENDERER}):
            pdf = render_pdf(html)
        self.assertTrue(pdf.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
