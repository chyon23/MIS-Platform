"""Distributor field features without AI: order read by rules (text and voice), same-as-last-time, a DSR's page,
lost shops, stock cover, the morning summary lines, and reports by WhatsApp (signed webhook, confirm with "হ্যাঁ")."""
import datetime as dt
import hashlib
import hmac
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from app.rules_reader import complete, read
from tests.helpers import fresh_db, reset_pool

TODAY = dt.datetime.now(dt.timezone(dt.timedelta(hours=6))).date()
SKUS = [{"code": "CK250", "name": "Coke 250ml", "unit_price": 480}, {"code": "SP250", "name": "Sprite 250ml", "unit_price": None}]


def psycopg2_owner():
    import contextlib

    import psycopg2

    @contextlib.contextmanager
    def cursor():
        with psycopg2.connect(OWNER) as conn, conn.cursor() as cur:
            yield cur
    return cursor()


class Speech(BaseHTTPRequestHandler):
    heard, prompts = "মেমো ৭০১, রহিম স্টোর, Coke 250ml দুই কেস, Sprite 250ml এক কেস ৫৫০ টাকা দরে", []

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        Speech.prompts.append(bytes.fromhex(self.headers.get("X-Prompt", "")).decode())
        body = json.dumps({"text": Speech.heard}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def setUpModule():
    global STORAGE, STUB, OWNER
    STUB = ThreadingHTTPServer(("127.0.0.1", 0), Speech)
    threading.Thread(target=STUB.serve_forever, daemon=True).start()
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = OWNER = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Field Co", "admin@field.test", "password-fd-123")


def tearDownModule():
    STUB.shutdown()
    reset_pool()
    STORAGE.cleanup()


class RulesReader(unittest.TestCase):
    def test_numbers_and_products(self):
        r = read("মেমো ৪৫, রহিম স্টোর, Coke 250ml দুই কেস, Sprite এক কেস ৫৫০ টাকা দরে", SKUS)
        self.assertTrue(complete(r))
        self.assertEqual([(x["sku"], x["qty"], x["rate"], x["amount"]) for x in r["rows"]],
                         [("CK250", "2", "480", "960.00"), ("SP250", "1", "550", "550.00")])
        self.assertEqual((r["memo_no"], r["party"]), ("45", "রহিম স্টোর"))
        self.assertEqual(r["unclear"], [{"row": 1, "field": "rate"}, {"row": 2, "field": "sku"}])  # list rate; "Sprite" alone
        self.assertEqual(read("করিম ট্রেডার্স, CK250 ২ ১২০", SKUS)["rows"][0]["qty"], "2")  # not 122
        self.assertEqual(read("করিম ট্রেডার্স, Coke 250ml আড়াইশো", SKUS)["rows"][0]["qty"], "250")
        self.assertEqual(read("করিম ট্রেডার্স, Coke 250ml দুই হাজার পাঁচশো", SKUS)["rows"][0]["qty"], "2500")
        self.assertEqual(read("করিম ট্রেডার্স, Coke 250ml সাড়ে তিন", SKUS)["rows"][0]["qty"], "3.5")
        for said, qty in (("সাড়ে পাঁচশো", "550"), ("সাড়ে তিন হাজার", "3500"), ("দুই হাজার সাড়ে পাঁচশো", "2550"),
                          ("দেড় হাজার", "1500"), ("সাড়ে ৩", "3.5")):
            self.assertEqual(read(f"করিম ট্রেডার্স, Coke 250ml {said}", SKUS)["rows"][0]["qty"], qty, said)
        two = read("করিম ট্রেডার্স, Sprite 250ml সাড়ে পাঁচশো ১২০ টাকা দরে", SKUS)["rows"][0]
        self.assertEqual((two["qty"], two["rate"]), ("550", "120"))
        soap = read("রহিম স্টোর, Bath soap 100 g দুই কেস, Mango juice 250 ml আড়াইশো", [
            {"code": "S100", "name": "Bath soap 100 g", "unit_price": 45}, {"code": "J700", "name": "Mango juice 250 ml", "unit_price": 25}])
        self.assertEqual([(x["sku"], x["qty"]) for x in soap["rows"]], [("S100", "2"), ("J700", "250")])  # not 100 / 250 from the name
        odd = read("রহিম স্টোর, ফান্টা দুই কেস", SKUS)
        self.assertEqual((odd["rows"], odd["unplaced"], complete(odd)), ([], ["ফান্টা দুই কেস"], False))


class Field(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        login = lambda e, p: {"Authorization": "Bearer " + c.post("/auth/login", json={"email": e, "password": p}).json()["token"]}
        h = login("admin@field.test", "password-fd-123")
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        cls.branch = c.post("/branches", headers=cls.h, json={"code": "DP1", "name": "Depot 1"}).json()["id"]
        assert c.post("/models/distributor", headers=cls.h).status_code == 200
        c.post("/masters/skus/upload", headers=cls.h, files={"file": (
            "s.csv", b"Code,Name,Unit price\nCK250,Coke 250ml,480\nSP250,Sprite 250ml,\n")})
        c.post("/users", headers=cls.h, json={"email": "dsr@field.test", "password": "long-pass-123", "role": "submitter",
                                              "branch_id": cls.branch})
        cls.sub = login("dsr@field.test", "long-pass-123")
        cls.sub_id = next(u["id"] for u in c.get("/users", headers=cls.h).json() if u["email"] == "dsr@field.test")

    def memo(self, day, memo, party, lines, dsr="Rasel"):
        rows = [{"memo_no": memo, "dsr": dsr, "party": party, "sku": sku, "qty": str(q), "rate": "100",
                 "amount": str(q * 100)} for sku, q in lines]
        r = self.c.post("/chat/submit", headers=self.h, json={"branch_id": self.branch, "report_type": "order_memo",
                                                               "business_date": str(day), "rows": rows})
        self.assertEqual(r.status_code, 201, r.text)

    def test_1_order_by_voice_without_ai(self):
        with mock.patch.dict(os.environ, {"SPEECH_URL": ""}):
            on = self.c.get("/chat/enabled", headers=self.sub).json()
        self.assertEqual((on["ai"], on["rules"], on["voice"]), (False, True, False))
        with mock.patch.dict(os.environ, {"SPEECH_URL": f"http://127.0.0.1:{STUB.server_port}"}):
            self.assertTrue(self.c.get("/chat/enabled", headers=self.sub).json()["voice"])
            d = self.c.post("/chat/read", headers=self.sub, files=[("audio", ("v.ogg", b"OggS" + b"\0" * 60, "audio/ogg"))]).json()
        self.assertIn("Coke 250ml", Speech.prompts[-1])  # Whisper was told the product names
        self.assertEqual((d["by_rules"], d["from_voice"], d["issues"]), (True, True, []))
        self.assertEqual([(r["memo_no"], r["line_no"], r["sku"], r["amount"]) for r in d["rows"]],
                         [("701", "1", "CK250", "960.00"), ("701", "2", "SP250", "550.00")])
        self.assertIn({"row": 1, "field": "qty"}, d["check"])  # heard numbers are always looked at
        r = self.c.post("/chat/submit", headers=self.sub, json={"report_type": "order_memo", "business_date": d["business_date"],
                                                                "rows": d["rows"], "photos": d["photos"]})
        self.assertEqual((r.status_code, r.json()["processing"]), (201, "accepted"), r.text)

    def test_2_typed_order_and_unknown_words(self):
        d = self.c.post("/chat/read", headers=self.sub, data={"text": "রহিম স্টোর, Coke 250ml তিন, ফান্টা দুই"}).json()
        self.assertEqual(len(d["rows"]), 1)
        self.assertIn("ফান্টা দুই", d["question"])  # said, but not placed: the sender is told
        bad = self.c.post("/chat/read", headers=self.sub, data={"text": "আজকে বৃষ্টি"})
        self.assertEqual(bad.status_code, 422)

    def test_3_same_as_last_time(self):
        self.memo(TODAY - dt.timedelta(days=3), "M-9", "Karim Traders", [("CK250", 4), ("SP250", 2)])
        self.assertIn("Karim Traders", [p["party"] for p in self.c.get("/insights/parties", headers=self.sub).json()])
        d = self.c.get("/insights/last-order", headers=self.sub, params={"party": "karim traders"}).json()
        self.assertEqual(d["repeat_of"]["memo_no"], "M-9")
        self.assertEqual([(r["memo_no"], r["sku"], r["qty"]) for r in d["rows"]], [("", "CK250", "4"), ("", "SP250", "2")])
        self.assertEqual(len(d["check"]), 2)
        self.assertEqual(self.c.get("/insights/last-order", headers=self.sub, params={"party": "Nobody"}).status_code, 404)

    def test_4_dsr_page(self):
        self.memo(TODAY, "M-10", "Rahim Store", [("CK250", 1)], dsr="Rubel")
        self.c.post("/chat/submit", headers=self.h, json={"branch_id": self.branch, "report_type": "dsr_sales",
                    "business_date": str(TODAY), "rows": [{"dsr": "Rubel", "amount": "9000", "returns": "100"}]})
        p = self.c.get("/insights/dsr", headers=self.sub, params={"dsr": "rubel"}).json()
        self.assertEqual((p["today"]["memos"], p["today"]["amount"], p["month"]["sales"], p["month"]["returns"]),
                         (1, "100.00", "9000.00", "100.00"))
        self.assertIn("Rubel", self.c.get("/insights/dsrs", headers=self.sub).json())

    def test_5_lost_shops_and_stock(self):
        for ago in (41, 31, 21):  # a shop that ordered every 10 days and then stopped 20 days ago
            self.memo(TODAY - dt.timedelta(days=ago), f"L-{ago}", "Old Shop", [("SP250", 2)])
        for ago in range(14):  # Sprite sells 2 a day
            self.memo(TODAY - dt.timedelta(days=ago), f"S-{ago}", "Busy Shop", [("SP250", 2)])
        stock = self.c.post("/chat/submit", headers=self.h, json={"branch_id": self.branch, "report_type": "stock",
                            "business_date": str(TODAY - dt.timedelta(days=1)), "rows": [{"sku": "SP250", "qty": "5"}, {"sku": "CK250", "qty": "999"}]})
        self.assertEqual(stock.status_code, 201, stock.text)
        self.assertEqual(self.c.get("/insights/lost-shops", headers=self.sub).status_code, 403)  # staff only
        lost = self.c.get("/insights/lost-shops", headers=self.h).json()["shops"]
        self.assertEqual([(x["party"], x["days_since"], x["usual_gap_days"]) for x in lost], [("Old Shop", 21, 10)])
        cover = self.c.get("/insights/stock-cover", headers=self.h).json()["items"]
        sp = next(x for x in cover if x["sku"] == "SP250")
        self.assertGreater(float(sp["per_day"]), 2)  # Busy Shop's 2 a day plus the other orders
        self.assertLess(sp["days_left"], 3)
        self.assertNotIn("CK250", [x["sku"] for x in cover])  # plenty left
        preview = self.c.get("/setup/summary/preview", headers=self.h).json()["body"]
        self.assertIn("Old Shop", preview)
        self.assertIn("SP250", preview)

    def test_6_whatsapp(self):
        bad = self.c.patch(f"/users/{self.sub_id}", headers=self.h, json={"whatsapp": "01712"})
        self.assertEqual(bad.status_code, 422)
        set_no = self.c.patch(f"/users/{self.sub_id}", headers=self.h, json={"whatsapp": "+8801712000111"})
        self.assertEqual(set_no.status_code, 200)
        code = set_no.json()["whatsapp_code"]
        me = next(u for u in self.c.get("/users", headers=self.h).json() if u["id"] == self.sub_id)
        self.assertEqual((me["whatsapp_verified"], me["whatsapp_code"]), (False, code))
        env = {"WHATSAPP_APP_SECRET": "s3cret", "WHATSAPP_VERIFY_TOKEN": "vt"}
        sent = []
        msg = lambda frm, **m: {"entry": [{"changes": [{"value": {"messages": [{"from": frm, "id": os.urandom(6).hex(), **m}]}}]}]}

        def post(body, secret="s3cret"):
            raw = json.dumps(body).encode()
            sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
            return self.c.post("/whatsapp/webhook", content=raw, headers={"X-Hub-Signature-256": sig,
                                                                          "Content-Type": "application/json"})
        with mock.patch.dict(os.environ, env), mock.patch("app.whatsapp.send_text", lambda to, body: sent.append((to, body))):
            ok = self.c.get("/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "42"})
            self.assertEqual(ok.text, "42")
            self.assertEqual(post(msg("8801712000111", type="text", text={"body": "x"}), secret="wrong").status_code, 403)
            post(msg("8801999999999", type="text", text={"body": "hello"}))
            self.assertIn("not registered", sent[-1][1])
            post(msg("8801712000111", type="text", text={"body": "মেমো W-0, সবুজ স্টোর, Coke 250ml এক"}))
            self.assertIn("not verified", sent[-1][1])                       # set, but not yet proven by its owner
            wrong = "000000" if code != "000000" else "111111"
            post(msg("8801999999999", type="text", text={"body": f"MIS {code}"}))
            self.assertIn("did not match", sent[-1][1])                      # the right code from another phone
            for _ in range(5):                                                  # guessing: locked after 5 tries
                post(msg("8801712000111", type="text", text={"body": wrong}))
            self.assertIn("did not match", sent[-1][1])
            post(msg("8801712000111", type="text", text={"body": f"MIS {code}"}))
            self.assertIn("did not match", sent[-1][1])                      # even the right code, now
            code = self.c.patch(f"/users/{self.sub_id}", headers=self.h, json={"whatsapp": "+8801712000111"}).json()["whatsapp_code"]
            post(msg("8801712000111", type="text", text={"body": f"MIS {code}"}))  # a new code from Setup
            self.assertIn("verified", sent[-1][1])
            self.assertTrue(next(u for u in self.c.get("/users", headers=self.h).json() if u["id"] == self.sub_id)["whatsapp_verified"])
            post(msg("8801712000111", type="text", text={"body": "হ্যাঁ"}))
            self.assertIn("Nothing waiting", sent[-1][1])
            post(msg("8801712000111", type="text", text={"body": "মেমো W-1, সবুজ স্টোর, Coke 250ml তিন কেস"}))
            self.assertEqual(sent[-1][0], "+8801712000111")
            self.assertIn("CK250", sent[-1][1])
            self.assertIn("হ্যাঁ", sent[-1][1])
            post(msg("8801712000111", type="text", text={"body": "হ্যাঁ"}))
            self.assertIn("Received", sent[-1][1])
            # a key-less report (collections): "বদলাও" replaces today's earlier rows instead of adding to them
            fake = lambda amount: (lambda *a: {"report_type": "collections", "report_name": "Daily collections",
                                               "business_date": str(TODAY), "rows": [{"party": "Janata", "amount": amount}],
                                               "issues": [], "photos": [], "question": ""})
            with mock.patch("app.whatsapp_in.draft_from", fake("50000")):
                post(msg("8801712000111", type="text", text={"body": "Janata 50000"}))
            post(msg("8801712000111", type="text", text={"body": "হ্যাঁ"}))
            with mock.patch("app.whatsapp_in.draft_from", fake("52000")):
                post(msg("8801712000111", type="text", text={"body": "Janata 52000"}))
            self.assertIn("আগে জমা", sent[-1][1])
            self.assertIn("বদলাও", sent[-1][1])
            post(msg("8801712000111", type="text", text={"body": "বদলাও"}))
            self.assertIn("Received", sent[-1][1])
            self.assertEqual(self._collections(), [52000])
        with mock.patch.dict(os.environ, {"WHATSAPP_APP_SECRET": ""}):
            self.assertEqual(post(msg("8801712000111", type="text", text={"body": "x"})).status_code, 503)
        d = self.c.get("/insights/last-order", headers=self.sub, params={"party": "সবুজ স্টোর"}).json()
        self.assertEqual((d["repeat_of"]["memo_no"], d["rows"][0]["qty"]), ("W-1", "3"))

    def test_7_credit_target_cross_sell(self):
        up = lambda kind, csv: self.c.post(f"/masters/{kind}/upload", headers=self.h,
                                           files={"file": (f"{kind}.csv", csv.encode())}).json()
        self.assertTrue(up("parties", "Branch code,Party,Credit limit\nDP1,Karim  Traders,1000\nDP1,Calm Shop,99999\n")["saved"])
        self.assertFalse(up("parties", "Branch code,Party,Credit limit\nXX9,Someone,5\n")["saved"])  # unknown branch
        month = TODAY.strftime("%Y-%m")
        self.assertTrue(up("dsr_targets", f"Branch code,DSR,Month,Target amount\nDP1,rasel,{month},100000\n")["saved"])
        listed = {p["name"]: p["credit_limit"] for p in self.c.get("/masters/parties", headers=self.h).json()}
        self.assertEqual(float(listed["Karim Traders"]), 1000)  # extra spaces in the file are tidied
        self.assertEqual([t["dsr"] for t in self.c.get("/masters/dsr_targets", headers=self.h, params={"month": month}).json()["items"]],
                         ["rasel"])
        old = TODAY - dt.timedelta(days=75)
        r = self.c.post("/chat/submit", headers=self.h, json={"branch_id": self.branch, "report_type": "party_dues",
                        "business_date": str(TODAY), "rows": [
                            {"party": "Karim Traders", "invoice_no": "I-1", "invoice_date": str(old), "dsr": "Rasel", "due_amount": "700"},
                            {"party": "Calm Shop", "invoice_no": "I-2", "invoice_date": str(TODAY), "due_amount": "50"}]})
        self.assertEqual(r.status_code, 201, r.text)
        warn = self.c.post("/insights/credit", headers=self.sub, json={"rows": [
            {"party": "karim traders", "amount": "400"}, {"party": "Calm Shop", "amount": "10"}, {"party": "New One", "amount": "5"}]}).json()
        self.assertEqual(len(warn), 1)  # Calm Shop is within its limit with nothing old; New One owes nothing
        self.assertEqual((warn[0]["over_limit"], warn[0]["after_order"], warn[0]["old_due"]), (True, "1100.00", "700.00"))
        page = self.c.get("/insights/dsr", headers=self.sub, params={"dsr": "Rasel"}).json()
        self.assertEqual(page["target"]["target"], "100000.00")
        self.assertIsNotNone(page["overdue"])
        offers = {x["party"]: [o["sku"] for o in x["offer"]] for x in page["cross_sell"]}
        self.assertEqual(offers.get("Old Shop"), ["CK250"])  # the branch buys Coke widely, Old Shop never did
        self.assertNotIn("Karim Traders", offers)              # already buys both

    def test_9_retention_deletes_evidence(self):
        """Message-report photos and recordings go after the retention period like uploaded files (this runs last:
        it purges the whole test company)."""
        from app import jobs
        from app.files import storage_root
        with psycopg2_owner() as cur:
            cur.execute("SELECT DISTINCT jsonb_array_elements_text(details->'photos') FROM audit_log"
                        " WHERE action = 'chat.read' AND details ? 'photos'")
            shas = [r[0] for r in cur.fetchall()]
            cur.execute("SELECT tenant_id FROM users WHERE email = 'dsr@field.test'")
            tenant = str(cur.fetchone()[0])
        self.assertTrue(shas)  # the voice recording of test 1
        on_disk = lambda: [sha for sha in shas if (storage_root() / tenant / sha).exists()]
        self.assertEqual(on_disk(), shas)
        jobs.purge_files(dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=30))
        self.assertEqual(on_disk(), shas)  # within 90 days: kept
        jobs.purge_files(dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=200))
        self.assertEqual(on_disk(), [])

    def _collections(self):
        import psycopg2
        subs = self.c.get("/submissions", headers=self.h, params={"report_type": "collections", "business_date": str(TODAY)}).json()
        with psycopg2.connect(OWNER) as conn, conn.cursor() as cur:
            cur.execute("SELECT (data->>'amount')::numeric FROM submission_rows WHERE submission_id = %s", (subs[0]["id"],))
            return [float(r[0]) for r in cur.fetchall()]


if __name__ == "__main__":
    unittest.main()
