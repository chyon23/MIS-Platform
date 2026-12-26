"""Report by message or photo, with a fake Claude: the AI only drafts, the sender confirms, the normal checks decide."""
import os
import tempfile
import unittest
from unittest import mock

from app import ai
from tests.helpers import fresh_db, reset_pool
from tests.test_ai_whatsapp import FakeClaude

DAY = "2026-12-10"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Chat Co", "admin@chat.test", "password-ch-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


def cells(**kw):
    return {"cells": [{"field": k, "value": str(v)} for k, v in kw.items()]}


class ChatReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        login = lambda e, p: {"Authorization": "Bearer " + c.post("/auth/login", json={"email": e, "password": p}).json()["token"]}
        h = login("admin@chat.test", "password-ch-123")
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        cls.b = {k: c.post("/branches", headers=cls.h, json={"code": k, "name": k}).json()["id"] for k in ("D1", "D2")}
        assert c.post("/models/distributor", headers=cls.h).status_code == 200
        c.post("/masters/skus/upload", headers=cls.h, files={"file": ("s.csv", b"Code,Name\nRH200,Radhuni holud 200g\nTS1,Teer soybean 1L\n")})
        # D1 also sends an Excel with its own headers: the chat path must not use that mapping
        c.post("/mappings", headers=cls.h, json={"branch_id": cls.b["D1"], "report_type": "dsr_sales", "header_row": 1,
               "columns": {"dsr": "Name", "amount": "Sale"}})
        c.post("/users", headers=cls.h, json={"email": "dsr@chat.test", "password": "long-pass-123", "role": "submitter",
                                              "branch_id": cls.b["D1"]})
        cls.sub = login("dsr@chat.test", "long-pass-123")

    def setUp(self):
        self.fake = FakeClaude()
        self.patches = [mock.patch.object(ai, "_client", self.fake), mock.patch.dict(os.environ, {"AI_ENABLED": "true"})]
        for p in self.patches:
            p.start()
        self.c.put("/ai/settings", headers=self.h, json={"ai_mode": "content"})

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def read(self, text="", photos=(), headers=None):
        files = [("photos", (f"p{i}.png", p, "image/png")) for i, p in enumerate(photos)]
        return self.c.post("/chat/read", headers=headers or self.sub, data={"text": text}, files=files or None)

    def test_needs_content_mode(self):
        self.c.put("/ai/settings", headers=self.h, json={"ai_mode": "aggregates"})
        self.assertFalse(self.c.get("/chat/enabled", headers=self.sub).json()["enabled"])
        self.assertEqual(self.read("sales 500").status_code, 403)
        self.assertEqual(self.fake.requests, [])

    def test_message_to_submission(self):
        msg = "আজ রাসেল, ৩৫ দোকান, ২২ অর্ডার, ৯৫ লাইন, বিক্রি সোয়া লাখ"
        self.fake.answer({"report_type": "dsr_sales", "business_date": DAY, "question": "",
                          "rows": [cells(dsr="Rasel", visits=35, orders=22, lines=95, amount=125000)]})
        d = self.read(msg).json()
        self.assertEqual((d["report_type"], d["business_date"], d["issues"]), ("dsr_sales", DAY, []))
        self.assertEqual(d["check"], [{"row": 1, "field": "amount"}])  # said in words, so flagged to look at twice
        self.assertIn("সোয়া লাখ", self.fake.sent())
        r = self.c.post("/chat/submit", headers=self.sub, json={"report_type": "dsr_sales", "business_date": DAY,
                                                                "rows": d["rows"], "photos": d["photos"], "message": msg})
        self.assertEqual((r.status_code, r.json()["processing"], r.json()["rows"]), (201, "accepted", 1), r.text)
        subs = self.c.get("/submissions", headers=self.h, params={"report_type": "dsr_sales", "business_date": DAY}).json()
        self.assertEqual(subs[0]["channel"], "chat")

    def test_photo_memo_numbers_lines_and_checks(self):
        self.fake.answer({"report_type": "order_memo", "business_date": "", "question": "",
                          "rows": [cells(memo_no="M-17", party="Janata Store", sku="RH200", qty=10, rate=55, amount=550,
                                         memo_total=910),
                                   cells(memo_no="M-17", party="Janata Store", sku="TS1", qty=2, rate=180, amount=380)]})
        d = self.read(photos=[PNG]).json()
        self.assertEqual([r["line_no"] for r in d["rows"]], ["1", "2"])
        self.assertTrue(d["from_photo"] and len(d["photos"]) == 1)
        # 2 x 180 != 380, and so the lines (930) don't add up to the memo's written total (910): shown before sending
        self.assertEqual([(i["code"], i["row"]) for i in d["issues"]], [("product_mismatch", 2), ("group_total_mismatch", 1)])
        self.assertEqual((d["issues"][1]["expected"], d["issues"][1]["group"]), (930, "M-17"))
        self.assertEqual(self.fake.requests[-1]["messages"][0]["content"][0]["type"], "image")
        d["rows"][1]["amount"] = "360"                                           # the DSR corrects it
        r = self.c.post("/chat/submit", headers=self.sub, json={"report_type": "order_memo", "business_date": DAY,
                                                                "rows": d["rows"], "photos": d["photos"]}).json()
        self.assertEqual((r["processing"], r["rows"], r["issues"]), ("accepted", 2, []))

    def test_unknown_and_bad_input(self):
        self.fake.answer({"report_type": "unknown", "business_date": "", "rows": [], "question": "কোন রিপোর্ট?"})
        self.assertEqual(self.read("hello").json(), {"report_type": None, "question": "কোন রিপোর্ট?", "photos": []})
        self.assertEqual(self.read(photos=[b"GIF89a.."]).status_code, 422)
        self.assertEqual(self.read().status_code, 422)
        r = self.c.post("/chat/submit", headers=self.sub, json={"report_type": "dsr_sales", "business_date": DAY,
                                                                "rows": [{"dsr": "x"}], "photos": ["../etc"]})
        self.assertEqual(r.status_code, 422)

    def test_submitter_only_own_branch(self):
        self.fake.answer({"report_type": "dsr_sales", "business_date": DAY, "question": "",
                          "rows": [cells(dsr="Kamal", amount=1000)]})
        self.read("Kamal 1000")
        r = self.c.post("/chat/submit", headers=self.sub, json={"branch_id": self.b["D2"], "report_type": "dsr_sales",
                                                                "business_date": "2026-12-09", "rows": [{"dsr": "Kamal", "amount": "1000"}]})
        self.assertEqual(r.status_code, 201)
        subs = self.c.get("/submissions", headers=self.h, params={"report_type": "dsr_sales", "business_date": "2026-12-09"}).json()
        self.assertEqual([s["branch"] for s in subs], ["D1"])  # branch_id from a submitter is ignored

    def test_group_total_rule_in_files_and_setup(self):
        from app.parse import apply_mapping
        fields = [{"name": n, "type": t} for n, t in (("memo", "text"), ("amount", "number"), ("memo_total", "number"))]
        rule = {"type": "group_total", "fields": ["amount", "memo"], "equals": "memo_total", "severity": "warn"}
        rows = [["memo", "amount", "memo_total"], ["A", "100", "250"], ["A", "150", ""],   # 250: fine
                ["B", "70", ""], ["B", "40", "100"],                                       # 110 written as 100
                ["C", "999", ""]]                                                          # no total: not checked
        _, issues, _ = apply_mapping(rows, 1, {f["name"]: f["name"] for f in fields}, fields, [], {}, [rule])
        self.assertEqual([(i["code"], i["row"], i["group"], i["expected"]) for i in issues],
                         [("group_total_mismatch", 5, "B", 110)])
        rt = next(r for r in self.c.get("/report-types", headers=self.h).json() if r["code"] == "order_memo")
        r = self.c.put("/report-types/order_memo/fields", headers=self.h,  # Setup saves the rules it was given back
                       json={"fields": rt["fields"], "key_fields": rt["key_fields"], "rules": rt["rules"]})
        self.assertEqual(r.status_code, 200, r.text)
        bad = dict(rule, fields=["amount"])
        r = self.c.put("/report-types/order_memo/fields", headers=self.h,
                       json={"fields": rt["fields"], "key_fields": rt["key_fields"], "rules": [bad]})
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
