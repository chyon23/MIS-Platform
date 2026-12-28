"""Saved paper layouts: marking boxes, and the chat reader using our own OCR before (or instead of) AI."""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from app import ai
from tests.helpers import fresh_db, reset_pool
from tests.test_ai_whatsapp import FakeClaude

PNG = b"\x89PNG\r\n\x1a\n" + b"1" * 64
SPEC = {"fields": [{"name": "memo_no", "box": [0.1, 0.3, 0.8, 0.04], "after": "No", "before": "Date"},
                   {"name": "party", "box": [0.1, 0.35, 0.8, 0.04], "after": "Shop"}],
        "table": {"box": [0.12, 0.44, 0.75, 0.3],
                  "columns": [{"name": "sku", "x0": 0.19, "x1": 0.54}, {"name": "qty", "x0": 0.54, "x1": 0.64},
                              {"name": "rate", "x0": 0.64, "x1": 0.73}, {"name": "amount", "x0": 0.73, "x1": 0.87}],
                  "stop_words": ["Total"], "stop_column": "amount", "stop_field": "memo_total"},
        "first_row_only": ["memo_total"]}


class OcrStub(BaseHTTPRequestHandler):
    """Stands in for the OCR service: answers with OcrStub.answer, records what it was sent."""
    answer, received = {}, []

    def do_POST(self):
        OcrStub.received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        body = json.dumps(OcrStub.answer).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def setUpModule():
    global STORAGE, STUB
    STUB = ThreadingHTTPServer(("127.0.0.1", 0), OcrStub)
    threading.Thread(target=STUB.serve_forever, daemon=True).start()
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Layout Co", "admin@lay.test", "password-ly-123")
    bootstrap.create_tenant(owner, "Other Co", "admin@oth.test", "password-ot-123")


def tearDownModule():
    STUB.shutdown()
    reset_pool()
    STORAGE.cleanup()


class Layouts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        login = lambda e, p: {"Authorization": "Bearer " + c.post("/auth/login", json={"email": e, "password": p}).json()["token"]}

        def admin(e, p):
            h = login(e, p)
            secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
            return {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        cls.h, cls.other = admin("admin@lay.test", "password-ly-123"), admin("admin@oth.test", "password-ot-123")
        cls.b = c.post("/branches", headers=cls.h, json={"code": "D1", "name": "Dhaka"}).json()["id"]
        assert c.post("/models/distributor", headers=cls.h).status_code == 200
        c.post("/masters/skus/upload", headers=cls.h, files={"file": ("s.csv", b"Code,Name\nJ700,Juice 250\nN100,Noodles 4 pack\n")})
        c.post("/users", headers=cls.h, json={"email": "dsr@lay.test", "password": "long-pass-123", "role": "submitter",
                                              "branch_id": cls.b})
        cls.sub = login("dsr@lay.test", "long-pass-123")
        cls.env = mock.patch.dict(os.environ, {"OCR_URL": f"http://127.0.0.1:{STUB.server_port}"})
        cls.env.start()
        r = cls.save("Sobuj memo", SPEC)
        assert r.status_code == 201, r.text
        cls.layout = r.json()["id"]

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    @classmethod
    def save(cls, name, spec, report_type="order_memo", headers=None):
        return cls.c.post("/layouts", headers=headers or cls.h, files={"sample": ("s.png", PNG, "image/png")},
                          data={"name": name, "report_type": report_type, "spec": json.dumps(spec)})

    def read(self, photo=PNG):
        return self.c.post("/chat/read", headers=self.sub, data={"text": ""}, files=[("photos", ("m.png", photo, "image/png"))])

    def setUp(self):
        OcrStub.received.clear()
        self.c.put("/ai/settings", headers=self.h, json={"ai_mode": "off"})

    def test_bad_layouts_are_refused(self):
        self.assertEqual(self.save("x1", {**SPEC, "fields": [{"name": "nope", "box": [0.1, 0.1, 0.2, 0.1]}]}).status_code, 422)
        self.assertEqual(self.save("x2", {"fields": [{"name": "party", "box": [0.9, 0.1, 0.5, 0.1]}]}).status_code, 422)  # off the page
        self.assertEqual(self.save("x3", {"fields": []}).status_code, 422)
        self.assertEqual(self.save("Sobuj memo", SPEC).status_code, 409)
        bad = self.c.post("/layouts", headers=self.h, files={"sample": ("s.txt", b"hello", "text/plain")},
                          data={"name": "x4", "report_type": "order_memo", "spec": json.dumps(SPEC)})
        self.assertEqual(bad.status_code, 422)

    def test_list_sample_and_isolation(self):
        self.assertEqual([x["name"] for x in self.c.get("/layouts", headers=self.h).json()], ["Sobuj memo"])
        self.assertEqual(self.c.get(f"/layouts/{self.layout}/sample", headers=self.h).content, PNG)
        self.assertEqual(self.c.get("/layouts", headers=self.other).json(), [])
        self.assertEqual(self.c.get(f"/layouts/{self.layout}/sample", headers=self.other).status_code, 404)

    def test_photo_read_by_layout_without_ai(self):
        OcrStub.answer = {"template": self.layout, "inliers": 900, "unclear": [{"row": 2, "field": "qty"}],
                          "rows": [{"memo_no": "9700", "party": "Bismillah Store", "sku": "Juice 250", "qty": "10",
                                    "rate": "25", "amount": "250", "memo_total": "2290"},
                                   {"memo_no": "9700", "party": "Bismillah Store", "sku": "Noodles 4 pack", "qty": "24",
                                    "rate": "85", "amount": "2040"}]}
        self.assertTrue(self.c.get("/chat/enabled", headers=self.sub).json()["enabled"])  # AI is off, layouts are on
        r = self.read()
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual((d["layout"], d["report_type"], d["issues"]), ("Sobuj memo", "order_memo", []))
        self.assertEqual([x["sku"] for x in d["rows"]], ["J700", "N100"])  # printed names matched to product codes
        self.assertEqual([x["line_no"] for x in d["rows"]], ["1", "2"])
        self.assertIn({"row": 2, "field": "qty"}, d["check"])
        self.assertIn({"row": 1, "field": "sku"}, d["check"])  # a name matched to a code is shown to look at
        sent = OcrStub.received[0]["templates"][0]
        self.assertEqual((sent["spec"]["table"]["stop_field"], sent["kinds"]["qty"]), ("memo_total", "number"))
        s = self.c.post("/chat/submit", headers=self.sub, json={"report_type": "order_memo", "business_date": d["business_date"],
                                                                "rows": d["rows"], "photos": d["photos"]})
        self.assertEqual((s.status_code, s.json()["processing"]), (201, "accepted"), s.text)

    def test_problem_goes_to_ai_when_allowed(self):
        OcrStub.answer = {"template": self.layout, "inliers": 900, "unclear": [],
                          "rows": [{"memo_no": "9701", "sku": "Juice 250", "qty": "10", "rate": "25", "amount": "999"}]}
        d = self.read().json()  # AI off: the sender gets the layout's draft with the problem shown
        self.assertEqual((d["layout"], [i["rule"] if "rule" in i else i.get("code") for i in d["issues"]] != []), ("Sobuj memo", True))
        fake = FakeClaude()
        fake.answer({"report_type": "order_memo", "business_date": "", "question": "",
                     "rows": [{"cells": [{"field": "memo_no", "value": "9701", "unclear": False},
                                         {"field": "sku", "value": "J700", "unclear": False},
                                         {"field": "qty", "value": "10", "unclear": False},
                                         {"field": "rate", "value": "25", "unclear": False},
                                         {"field": "amount", "value": "250", "unclear": False}]}]})
        with mock.patch.object(ai, "_client", fake), mock.patch.dict(os.environ, {"AI_ENABLED": "true"}):
            self.c.put("/ai/settings", headers=self.h, json={"ai_mode": "content"})
            d = self.read().json()
        self.assertNotIn("layout", d)  # the AI read it instead
        self.assertEqual(d["rows"][0]["amount"], "250")
        self.assertEqual(len(fake.requests), 1)

    def test_no_match_and_ai_off_is_refused(self):
        OcrStub.answer = {"template": None, "inliers": 12}
        self.assertIn(self.read().status_code, (403, 503))

    def test_try_and_delete(self):
        OcrStub.answer = {"template": self.layout, "inliers": 500, "rows": [{"qty": "1"}], "unclear": []}
        r = self.c.post(f"/layouts/{self.layout}/try", headers=self.h, files={"photo": ("t.png", PNG, "image/png")})
        self.assertEqual(r.json()["rows"], [{"qty": "1"}])
        temp = self.save("temp", {"fields": [{"name": "party", "box": [0.1, 0.1, 0.3, 0.05]}]}).json()["id"]
        self.assertEqual(self.c.delete(f"/layouts/{temp}", headers=self.other).status_code, 404)
        self.assertEqual(self.c.delete(f"/layouts/{temp}", headers=self.h).status_code, 200)


if __name__ == "__main__":
    unittest.main()
