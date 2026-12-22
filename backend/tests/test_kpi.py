"""KPIs: values per branch and in total, missing data never 0, threshold alerts once, versions, permissions."""
import datetime as dt
import os
import tempfile
import unittest
from unittest import mock

from tests.helpers import fresh_db, reset_pool

DAY = dt.date(2026, 12, 10)


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "KPI Co", "admin@kp.test", "password-kp-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class Kpis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": "admin@kp.test",
                                                                       "password": "password-kp-123"}).json()["token"]}
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h,
                                                      json={"code": totp(secret)}).json()["token"]}
        cls.b = {k: c.post("/branches", headers=cls.h, json={"code": k, "name": k}).json()["id"] for k in ("K1", "K2", "K3")}
        c.post("/report-types", headers=cls.h, json={"code": "sales", "name": "Sales", "cutoff": "23:00", "fields": [
            {"name": "sku", "type": "text", "required": True}, {"name": "qty", "type": "integer"},
            {"name": "amount", "type": "number", "required": True}]})
        for k in cls.b:
            c.post("/mappings", headers=cls.h, json={"branch_id": cls.b[k], "report_type": "sales", "header_row": 1,
                                                     "columns": {"sku": "sku", "qty": "qty", "amount": "amount"}})
        c.post("/masters/targets/upload", headers=cls.h,
               files={"file": ("t.csv", b"Branch code,Month,Target amount\nK1,2026-12,3100000\n")})
        for k, text in (("K1", "sku,qty,amount\nA,2,600\nB,3,400\n"), ("K2", "sku,qty,amount\nA,1,50\n"),
                        ("K3", "sku,qty,amount\nA,1,\n")):  # K3 is rejected: no value, never 0
            c.post("/submissions", headers=cls.h, files={"file": ("s.csv", text.encode())},
                   data={"report_type": "sales", "business_date": str(DAY), "branch_id": cls.b[k]})
        for body in ({"code": "daily_sales", "name": "Daily sales", "report_type": "sales", "field": "amount", "agg": "sum", "unit": "Tk"},
                     {"code": "lines", "name": "Lines sold", "report_type": "sales", "agg": "count"},
                     {"code": "avg_line", "name": "Average line value", "report_type": "sales", "field": "amount", "agg": "avg"},
                     {"code": "target_ach", "name": "MTD target achievement", "report_type": "sales", "field": "amount",
                      "agg": "achievement", "unit": "%"}):
            r = c.post("/kpis", headers=cls.h, json=body)
            assert r.status_code == 201, r.text
        for email, role in (("view@kp.test", "viewer"), ("mis@kp.test", "mis_officer")):
            c.post("/users", headers=cls.h, json={"email": email, "password": "long-pass-123", "role": role})
        c.post("/users", headers=cls.h, json={"email": "sub@kp.test", "password": "long-pass-123", "role": "submitter",
                                              "branch_id": cls.b["K1"]})
        login = lambda e: {"Authorization": "Bearer " + c.post("/auth/login", json={"email": e, "password": "long-pass-123"}).json()["token"]}
        cls.viewer, cls.mis, cls.sub = login("view@kp.test"), login("mis@kp.test"), login("sub@kp.test")

    def values(self, headers=None):
        r = self.c.get("/kpis/values", headers=headers or self.h, params={"business_date": str(DAY)})
        self.assertEqual(r.status_code, 200, r.text)
        return {k["code"]: k for k in r.json()}

    def test_values(self):
        v = self.values(self.viewer)
        by = lambda code: {b["branch_code"]: b["value"] for b in v[code]["branches"]}
        self.assertEqual(by("daily_sales"), {"K1": "1000", "K2": "50", "K3": None})
        self.assertEqual(v["daily_sales"]["total"], "1050")
        self.assertEqual((by("lines"), v["lines"]["total"]), ({"K1": "2", "K2": "1", "K3": None}, "3"))
        self.assertEqual((by("avg_line"), v["avg_line"]["total"]), ({"K1": "500", "K2": "50", "K3": None}, "350"))
        self.assertEqual((by("target_ach")["K1"], by("target_ach")["K2"], v["target_ach"]["total"]), ("0.1", None, "0.1"))
        self.assertEqual({b["branch_code"]: b["status"] for b in v["daily_sales"]["branches"]}["K3"], "not_accepted")

    def test_alerts_once_and_permissions(self):
        add = lambda body: self.c.post("/kpis/thresholds", headers=self.h, json=body)
        self.assertEqual(add({"kpi_code": "nope", "op": "<", "value": 1}).status_code, 422)
        self.assertEqual(add({"kpi_code": "daily_sales", "op": "<", "value": 1, "notify": ["x@y\nBcc:z"]}).status_code, 422)
        low = add({"kpi_code": "daily_sales", "op": "<", "value": "100", "notify": ["ops@kp.test"]}).json()["id"]
        add({"kpi_code": "daily_sales", "op": ">=", "value": "1000", "scope": "total", "severity": "critical",
             "notify": ["ceo@kp.test"]})
        with mock.patch("app.kpi.send_email", return_value=False) as send:
            self.assertEqual(self.c.post("/kpis/check", headers=self.mis, json={"business_date": str(DAY)}).json()["new_alerts"], 2)
            self.assertEqual(self.c.post("/kpis/check", headers=self.mis, json={"business_date": str(DAY)}).json()["new_alerts"], 0)
        self.assertEqual(send.call_count, 2)  # one email per threshold, and none on the second check
        self.assertIn("K2: 50 Tk (< 100)", send.call_args_list[0].args[2] + send.call_args_list[1].args[2])
        alerts = self.c.get("/kpis/alerts", headers=self.viewer, params={"business_date": str(DAY)}).json()
        self.assertEqual([(a["branch_code"], a["severity"]) for a in alerts], [("TOTAL", "critical"), ("K2", "warn")])
        v = self.values()["daily_sales"]
        self.assertEqual(({b["branch_code"]: b["alert"] for b in v["branches"]}["K2"], v["total_alert"]), ("warn", "critical"))

        self.c.patch(f"/kpis/thresholds/{low}", headers=self.h, json={"active": False})
        self.assertIsNone({b["branch_code"]: b["alert"] for b in self.values()["daily_sales"]["branches"]}["K2"])
        self.assertEqual(self.c.post("/kpis/check", headers=self.viewer, json={"business_date": str(DAY)}).status_code, 403)
        self.assertEqual(self.c.get("/kpis/values", headers=self.sub, params={"business_date": str(DAY)}).status_code, 403)

    def test_versions_and_validation(self):
        self.assertEqual(self.c.post("/kpis", headers=self.h, json={"code": "bad", "name": "x", "report_type": "sales",
                                                                    "field": "sku", "agg": "sum"}).status_code, 422)
        r = self.c.post("/kpis", headers=self.h, json={"code": "lines", "name": "Lines sold (renamed)",
                                                       "report_type": "sales", "agg": "count"})
        self.assertEqual(r.json()["version"], 2)
        self.assertEqual([v["version"] for v in self.c.get("/kpis/lines/versions", headers=self.h).json()], [2, 1])
        self.assertEqual(next(k for k in self.c.get("/kpis", headers=self.h).json() if k["code"] == "lines")["name"],
                         "Lines sold (renamed)")

    def test_job(self):
        from app.jobs import kpi_alerts
        self.c.post("/kpis/thresholds", headers=self.h, json={"kpi_code": "avg_line", "op": ">", "value": "400"})
        found = [a for a in kpi_alerts(DAY) if a["kpi"] == "avg_line"]
        self.assertEqual([a["branch"] for a in found], ["K1"])
        self.assertEqual([a for a in kpi_alerts(DAY) if a["kpi"] == "avg_line"], [])


if __name__ == "__main__":
    unittest.main()
