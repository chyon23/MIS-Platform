"""Area managers: a viewer limited to some branches sees only those, everywhere, including totals and alerts."""
import datetime as dt
import os
import tempfile
import unittest

from tests.helpers import fresh_db, reset_pool

DAY = dt.date(2026, 12, 10)


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Scope Co", "admin@sc.test", "password-sc-123")
    bootstrap.create_tenant(owner, "Else Co", "admin@el.test", "password-el-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


def mfa_login(c, email, password):
    from app.security import totp
    h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": email, "password": password}).json()["token"]}
    secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
    return {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}


class Scope(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        c = cls.c = TestClient(app)
        h = cls.h = mfa_login(c, "admin@sc.test", "password-sc-123")
        cls.b = {k: c.post("/branches", headers=h, json={"code": k, "name": k}).json()["id"] for k in ("S1", "S2", "S3")}
        c.post("/report-types", headers=h, json={"code": "sales", "name": "Sales", "cutoff": "23:00", "fields": [
            {"name": "sku", "type": "text", "required": True}, {"name": "amount", "type": "number", "required": True}]})
        for k, amount in (("S1", 100), ("S2", 900)):  # S3 sends nothing
            c.post("/mappings", headers=h, json={"branch_id": cls.b[k], "report_type": "sales", "header_row": 1,
                                                 "columns": {"sku": "sku", "amount": "amount"}})
            c.post("/submissions", headers=h, files={"file": ("s.csv", f"sku,amount\nA,{amount}\n".encode())},
                   data={"report_type": "sales", "business_date": str(DAY), "branch_id": cls.b[k]})
        c.post("/masters/targets/upload", headers=h,
               files={"file": ("t.csv", b"Branch code,Month,Target amount\nS1,2026-12,2000\nS2,2026-12,9000\n")})
        for body in ({"code": "sales_sum", "name": "Sales", "report_type": "sales", "field": "amount", "agg": "sum"},
                     {"code": "ach", "name": "Achievement", "report_type": "sales", "field": "amount", "agg": "achievement"}):
            assert c.post("/kpis", headers=h, json=body).status_code == 201
        for th in ({"kpi_code": "sales_sum", "op": ">", "value": "50", "scope": "branch", "severity": "warn"},
                   {"kpi_code": "sales_sum", "op": ">", "value": "500", "scope": "total", "severity": "critical"}):
            assert c.post("/kpis/thresholds", headers=h, json=th).status_code == 201, th
        c.post("/kpis/check", headers=h, json={"business_date": str(DAY)})
        r = c.post("/users", headers=h, json={"email": "area@sc.test", "password": "long-pass-123", "role": "viewer",
                                              "branch_scope": [cls.b["S1"], cls.b["S3"]]})
        assert r.status_code == 201, r.text
        cls.area_id = r.json()["id"]
        c.post("/users", headers=h, json={"email": "all@sc.test", "password": "long-pass-123", "role": "viewer"})
        login = lambda e: {"Authorization": "Bearer " + c.post("/auth/login", json={"email": e, "password": "long-pass-123"}).json()["token"]}
        cls.area, cls.all = login("area@sc.test"), login("all@sc.test")

    def kpis(self, headers):
        return {k["code"]: k for k in self.c.get("/kpis/values", headers=headers, params={"business_date": str(DAY)}).json()}

    def test_status_board_and_branches(self):
        board = self.c.get("/status", headers=self.area, params={"report_type": "sales", "date": str(DAY)}).json()
        self.assertEqual(sorted(b["branch_code"] for b in board["branches"]), ["S1", "S3"])
        self.assertEqual(sorted(b["code"] for b in self.c.get("/branches", headers=self.area).json()), ["S1", "S3"])

    def test_totals_cover_only_their_branches(self):
        mine, everyone = self.kpis(self.area), self.kpis(self.all)
        self.assertEqual({b["branch_code"]: b["value"] for b in mine["sales_sum"]["branches"]}, {"S1": "100", "S3": None})
        self.assertEqual(mine["sales_sum"]["total"], "100")  # not the company's 1000
        self.assertEqual(everyone["sales_sum"]["total"], "1000")
        self.assertEqual(mine["ach"]["total"], "15.5")  # 100 / (2000 x 10/31 days): S2's sales and target not mixed in
        self.assertEqual(everyone["ach"]["total"], "28.2")  # 1000 / (11000 x 10/31), one decimal
        trend = {k["code"]: k for k in self.c.get("/kpis/trend", headers=self.area, params={"end": str(DAY), "days": 2}).json()}
        self.assertEqual(sorted(trend["sales_sum"]["branches"]), ["S1", "S3"])

    def test_alerts_hide_company_total_and_other_branches(self):
        mine = self.c.get("/kpis/alerts", headers=self.area, params={"business_date": str(DAY)}).json()
        everyone = self.c.get("/kpis/alerts", headers=self.all, params={"business_date": str(DAY)}).json()
        self.assertEqual(sorted(a["branch_code"] for a in everyone), ["S1", "S2", "TOTAL"])
        self.assertEqual([a["branch_code"] for a in mine], ["S1"])

    def test_database_enforces_it(self):
        from app.db import tx
        with tx() as cur:
            cur.execute("SELECT tenant_id FROM users WHERE email = 'area@sc.test'")
        tenant = self.c.get("/me", headers=self.area).json()["tenant_id"]
        with tx(tenant, self.area_id) as cur:  # raw SQL as that user: no API filter involved
            cur.execute("SELECT count(*) AS n FROM submission_rows")
            self.assertEqual(cur.fetchone()["n"], 1)
            cur.execute("SELECT count(*) AS n FROM targets")
            self.assertEqual(cur.fetchone()["n"], 1)
            cur.execute("SELECT count(*) AS n FROM report_runs")
            self.assertEqual(cur.fetchone()["n"], 0)
        with tx(tenant) as cur:  # jobs (no user) still see everything
            cur.execute("SELECT count(*) AS n FROM submission_rows")
            self.assertEqual(cur.fetchone()["n"], 2)

    def test_rules_for_setting_a_scope(self):
        c, h = self.c, self.h
        bad = c.post("/users", headers=h, json={"email": "x@sc.test", "password": "long-pass-123", "role": "approver",
                                               "branch_scope": [self.b["S1"]]})
        self.assertEqual(bad.status_code, 422)
        other = mfa_login(c, "admin@el.test", "password-el-123")
        foreign = c.post("/branches", headers=other, json={"code": "E1", "name": "E1"}).json()["id"]
        bad = c.post("/users", headers=h, json={"email": "y@sc.test", "password": "long-pass-123", "role": "viewer",
                                               "branch_scope": [foreign]})
        self.assertEqual(bad.status_code, 422)  # another company's branch
        uid = c.post("/users", headers=h, json={"email": "z@sc.test", "password": "long-pass-123", "role": "viewer",
                                               "branch_scope": [self.b["S2"]]}).json()["id"]
        c.patch(f"/users/{uid}", headers=h, json={"role": "mis_officer"})
        users = {u["email"]: u for u in c.get("/users", headers=h).json()}
        self.assertIsNone(users["z@sc.test"]["branch_scope"])  # changing the role drops the scope
        self.assertEqual(users["area@sc.test"]["scope_codes"], ["S1", "S3"])
        c.patch(f"/users/{uid}", headers=h, json={"role": "viewer", "branch_scope": None})
        self.assertIsNone({u["email"]: u for u in c.get("/users", headers=h).json()}["z@sc.test"]["branch_scope"])


if __name__ == "__main__":
    unittest.main()
