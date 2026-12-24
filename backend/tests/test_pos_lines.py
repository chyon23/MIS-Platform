"""POS line files: an item twice on one bill is fine, a repeated bill + line is not, returns are negative lines,
a return keyed with a positive amount is flagged, and bills / average bill / returns come out right."""
import os
import tempfile
import unittest
from decimal import Decimal

from tests.helpers import fresh_db, reset_pool

DAY = "2026-12-10"


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Pos Co", "admin@pos.test", "password-po-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class PosLines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": "admin@pos.test",
                                                                       "password": "password-po-123"}).json()["token"]}
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        cls.b = {k: c.post("/branches", headers=cls.h, json={"code": k, "name": k}).json()["id"] for k in ("P1", "P2", "P3")}
        assert c.post("/models/retail", headers=cls.h).status_code == 200
        r = c.post("/masters/skus/upload", headers=cls.h, files={"file": ("s.csv", b"Code,Name\nA100,Rice\nB200,Oil\n")})
        assert r.status_code == 200 and r.json().get("saved"), r.text
        # P1's POS gives line numbers, P2's does not; P3 has no POS and is not expected to send
        c.post("/mappings", headers=cls.h, json={"branch_id": cls.b["P1"], "report_type": "pos_lines", "header_row": 1,
               "columns": {"bill_no": "Bill", "line_no": "Line", "sku": "Item", "qty": "Qty", "price": "Rate", "amount": "Total"}})
        c.post("/mappings", headers=cls.h, json={"branch_id": cls.b["P2"], "report_type": "pos_lines", "header_row": 1,
               "columns": {"bill_no": "Bill", "sku": "Item", "qty": "Qty", "price": "Rate", "amount": "Total"}})

    def send(self, branch, text):
        r = self.c.post("/submissions", headers=self.h, files={"file": ("pos.csv", text.encode())},
                        data={"report_type": "pos_lines", "business_date": DAY, "branch_id": self.b[branch]})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_1_only_picked_branches_expected(self):
        board = self.c.get("/status", headers=self.h, params={"report_type": "pos_lines", "business_date": DAY}).json()
        self.assertEqual(board["branches"], [])  # optional: nobody until the admin picks the POS stores
        r = self.c.patch("/report-types/pos_lines", headers=self.h, json={"expected_branches": [self.b["P1"], self.b["P2"]]})
        self.assertEqual(r.status_code, 200, r.text)

    def test_2_lines(self):
        head = "Bill,Line,Item,Qty,Rate,Total\n"
        repeated = self.send("P1", head + "B-1,1,A100,2,50,100\nB-1,1,A100,1,50,50\n")
        self.assertEqual(repeated["processing"], "rejected")
        self.assertEqual([i["code"] for i in repeated["issues"]], ["duplicate"])  # same bill + line twice
        ok = self.send("P1", head + "B-1,1,A100,2,50,100\nB-1,2,A100,1,50,50\nB-2,1,B200,1,30,30\nR-3,1,A100,-1,50,-50\n")
        self.assertEqual(ok["processing"], "accepted", ok)  # item twice on a bill, and a return: both normal
        self.assertEqual(ok["issues"], [])
        no_line = self.send("P2", "Bill,Item,Qty,Rate,Total\nX-1,A100,1,50,50\nX-1,A100,1,50,50\nX-2,B200,2,30,60\nR-9,B200,-1,30,30\n")
        self.assertEqual(no_line["processing"], "accepted", no_line)  # without line numbers the repeat check is off
        self.assertEqual([(i["code"], i["severity"]) for i in no_line["issues"]], [("product_mismatch", "warn")])  # +30 on a return

        v = {k["code"]: k for k in self.c.get("/kpis/values", headers=self.h, params={"business_date": DAY}).json()}
        val = lambda code, b=None: Decimal(v[code]["total"] if b is None else  # noqa: E731
                                           next(x["value"] for x in v[code]["branches"] if x["branch_code"] == b))
        self.assertEqual(val("pos_sales", "P1"), 130)  # 100 + 50 + 30 - 50: the return is already subtracted
        self.assertEqual(val("pos_bills", "P1"), 3)  # B-1, B-2, R-3
        self.assertEqual(val("pos_avg_bill", "P1"), Decimal("43.3333"))
        self.assertEqual(val("pos_returns", "P1"), 50)
        self.assertEqual(val("pos_returns", "P2"), 0)  # its return was keyed positive: flagged, not counted
        self.assertEqual(val("pos_sales"), 320)
        self.assertEqual(val("pos_bills"), 6)
        self.assertEqual(val("pos_avg_bill"), Decimal("53.3333"))

    def test_3_kpi_form_validation(self):
        base = {"code": "x", "name": "X", "report_type": "pos_lines"}
        r = self.c.post("/kpis", headers=self.h, json={**base, "agg": "distinct", "field": "bill_no"})
        self.assertEqual(r.status_code, 201, r.text)  # a text field is fine for counting distinct values
        r = self.c.post("/kpis", headers=self.h, json={**base, "agg": "sum", "field": "bill_no"})
        self.assertEqual(r.status_code, 422)
        r = self.c.post("/kpis", headers=self.h, json={**base, "agg": "per_distinct", "field": "amount", "denominator": "nope"})
        self.assertEqual(r.status_code, 422)
