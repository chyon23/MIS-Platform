"""Reconciliation: matching rules, and the explain -> submit -> sign-off workflow (branch sales vs bank deposits)."""
import datetime as dt
import os
import tempfile
import unittest
from decimal import Decimal as D

from app.recon import match
from tests.helpers import fresh_db, reset_pool

DAY = "2026-12-10"


class Engine(unittest.TestCase):
    def kinds(self, left, right, tol_abs="0", tol_pct="0"):
        side = lambda d: {k: [(D(a), {}) for a in v] for k, v in d.items()}
        return {i["branch_code"]: (i["kind"], i["difference"]) for i in match(side(left), side(right), D(tol_abs), D(tol_pct))}

    def test_rules(self):
        got = self.kinds({"A": ["600", "400"], "B": ["500"], "C": ["900"], "E": ["300"], "F": ["100"]},
                         {"A": ["1000"], "B": ["499.50"], "C": ["400", "500"], "E": ["250"], "G": ["75"]}, tol_abs="1")
        self.assertEqual(got, {"A": ("exact", D(0)), "B": ("tolerance", D("-0.50")), "C": ("group", D(0)),
                               "E": ("difference", D(-50)), "F": ("left_only", D(-100)), "G": ("right_only", D(75))})

    def test_percent_tolerance_uses_the_larger_limit(self):
        self.assertEqual(self.kinds({"A": ["10000"]}, {"A": ["10040"]}, tol_abs="1", tol_pct="0.5"),
                         {"A": ("tolerance", D(40))})  # 0.5% of 10,000 = 50 > 1
        self.assertEqual(self.kinds({"A": ["10000"]}, {"A": ["10060"]}, tol_abs="1", tol_pct="0.5")["A"][0], "difference")


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Recon K", "admin@k.test", "password-k-123")
    bootstrap.create_tenant(owner, "Other L", "admin@l.test", "password-l-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        cls.totp = staticmethod(totp)
        cls.admin = cls.mfa("admin@k.test", "password-k-123")
        cls.other = cls.mfa("admin@l.test", "password-l-123")
        c.post("/users", headers=cls.admin, json={"email": "mis@k.test", "password": "long-pass-123", "role": "mis_officer"})
        c.post("/users", headers=cls.admin, json={"email": "appr@k.test", "password": "long-pass-123", "role": "approver"})
        cls.mis = cls.login("mis@k.test", "long-pass-123")
        cls.appr = cls.mfa("appr@k.test", "long-pass-123")
        cls.b = {k: c.post("/branches", headers=cls.admin, json={"code": k, "name": k}).json()["id"]
                 for k in ("R1", "R2", "R3", "R4", "R5", "HQ")}
        c.post("/report-types", headers=cls.admin, json={"code": "sales", "name": "Sales", "cutoff": "23:00", "fields": [
            {"name": "sku", "type": "text", "required": True}, {"name": "amount", "type": "number", "required": True}]})
        c.post("/report-types", headers=cls.admin, json={"code": "bank", "name": "Bank deposits", "cutoff": "23:00", "fields": [
            {"name": "branch", "type": "text", "required": True}, {"name": "ref", "type": "text"},
            {"name": "amount", "type": "number", "required": True}]})
        for code in ("R1", "R2", "R3", "R4", "R5"):
            c.post("/mappings", headers=cls.admin, json={"branch_id": cls.b[code], "report_type": "sales", "header_row": 1,
                                                         "columns": {"sku": "sku", "amount": "amount"}})
        c.post("/mappings", headers=cls.admin, json={"branch_id": cls.b["HQ"], "report_type": "bank", "header_row": 1,
                                                     "columns": {"branch": "branch", "ref": "ref", "amount": "amount"}})
        for code, text in (("R1", "sku,amount\nA,600\nB,400\n"), ("R2", "sku,amount\nA,500\n"), ("R3", "sku,amount\nA,900\n"),
                           ("R4", "sku,amount\nA,300\n"), ("R5", "sku,amount\nA,100\n")):
            cls.send(code, "sales", text)
        # One bank export for all branches, uploaded by head office; r1 in lower case still matches R1.
        cls.send("HQ", "bank", "branch,ref,amount\nr1,DEP-1,1000\nR2,DEP-2,499.50\nR3,DEP-3,400\nR3,DEP-4,500\n"
                               "R4,DEP-5,250\nR9,DEP-6,75\n")
        r = c.post("/recon/defs", headers=cls.mis, json={
            "code": "sales_vs_bank", "name": "Sales vs bank deposits", "tolerance_abs": "1",
            "left": {"report_type": "sales", "amount_field": "amount", "label": "Branch sales"},
            "right": {"report_type": "bank", "amount_field": "amount", "branch_field": "branch", "label": "Bank"}})
        assert r.status_code == 201, r.text

    @classmethod
    def login(cls, email, password):
        return {"Authorization": "Bearer " + cls.c.post("/auth/login", json={"email": email, "password": password}).json()["token"]}

    @classmethod
    def mfa(cls, email, password):
        h = cls.login(email, password)
        secret = cls.c.post("/auth/totp/setup", headers=h).json()["secret"]
        return {"Authorization": "Bearer " + cls.c.post("/auth/totp/enable", headers=h,
                                                         json={"code": cls.totp(secret)}).json()["token"]}

    @classmethod
    def send(cls, branch, rt, text):
        r = cls.c.post("/submissions", headers=cls.admin, files={"file": ("f.csv", text.encode())},
                       data={"report_type": rt, "business_date": DAY, "branch_id": cls.b[branch]})
        assert r.status_code == 201 and r.json()["processing"] == "accepted", r.text

    def new_run(self):
        r = self.c.post("/recon/runs", headers=self.mis, json={"recon": "sales_vs_bank", "business_date": DAY})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_full_workflow(self):
        run = self.new_run()
        self.assertEqual(run["summary"]["counts"], {"exact": 1, "tolerance": 1, "group": 1, "difference": 1,
                                                    "left_only": 1, "right_only": 1})
        self.assertEqual((run["summary"]["left_total"], run["summary"]["right_total"]), ("2800.00", "2724.50"))
        items = self.c.get(f"/recon/runs/{run['id']}/items", headers=self.appr).json()
        self.assertEqual([i["kind"] for i in items[:3]], ["difference", "left_only", "right_only"])  # exceptions first
        group = next(i for i in items if i["kind"] == "group")
        self.assertEqual([s["row"] for s in group["sources"]["right"]], [4, 5])  # lineage to the bank file rows

        self.assertEqual(self.c.post(f"/recon/runs/{run['id']}/submit", headers=self.mis).status_code, 422)  # unexplained
        for i in items[:3]:
            self.assertEqual(self.c.post(f"/recon/items/{i['id']}/note", headers=self.mis,
                                         json={"note": f"Checked {i['branch_code']} with the branch"}).status_code, 200)
        self.assertEqual(self.c.post(f"/recon/runs/{run['id']}/submit", headers=self.mis).status_code, 200)
        decide = lambda h, body: self.c.post(f"/recon/runs/{run['id']}/decide", headers=h, json=body)
        self.assertEqual(decide(self.mis, {"decision": "sign_off"}).status_code, 403)    # not an approver
        self.assertEqual(decide(self.appr, {"decision": "return"}).status_code, 422)     # a return needs a reason
        self.assertEqual(decide(self.appr, {"decision": "return", "note": "R4 needs the deposit slip"}).json()["status"], "open")
        self.c.post(f"/recon/runs/{run['id']}/submit", headers=self.mis)
        self.assertEqual(decide(self.appr, {"decision": "sign_off"}).json()["status"], "signed_off")
        self.assertEqual(self.c.post(f"/recon/items/{items[0]['id']}/note", headers=self.mis,
                                     json={"note": "too late"}).status_code, 409)  # signed off = frozen

        again = self.new_run()  # a later re-run is a new version; the signed-off one is kept as it was
        statuses = {r["id"]: r["status"] for r in self.c.get("/recon/runs", headers=self.mis,
                                                               params={"recon": "sales_vs_bank", "business_date": DAY}).json()}
        self.assertEqual((statuses[run["id"]], statuses[again["id"]]), ("signed_off", "open"))

    def test_excel_export(self):
        import io
        from python_calamine import CalamineWorkbook
        run = self.new_run()
        items = self.c.get(f"/recon/runs/{run['id']}/items", headers=self.mis).json()
        self.c.post(f"/recon/items/{items[0]['id']}/note", headers=self.mis, json={"note": "Bank fee of 50"})
        r = self.c.get(f"/recon/runs/{run['id']}/excel", headers=self.appr)
        self.assertEqual(r.status_code, 200)
        wb = CalamineWorkbook.from_filelike(io.BytesIO(r.content))
        summary = dict((row[0], row[1]) for row in wb.get_sheet_by_name("Summary").to_python() if row and row[0])
        self.assertEqual((summary["Status"], summary["Exceptions"]), ("OPEN", "3"))
        rows = wb.get_sheet_by_name("Items").to_python()
        self.assertEqual(rows[1][:2], ["R4", "DIFFERENCE"])
        self.assertEqual(rows[1][5], "Bank fee of 50")
        self.assertIn("f.csv row", rows[1][7])
        self.assertEqual(self.c.get(f"/recon/runs/{run['id']}/excel", headers=self.other).status_code, 404)

    def test_preparer_cannot_sign_off(self):
        run = self.c.post("/recon/runs", headers=self.admin, json={"recon": "sales_vs_bank", "business_date": DAY}).json()
        items = self.c.get(f"/recon/runs/{run['id']}/items", headers=self.admin).json()
        for i in items[:3]:
            self.c.post(f"/recon/items/{i['id']}/note", headers=self.admin, json={"note": "explained"})
        self.c.post(f"/recon/runs/{run['id']}/submit", headers=self.admin)
        self.assertEqual(self.c.post(f"/recon/runs/{run['id']}/decide", headers=self.admin,
                                     json={"decision": "sign_off"}).status_code, 403)

    def test_expected_branches(self):
        stores = [self.b[k] for k in ("R1", "R2", "R3", "R4", "R5")]
        self.assertEqual(self.c.patch("/report-types/bank", headers=self.admin,
                                      json={"expected_branches": [self.b["HQ"]]}).status_code, 200)
        self.c.patch("/report-types/sales", headers=self.admin, json={"expected_branches": stores})
        board = lambda rt: [r["branch_code"] for r in self.c.get("/status", headers=self.admin,
                                                                   params={"report_type": rt, "business_date": DAY}).json()["branches"]]
        self.assertEqual(board("bank"), ["HQ"])               # stores are not asked for the bank export
        self.assertEqual(board("sales"), ["R1", "R2", "R3", "R4", "R5"])  # head office is not asked for sales
        self.assertEqual(self.c.patch("/report-types/bank", headers=self.admin,
                                      json={"expected_branches": ["00000000-0000-0000-0000-000000000000"]}).status_code, 422)
        self.c.patch("/report-types/bank", headers=self.admin, json={"expected_branches": None})
        self.assertEqual(len(board("bank")), 6)               # null = every branch again
        self.c.patch("/report-types/bank", headers=self.admin, json={"expected_branches": [self.b["HQ"]]})

    def test_definition_checks_and_isolation(self):
        bad = {"code": "x", "name": "x", "left": {"report_type": "sales", "amount_field": "sku", "label": "a"},
               "right": {"report_type": "bank", "amount_field": "amount", "label": "b"}}
        self.assertEqual(self.c.post("/recon/defs", headers=self.mis, json=bad).status_code, 422)  # sku is not a number
        run = self.new_run()
        self.assertEqual(self.c.get("/recon/runs", headers=self.other,
                                    params={"recon": "sales_vs_bank", "business_date": DAY}).json(), [])
        self.assertEqual(self.c.get(f"/recon/runs/{run['id']}/items", headers=self.other).json(), [])
        self.assertEqual(self.c.post(f"/recon/runs/{run['id']}/submit", headers=self.other).status_code, 404)


if __name__ == "__main__":
    unittest.main()
