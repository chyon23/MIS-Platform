"""Report by message or photo, with a fake Claude: the AI only drafts, the sender confirms, the normal checks decide."""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import psycopg2

from app import ai
from tests.helpers import fresh_db, reset_pool
from tests.test_ai_whatsapp import FakeClaude

DAY = "2026-12-10"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
OGG = b"OggS" + b"\0" * 60


class SpeechStub(BaseHTTPRequestHandler):
    """Stands in for the Whisper service."""
    heard, received = "আজ রাসেল বিক্রি চুরাশি হাজার", []

    def do_POST(self):
        SpeechStub.received.append(self.rfile.read(int(self.headers["Content-Length"])))
        body = json.dumps({"text": SpeechStub.heard, "language": "bn", "seconds": 4.2}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def setUpModule():
    global STORAGE, STUB, OWNER
    STUB = ThreadingHTTPServer(("127.0.0.1", 0), SpeechStub)
    threading.Thread(target=STUB.serve_forever, daemon=True).start()
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = OWNER = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Chat Co", "admin@chat.test", "password-ch-123")


def tearDownModule():
    STUB.shutdown()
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
        on = self.c.get("/chat/enabled", headers=self.sub).json()
        self.assertEqual((on["ai"], on["rules"]), (False, True))  # the order memo is still read without AI
        self.assertEqual(self.read("sales 500").status_code, 422)  # not an order: nothing reads it, no AI call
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
        self.assertEqual(self.read("hello").json(), {"report_type": None, "question": "কোন রিপোর্ট?", "photos": [], "heard": "", "sent_before": None})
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

    def test_voice(self):
        ogg = [("audio", ("voice.ogg", OGG, "audio/ogg"))]
        with mock.patch.dict(os.environ, {"SPEECH_URL": ""}):
            self.assertFalse(self.c.get("/chat/enabled", headers=self.sub).json()["voice"])
            self.assertEqual(self.c.post("/chat/read", headers=self.sub, files=ogg).status_code, 503)
        with mock.patch.dict(os.environ, {"SPEECH_URL": f"http://127.0.0.1:{STUB.server_port}"}):
            self.assertTrue(self.c.get("/chat/enabled", headers=self.sub).json()["voice"])
            bad = self.c.post("/chat/read", headers=self.sub, files=[("audio", ("v.txt", b"hello there", "text/plain"))])
            self.assertEqual(bad.status_code, 422)
            self.fake.answer({"report_type": "dsr_sales", "business_date": DAY, "question": "",
                              "rows": [cells(dsr="Rasel", amount=84000)]})
            d = self.c.post("/chat/read", headers=self.sub, files=ogg).json()
            self.assertEqual(SpeechStub.received[-1], OGG)                      # the audio went to our own service
            self.assertIn("চুরাশি হাজার", self.fake.sent())                      # only the text went to the AI
            self.assertNotIn("image", str(self.fake.requests[-1]["messages"]))
            self.assertEqual((d["heard"], d["from_voice"], d["check"], len(d["photos"])),
                             (SpeechStub.heard, True, [], 1))                   # recording kept as evidence
            SpeechStub.heard = "  "
            self.assertEqual(self.c.post("/chat/read", headers=self.sub, files=ogg).status_code, 422)  # heard nothing
            SpeechStub.heard = "আজ রাসেল বিক্রি চুরাশি হাজার"
            self.c.put("/ai/settings", headers=self.h, json={"ai_mode": "aggregates"})
            n, calls = len(SpeechStub.received), len(self.fake.requests)
            self.assertEqual(self.c.post("/chat/read", headers=self.sub, files=ogg).status_code, 422)
            self.assertEqual((len(SpeechStub.received), len(self.fake.requests)), (n + 1, calls))  # rules only, no AI

    def test_unclear_cells_and_repeat_photo(self):
        photo = b"\x89PNG\r\n\x1a\n" + b"repeat-me" * 8
        draft = {"report_type": "dsr_sales", "business_date": DAY, "question": "",
                 "rows": [{"cells": [{"field": "dsr", "value": "Rubel", "unclear": False},
                                     {"field": "amount", "value": "7300", "unclear": True}]}]}
        self.fake.answer(draft)
        d = self.read(photos=[photo]).json()
        self.assertEqual((d["check"], d["sent_before"]), ([{"row": 1, "field": "amount"}], None))  # only what was hard to read
        schema = self.fake.requests[-1]["output_config"]["format"]["schema"]
        self.assertIn("unclear", schema["properties"]["rows"]["items"]["properties"]["cells"]["items"]["required"])
        r = self.c.post("/chat/submit", headers=self.sub, json={"report_type": "dsr_sales", "business_date": "2026-12-08",
                                                                "rows": d["rows"], "photos": d["photos"]})
        self.assertEqual(r.status_code, 201, r.text)
        self.fake.answer(draft)
        again = self.read(photos=[photo]).json()
        self.assertIsNotNone(again["sent_before"])  # the same picture, byte for byte, was confirmed before

    def test_second_message_same_day_keeps_the_first(self):
        day = "2026-12-05"

        def send(rt, rows):
            r = self.c.post("/chat/submit", headers=self.sub, json={"report_type": rt, "business_date": day, "rows": rows})
            self.assertEqual(r.status_code, 201, r.text)
            return r.json()

        def stored(rt):
            subs = self.c.get("/submissions", headers=self.h, params={"report_type": rt, "business_date": day}).json()
            with psycopg2.connect(OWNER) as conn, conn.cursor() as cur:
                cur.execute("SELECT data FROM submission_rows WHERE submission_id = %s", (subs[0]["id"],))
                return [{"data": r[0]} for r in cur.fetchall()]

        send("dsr_sales", [{"dsr": "Rasel", "amount": "84000"}])
        r = send("dsr_sales", [{"dsr": "Kamal", "amount": "51000"}])                 # a second DSR, same depot and day
        self.assertEqual((r["processing"], r["rows"]), ("accepted", 2))
        r = send("dsr_sales", [{"dsr": "rasel ", "amount": "86000"}])                # Rasel corrects his own figure
        self.assertEqual(r["rows"], 2)
        self.assertEqual(sorted((x["data"]["dsr"], x["data"]["amount"]) for x in stored("dsr_sales")),
                         [("Kamal", 51000), ("rasel", 86000)])

    def test_keyless_day_is_sent_whole(self):
        """Collections have no key: a resend or a correction must never add the same money twice."""
        day = "2026-12-04"
        total = lambda: sum(float(r["data"]["amount"]) for r in self._stored("collections", day))
        read = lambda amount: (self.fake.answer({"report_type": "collections", "business_date": day, "question": "",
                                                 "rows": [cells(party="Janata", amount=amount)]}), self.read("Janata")
                               .json())[1]
        send = lambda d, rows: self.c.post("/chat/submit", headers=self.sub, json={
            "report_type": "collections", "business_date": day, "rows": rows, "base": d["base"]})
        first = read(50000)
        self.assertEqual((first["earlier_from"], first["base"]), (1, ""))
        self.assertEqual(send(first, first["rows"]).status_code, 201)
        self.assertEqual(send(first, first["rows"]).status_code, 409)      # the same send again (double tap, outbox)
        self.assertEqual(total(), 50000)
        fix = read(52000)                                                   # "it was 52k, not 50k"
        self.assertEqual([r["amount"] for r in fix["rows"]], ["52000", "50000"])  # the whole day, new rows first
        self.assertEqual(send(fix, fix["rows"][:fix["earlier_from"]]).status_code, 201)  # the sender dropped the old row
        self.assertEqual(total(), 52000)
        more = read(3000)                                                   # a second collection the same evening
        self.assertEqual(send(more, more["rows"]).status_code, 201)
        self.assertEqual(total(), 55000)
        self.assertEqual(send(fix, fix["rows"][:1]).status_code, 409)      # a stale draft cannot undo that

    def test_two_confirms_at_once_keep_both(self):
        import threading
        from fastapi.testclient import TestClient
        from app.main import app
        day = "2026-12-03"
        go = threading.Barrier(4)
        codes = []

        def confirm(dsr):
            c = TestClient(app)
            go.wait()
            codes.append(c.post("/chat/submit", headers=self.sub, json={
                "report_type": "dsr_sales", "business_date": day, "rows": [{"dsr": dsr, "amount": "1000"}]}).status_code)
        threads = [threading.Thread(target=confirm, args=(f"DSR{i}",)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(codes, [201] * 4)
        self.assertEqual(sorted(r["data"]["dsr"] for r in self._stored("dsr_sales", day)), ["DSR0", "DSR1", "DSR2", "DSR3"])

    def _stored(self, rt, day):
        subs = self.c.get("/submissions", headers=self.h, params={"report_type": rt, "business_date": day}).json()
        with psycopg2.connect(OWNER) as conn, conn.cursor() as cur:
            cur.execute("SELECT data FROM submission_rows WHERE submission_id = %s", (subs[0]["id"],))
            return [{"data": r[0]} for r in cur.fetchall()]

    def test_rejected_chat_rows_count_from_one(self):
        r = self.c.post("/chat/submit", headers=self.sub, json={"report_type": "dsr_sales", "business_date": "2026-12-07",
                                                                "rows": [{"dsr": "", "amount": "5"}]}).json()
        self.assertEqual((r["processing"], [(i["code"], i["row"]) for i in r["issues"]]), ("rejected", [("required", 1)]))
        stored = self.c.get("/submissions", headers=self.h, params={"report_type": "dsr_sales", "business_date": "2026-12-07"}).json()
        self.assertEqual(stored[0]["issues"][0]["row"], 1)  # the board and the email say row 1 too


if __name__ == "__main__":
    unittest.main()
