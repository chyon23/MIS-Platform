"""Master data: SKU and target uploads, and their use in validation (unknown SKU, qty x price)."""
import datetime as dt
import os
import tempfile
import unittest

from app.masters import parse_month
from tests.helpers import fresh_db, reset_pool

DHAKA = dt.timezone(dt.timedelta(hours=6))


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Masters K", "admin@k.test", "password-k-123")
    bootstrap.create_tenant(owner, "Other L", "admin@l.test", "password-l-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class Masters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        cls.c = TestClient(app)
        cls.hk = cls.mfa(totp, "admin@k.test", "password-k-123")
        cls.hl = cls.mfa(totp, "admin@l.test", "password-l-123")
        cls.branch = cls.c.post("/branches", headers=cls.hk, json={"code": "K1", "name": "K one"}).json()["id"]

    @classmethod
    def mfa(cls, totp, email, password):
        h = {"Authorization": "Bearer " + cls.c.post("/auth/login", json={"email": email, "password": password}).json()["token"]}
        secret = cls.c.post("/auth/totp/setup", headers=h).json()["secret"]
        return {"Authorization": "Bearer " + cls.c.post("/auth/totp/enable", headers=h,
                                                         json={"code": totp(secret)}).json()["token"]}

    def upload_master(self, kind, csv_text, headers=None):
        r = self.c.post(f"/masters/{kind}/upload", headers=headers or self.hk,
                        files={"file": (f"{kind}.csv", csv_text.encode())})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_month_parsing(self):
        for text in ("2027-01", "01/2027", "Jan 2027", "15/01/2027", "২০২৭-০১"):
            self.assertEqual(parse_month(text), dt.date(2027, 1, 1), text)

    def test_skus_upload_and_isolation(self):
        bad = self.upload_master("skus", "Code,Name,Category,Unit price\nZ1,Salt,Grocery,40\nz1,Salt again,,40\n")
        self.assertFalse(bad["saved"])
        self.assertEqual(bad["issues"][0]["code"], "duplicate")  # z1 = Z1
        first = self.upload_master("skus", "Code,Name,Category,Unit price\nZ1,Salt,Grocery,৪০\nZ2,Sugar,Grocery,\n")
        self.assertEqual((first["saved"], first["inserted"], first["updated"]), (True, 2, 0))
        again = self.upload_master("skus", "Code,Name,Category,Unit price\nZ1,Salt 1kg,Grocery,42\n")
        self.assertEqual((again["inserted"], again["updated"]), (0, 1))
        items = {i["code"]: i for i in self.c.get("/masters/skus", headers=self.hk).json()["items"]}
        self.assertEqual(float(items["Z1"]["unit_price"]), 42)
        self.assertEqual(self.c.get("/masters/skus", headers=self.hl).json()["total"], 0)  # other company sees none
        minimal = self.upload_master("skus", "Code,Name\nZ3,Lentils\n")  # optional columns may be left out
        self.assertTrue(minimal["saved"], minimal)
        self.upload_master("skus", "Code,Name\nZ1,Salt 1kg\n")  # no price column: Z1 keeps its price
        items = {i["code"]: i for i in self.c.get("/masters/skus", headers=self.hk).json()["items"]}
        self.assertEqual(float(items["Z1"]["unit_price"]), 42)
        wrong = self.upload_master("skus", "Product,Price\nA,1\n")
        self.assertFalse(wrong["saved"])
        self.assertEqual(wrong["issues"][0]["code"], "column_missing")

    def test_targets_upload(self):
        bad = self.upload_master("targets", "Branch code,Month,Target amount\nK1,2027-01,100\nNOPE,2027-01,5\nK1,soon,5\n")
        self.assertFalse(bad["saved"])
        self.assertEqual({i["code"] for i in bad["issues"]}, {"unknown_code", "not_month"})
        ok = self.upload_master("targets", "Branch code,Month,Target amount\nk1,Jan 2027,\"25,00,000\"\n")
        self.assertTrue(ok["saved"], ok)
        t = self.c.get("/masters/targets", headers=self.hk, params={"month": "2027-01"}).json()
        self.assertEqual(float(t["items"][0]["amount"]), 2500000)
        # another company cannot load targets for our branch code
        self.assertFalse(self.upload_master("targets", "Branch code,Month,Target amount\nK1,2027-01,1\n", self.hl)["saved"])

    def test_validation_uses_masters(self):
        self.upload_master("skus", "Code,Name,Category,Unit price\nP1,Rice,Grocery,450\nP2,Oil,Grocery,190\n")
        fields = [{"name": "sku", "type": "text", "required": True, "lookup": "sku"},
                  {"name": "qty", "type": "number"}, {"name": "price", "type": "number"},
                  {"name": "amount", "type": "number", "required": True}]
        r = self.c.post("/report-types", headers=self.hk, json={
            "code": "sales", "name": "Sales", "cutoff": "23:59:59", "fields": fields, "key_fields": ["sku"],
            "rules": [{"type": "product", "fields": ["qty", "price"], "equals": "amount"}]})
        self.assertEqual(r.status_code, 201, r.text)
        self.c.post("/mappings", headers=self.hk, json={
            "branch_id": self.branch, "report_type": "sales", "header_row": 1,
            "columns": {"sku": "sku", "qty": "qty", "price": "price", "amount": "amount"}})
        today = str(dt.datetime.now(DHAKA).date())

        def send(csv_text):
            r = self.c.post("/submissions", headers=self.hk, data={"report_type": "sales", "business_date": today,
                                                                   "branch_id": self.branch},
                            files={"file": ("s.csv", csv_text.encode())})
            self.assertEqual(r.status_code, 201, r.text)
            return r.json()

        unknown = send("sku,qty,price,amount\np1,2,450,900\nXX9,1,10,10\n")  # p1 matches P1
        self.assertEqual(unknown["processing"], "rejected")
        self.assertEqual([(i["row"], i["code"]) for i in unknown["issues"]], [(3, "unknown_code")])
        mismatch = send("sku,qty,price,amount\nP1,2,450,800\nP2,3,190,570.5\n")  # 900 vs 800 is a warning only
        self.assertEqual(mismatch["processing"], "accepted")
        self.assertEqual([(i["row"], i["code"], i["severity"]) for i in mismatch["issues"]],
                         [(2, "product_mismatch", "warn")])
        bad_rule = self.c.put("/report-types/sales/fields", headers=self.hk, json={
            "fields": fields, "rules": [{"fields": ["qty", "nope"], "equals": "amount"}]})
        self.assertEqual(bad_rule.status_code, 422)

    def test_template_and_permissions(self):
        r = self.c.get("/masters/skus/template", headers=self.hk)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"PK"))
        self.c.post("/users", headers=self.hk, json={"email": "v@k.test", "password": "viewer-pass-1", "role": "viewer"})
        hv = {"Authorization": "Bearer " + self.c.post("/auth/login", json={"email": "v@k.test",
                                                                             "password": "viewer-pass-1"}).json()["token"]}
        self.assertEqual(self.c.post("/masters/skus/upload", headers=hv,
                                     files={"file": ("s.csv", b"Code,Name\nA,B\n")}).status_code, 403)
        self.assertEqual(self.c.get("/masters/skus", headers=hv).status_code, 200)


if __name__ == "__main__":
    unittest.main()
