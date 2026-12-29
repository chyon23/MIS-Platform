"""Mapping, parsing and validation: pure parser checks plus the full upload -> map -> accept/reject loop."""
import datetime as dt
import io
import os
import tempfile
import unittest
from unittest import mock

import xlsxwriter

from app.parse import apply_mapping, read_sheet, to_date, to_number
from tests.helpers import fresh_db, reset_pool

DHAKA = dt.timezone(dt.timedelta(hours=6))
FIELDS = [
    {"name": "sku", "label": "Item Code", "type": "text", "required": True},
    {"name": "qty", "label": "পরিমাণ", "type": "integer", "min": 0},
    {"name": "amount", "label": "Amount (Tk)", "type": "number", "required": True},
]


def workbook(rows, title=True, sheet="Sales") -> bytes:
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    wb.add_worksheet("Cover")  # first sheet is not the data sheet, like many real files
    ws = wb.add_worksheet(sheet)
    if title:
        ws.write(0, 0, "Branch daily sales report")
    for r, row in enumerate(rows, start=2):
        ws.write_row(r, 0, row)
    wb.close()
    return buf.getvalue()


HEADER = ["Item Code", "পরিমাণ", "Amount (Tk)"]
GOOD = [HEADER, ["A100", "৫", "1,200"], ["B200", 2, 300.5], ["Total Care", 1, 99], ["Total", 8, 1599.5]]


class Parser(unittest.TestCase):
    def test_numbers_and_dates(self):
        self.assertEqual(to_number("১,২০০"), 1200)
        self.assertEqual(to_number("Tk 1,500.50"), 1500.5)
        self.assertEqual(to_number("(300)"), -300)
        self.assertEqual(to_date("২২/১২/২০২৬"), dt.date(2026, 12, 22))
        self.assertEqual(to_date("05/01/2026"), dt.date(2026, 1, 5))  # day first
        # forms seen in real Bangladeshi files and web copies
        for text in ("12500/-", "12500/=", "BDT 12,500/-", "12500 Tk", "১২৫০০ টাকা", "12\xa0500", "৳ 12,500"):
            self.assertEqual(to_number(text), 12500, text)
        self.assertEqual(to_number("\u2212500"), -500)
        for text in ("nan", "NaN", "inf", "-Infinity", float("nan")):  # not numbers; the database would refuse them
            with self.assertRaises(ValueError, msg=text):
                to_number(text)
        for text in ("24 December 2026", "2026/12/24", "24.12.26", "Dec 24, 2026"):
            self.assertEqual(to_date(text), dt.date(2026, 12, 24), text)
        with self.assertRaises(ValueError):
            to_number("abc")

    def test_csv_semicolon_and_total_row(self):
        _, _, rows = read_sheet("csv", "Item Code;Amount (Tk)\nA1;10\nমোট;10\n".encode())
        records, issues, ok = apply_mapping(rows, 1, {"sku": "Item Code", "amount": "Amount (Tk)"}, FIELDS, ["sku"])
        self.assertTrue(ok)
        self.assertEqual([r[1]["sku"] for r in records], ["A1"])
        self.assertEqual([i["code"] for i in issues], ["total_row_skipped"])


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Mapping M", "admin@m.test", "password-m-123")
    bootstrap.create_tenant(owner, "Other O", "admin@o.test", "password-o-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class Mapping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        cls.c = TestClient(app)
        cls.today = str(dt.datetime.now(DHAKA).date())
        cls.hm = cls.mfa(totp, "admin@m.test", "password-m-123")
        cls.ho = cls.mfa(totp, "admin@o.test", "password-o-123")
        cls.branch = cls.c.post("/branches", headers=cls.hm, json={"code": "M1", "name": "M one"}).json()["id"]
        r = cls.c.post("/report-types", headers=cls.hm, json={"code": "sales", "name": "Sales", "cutoff": "23:59:59",
                                                              "fields": FIELDS, "key_fields": ["sku"]})
        assert r.status_code == 201, r.text
        cls.c.post("/users", headers=cls.hm, json={"email": "sub@m.test", "password": "submit-pass-1",
                                                   "role": "submitter", "branch_id": cls.branch})
        cls.hs = cls.login("sub@m.test", "submit-pass-1")

    @classmethod
    def login(cls, email, password, code=None):
        r = cls.c.post("/auth/login", json={"email": email, "password": password, "totp": code})
        return {"Authorization": "Bearer " + r.json()["token"]}

    @classmethod
    def mfa(cls, totp, email, password):
        h = cls.login(email, password)
        secret = cls.c.post("/auth/totp/setup", headers=h).json()["secret"]
        return {"Authorization": "Bearer " + cls.c.post("/auth/totp/enable", headers=h,
                                                         json={"code": totp(secret)}).json()["token"]}

    def upload(self, data, name="sales.xlsx"):
        r = self.c.post("/submissions", headers=self.hs, data={"report_type": "sales", "business_date": self.today},
                        files={"file": (name, data)})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def board_status(self):
        return self.c.get("/status", headers=self.hm, params={"report_type": "sales"}).json()["branches"][0]["status"]

    def test_full_loop(self):
        # 1. No mapping yet: the file is kept and waits for MIS
        first = self.upload(workbook(GOOD))
        self.assertEqual(first["processing"], "needs_mapping")

        # 2. Preview finds the data sheet's header row and suggests columns from field labels
        p = self.c.get(f"/submissions/{first['id']}/preview", headers=self.hm).json()  # picks "Sales", not "Cover"
        self.assertEqual(p["sheets"], ["Cover", "Sales"])
        self.assertEqual(p["header_row"], 3)
        self.assertEqual(p["suggested"], {"sku": "Item Code", "qty": "পরিমাণ", "amount": "Amount (Tk)"})

        # 3. Saving the mapping processes the waiting file
        r = self.c.post("/mappings", headers=self.hm, json={"branch_id": self.branch, "report_type": "sales",
                                                            "sheet": "Sales", "header_row": 3, "columns": p["suggested"]})
        self.assertEqual(r.status_code, 201, r.text)
        done = r.json()["reprocessed"][0]
        self.assertEqual(done["processing"], "accepted")
        self.assertEqual(done["rows"], 3)  # A100, B200, Total Care; the "Total" line is skipped
        self.assertEqual(self.board_status(), "on_time")

        # 4. A bad file is rejected with row numbers, and the board asks for a resubmission
        bad = self.upload(workbook([HEADER, ["A100", -1, "100"], ["A100", 1, "50"], ["C300", 2, ""]]))
        self.assertEqual(bad["processing"], "rejected")
        codes = {(i["row"], i["code"]) for i in bad["issues"]}
        self.assertEqual(codes, {(4, "below_min"), (5, "duplicate"), (6, "required")})
        self.assertEqual(self.board_status(), "rejected")
        subs = self.c.get("/submissions", headers=self.hs, params={"report_type": "sales", "business_date": self.today}).json()
        self.assertEqual(subs[0]["processing"], "rejected")  # the branch sees why
        self.assertTrue(subs[0]["issues"])

        # 4b. The mail server is down: the rejected upload is still saved, and the sender still gets the answer
        with mock.patch("app.process.send_email", side_effect=OSError("SMTP down")):
            again = self.upload(workbook([HEADER, ["A100", -1, "100"]]))
        self.assertEqual(again["processing"], "rejected")
        subs = self.c.get("/submissions", headers=self.hs, params={"report_type": "sales", "business_date": self.today}).json()
        self.assertEqual(subs[0]["id"], again["id"])

        # 5. The corrected file is accepted again
        self.assertEqual(self.upload(workbook(GOOD))["processing"], "accepted")
        self.assertEqual(self.board_status(), "on_time")

        # 6. A changed layout goes back to MIS instead of being rejected to the branch
        changed = self.upload(workbook([["Code", "Qty", "Amount (Tk)"], ["A1", 1, 5]]))
        self.assertEqual(changed["processing"], "needs_mapping")
        self.assertEqual(changed["issues"][0]["code"], "column_missing")

    def test_permissions_and_checks(self):
        sid = self.upload(workbook(GOOD))["id"]
        self.assertEqual(self.c.get(f"/submissions/{sid}/preview", headers=self.hs).status_code, 403)
        self.assertEqual(self.c.get(f"/submissions/{sid}/preview", headers=self.ho).status_code, 404)
        base = {"branch_id": self.branch, "report_type": "sales", "header_row": 3}
        self.assertEqual(self.c.post("/mappings", headers=self.hm,
                                     json=base | {"columns": {"sku": "Item Code"}}).status_code, 422)  # amount missing
        self.assertEqual(self.c.post("/mappings", headers=self.hm, json=base | {
            "columns": {"sku": "Item Code", "amount": "Amount (Tk)", "bogus": "x"}}).status_code, 422)
        self.assertEqual(self.c.post("/mappings", headers=self.ho, json=base | {
            "columns": {"sku": "Item Code", "amount": "Amount (Tk)"}}).status_code, 422)  # other tenant's branch
        self.assertEqual(self.c.put("/report-types/sales/fields", headers=self.hm,
                                    json={"fields": FIELDS, "key_fields": ["nope"]}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
