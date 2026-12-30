"""AI features with a fake Claude client (no real calls), and WhatsApp distribution against a stub Meta API."""
import datetime as dt
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest import mock

from app import ai
from tests.helpers import fresh_db, reset_pool

DAY = "2026-12-10"


class FakeClaude:
    """Stands in for anthropic.Anthropic(): records each request, answers from a queue."""

    def __init__(self):
        self.requests, self.answers = [], []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        text, stop = self.answers.pop(0)
        return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
                               stop_reason=stop, model=kwargs["model"],
                               usage=SimpleNamespace(input_tokens=120, output_tokens=40))

    def answer(self, value, stop="end_turn"):
        self.answers.append((value if isinstance(value, str) else json.dumps(value), stop))

    def sent(self, i=-1) -> str:
        return "".join(b.get("text", "") for b in self.requests[i]["messages"][0]["content"])


class MetaStub(BaseHTTPRequestHandler):
    calls, fail = [], False

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        MetaStub.calls.append((self.path, self.headers.get("Authorization"), body))
        status, out = (400, b'{"error":"bad template"}') if MetaStub.fail and self.path.endswith("/messages") else \
            (200, b'{"id":"media-123"}' if self.path.endswith("/media") else b'{"messages":[{"id":"wamid.1"}]}')
        self.send_response(status)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


def setUpModule():
    global STORAGE, STUB
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    os.environ["PDF_RENDERER_URL"] = ""
    STUB = ThreadingHTTPServer(("127.0.0.1", 0), MetaStub)
    threading.Thread(target=STUB.serve_forever, daemon=True).start()
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "AI Co", "admin@ai.test", "password-ai-123")


def tearDownModule():
    reset_pool()
    STUB.shutdown()
    STORAGE.cleanup()


class AiAndWhatsApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        login = lambda e, p: {"Authorization": "Bearer " + c.post("/auth/login", json={"email": e, "password": p}).json()["token"]}
        h = login("admin@ai.test", "password-ai-123")
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        cls.b = {k: c.post("/branches", headers=cls.h, json={"code": k, "name": n}).json()["id"]
                 for k, n in (("K1", "Gulshan"), ("K2", "Mirpur"))}
        c.post("/report-types", headers=cls.h, json={"code": "sales", "name": "Daily sales", "cutoff": "23:00", "fields": [
            {"name": "sku", "label": "Item Code", "type": "text", "required": True},
            {"name": "amount", "label": "Amount", "type": "number", "required": True}]})
        r = c.post("/submissions", headers=cls.h, files={"file": ("s.csv", "পণ্য কোড,টাকা\nSECRET-SKU-77,1000\n".encode())},
                   data={"report_type": "sales", "business_date": DAY, "branch_id": cls.b["K1"]})
        cls.sub_id = r.json()["id"]
        c.post("/mappings", headers=cls.h, json={"branch_id": cls.b["K1"], "report_type": "sales", "header_row": 1,
                                                 "columns": {"sku": "পণ্য কোড", "amount": "টাকা"}})
        c.post("/kpis", headers=cls.h, json={"code": "daily_sales", "name": "Daily sales", "report_type": "sales",
                                             "field": "amount", "agg": "sum", "unit": "Tk"})
        c.post("/users", headers=cls.h, json={"email": "mis@ai.test", "password": "long-pass-123", "role": "mis_officer"})
        c.post("/users", headers=cls.h, json={"email": "view@ai.test", "password": "long-pass-123", "role": "viewer"})
        c.post("/users", headers=cls.h, json={"email": "sub@ai.test", "password": "long-pass-123", "role": "submitter",
                                              "branch_id": cls.b["K1"]})
        cls.mis, cls.viewer, cls.sub = login("mis@ai.test", "long-pass-123"), login("view@ai.test", "long-pass-123"), \
            login("sub@ai.test", "long-pass-123")
        cls.flash = c.post("/reports/runs", headers=cls.mis, json={"report_type": "sales", "business_date": DAY}).json()

    def setUp(self):
        self.fake = FakeClaude()
        self.patches = [mock.patch.object(ai, "_client", self.fake), mock.patch.dict(os.environ, {"AI_ENABLED": "true"})]
        for p in self.patches:
            p.start()
        self.c.put("/ai/settings", headers=self.h, json={"ai_mode": "aggregates"})

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def hint(self):
        return self.c.post("/ai/mapping-suggest", headers=self.mis, json={"submission_id": self.sub_id, "header_row": 1})

    def test_switches_and_limit(self):
        with mock.patch.dict(os.environ, {"AI_ENABLED": ""}):
            self.assertEqual(self.hint().status_code, 503)               # server switch
        self.c.put("/ai/settings", headers=self.h, json={"ai_mode": "off"})
        self.assertEqual(self.hint().status_code, 403)                   # company switch (default off)
        self.assertEqual(self.c.put("/ai/settings", headers=self.mis, json={"ai_mode": "aggregates"}).status_code, 403)
        self.c.put("/ai/settings", headers=self.h, json={"ai_mode": "aggregates"})
        with mock.patch.object(ai, "DAILY_LIMIT", 0):
            self.assertEqual(self.hint().status_code, 429)
        with mock.patch.object(ai, "MONTHLY_LIMIT", 0):
            r = self.hint()
            self.assertEqual((r.status_code, r.json()["detail"]), (429, "Monthly AI limit reached for this company"))
        self.assertEqual(self.fake.requests, [])                          # nothing was ever sent
        status = self.c.get("/ai/status", headers=self.h).json()
        self.assertEqual((status["model"], status["monthly_limit"]), (ai.MODEL, ai.MONTHLY_LIMIT))

    def test_failed_answer_still_counts(self):
        self.fake.answer("", stop="refusal")                              # the call was made and billed, but unusable
        self.assertEqual(self.hint().status_code, 502)
        with mock.patch.object(ai, "DAILY_LIMIT", 1):
            self.assertEqual(self.hint().status_code, 429)               # so it counts against the daily limit
        with mock.patch.object(ai, "MONTHLY_LIMIT", 1):
            self.assertEqual(self.hint().status_code, 429)               # and the monthly one
        self.assertEqual(len(self.fake.requests), 1)

    def test_mapping_hint_sends_headers_only(self):
        self.fake.answer({"suggestions": [{"field": "sku", "column": "পণ্য কোড", "confidence": "high"},
                                          {"field": "amount", "column": "পণ্য কোড", "confidence": "low"}]})
        r = self.hint().json()
        self.assertEqual(r["suggestions"], {"sku": {"column": "পণ্য কোড", "confidence": "high"}})  # a column used once
        sent, req = self.fake.sent(), self.fake.requests[-1]
        self.assertIn("টাকা", sent)
        self.assertNotIn("SECRET-SKU-77", sent)     # cell values never leave the server
        self.assertNotIn("1000", sent)
        schema = req["output_config"]["format"]["schema"]
        self.assertEqual(schema["properties"]["suggestions"]["items"]["properties"]["column"]["enum"], ["টাকা", "পণ্য কোড", ""])
        self.assertEqual((req["fallbacks"], req["model"]), ("default", ai.MODEL))
        audit = self.c.get("/audit", headers=self.h).json()
        call = next(a for a in audit if a["action"] == "ai.call")
        self.assertEqual((call["details"]["input_tokens"], call["details"]["sent_chars"]), (120, len(sent)))

    def test_summary_numbers_are_checked(self):
        self.fake.answer("On 2026-12-10, 1 of 2 branches reported; today's total was 1,000.00. K2 Mirpur sent no file.")
        ok = self.c.post(f"/ai/reports/{self.flash['id']}/summary", headers=self.mis, json={"lang": "en"}).json()
        self.assertEqual((ok["source"], ok["rejected_numbers"]), ("ai", []))
        self.assertNotIn("SECRET-SKU-77", self.fake.sent())  # only the computed totals were sent
        self.fake.answer("Sales were 9,999 today, up 12% on last week.")  # invented figures
        bad = self.c.post(f"/ai/reports/{self.flash['id']}/summary", headers=self.mis, json={"lang": "en"}).json()
        self.assertEqual((bad["source"], bad["rejected_numbers"]), ("template", ["12", "9999"]))
        self.assertIn("1 of 2 branches reported", bad["text"])
        self.assertEqual(self.c.get(f"/ai/reports/{self.flash['id']}/summary", headers=self.viewer).json()["text"], bad["text"])

    def test_ask_computes_the_answer_itself(self):
        self.fake.answer({"kpi": "daily_sales", "date": DAY, "scope": "K1"})
        r = self.c.post("/ai/ask", headers=self.viewer, json={"question": "গুলশানের ১০ ডিসেম্বরের বিক্রি কত?"}).json()
        self.assertEqual((r["value"], r["label"], r["scope"], r["unit"]), ("1000", "Verified", "K1", "Tk"))
        self.assertNotIn("1000", self.fake.sent())  # the model never saw the figure
        self.fake.answer({"kpi": "daily_sales", "date": DAY, "scope": "K2"})
        r = self.c.post("/ai/ask", headers=self.viewer, json={"question": "Mirpur sales on 10 Dec?"}).json()
        self.assertEqual((r["value"], r["status"]), (None, "missing"))  # no file: no value, never 0
        self.fake.answer({"kpi": "none", "date": DAY, "scope": "TOTAL"})
        self.assertFalse(self.c.post("/ai/ask", headers=self.viewer, json={"question": "What is the weather?"}).json()["understood"])
        self.fake.answer({"kpi": "daily_sales", "date": "2099-01-01", "scope": "TOTAL"})
        self.assertEqual(self.c.post("/ai/ask", headers=self.viewer, json={"question": "sales in 2099"}).status_code, 422)
        self.fake.answer("", "refusal")
        self.assertEqual(self.c.post("/ai/ask", headers=self.viewer, json={"question": "x y z"}).status_code, 502)
        self.assertEqual(self.c.post("/ai/ask", headers=self.sub, json={"question": "sales today"}).status_code, 403)

    def test_whatsapp_distribution(self):
        self.assertEqual(self.c.put("/reports/recipients/sales", headers=self.h,
                                    json={"emails": ["01712345678"]}).status_code, 422)  # needs +880...
        self.c.put("/reports/recipients/sales", headers=self.h, json={"emails": ["boss@ai.test", "+8801712345678"]})
        run = self.c.post("/reports/runs", headers=self.mis, json={"report_type": "sales", "business_date": DAY}).json()
        self.c.post(f"/reports/runs/{run['id']}/approve", headers=self.h, json={"sha256": run["sha256"]})
        self.fake.answer("On 2026-12-10, 1 of 2 branches reported.")
        self.c.post(f"/ai/reports/{run['id']}/summary", headers=self.mis, json={"lang": "en"})
        env = {"WHATSAPP_TOKEN": "tok", "WHATSAPP_PHONE_NUMBER_ID": "555", "WHATSAPP_TEMPLATE": "mis_report",
               "WHATSAPP_API_BASE": f"http://127.0.0.1:{STUB.server_port}"}
        MetaStub.calls.clear()
        with mock.patch.dict(os.environ, env), mock.patch("app.report_runs.send_email", return_value=True) as email:
            sent = self.c.post(f"/reports/runs/{run['id']}/distribute", headers=self.mis).json()
        self.assertEqual((sent["delivered"], sent["whatsapp"], sent["whatsapp_error"]), (True, True, None))
        self.assertEqual(email.call_args.args[0], ["boss@ai.test"])          # emails only to email addresses
        self.assertIn("AI-drafted, every figure checked", email.call_args.args[2])
        paths = [p for p, _, _ in MetaStub.calls]
        self.assertEqual(paths, ["/v23.0/555/media", "/v23.0/555/messages"])
        msg = json.loads(MetaStub.calls[1][2])
        self.assertEqual((msg["to"], msg["template"]["name"], MetaStub.calls[1][1]), ("8801712345678", "mis_report", "Bearer tok"))
        self.assertEqual(msg["template"]["components"][0]["parameters"][0]["document"]["id"], "media-123")

        run2 = self.c.post("/reports/runs", headers=self.mis, json={"report_type": "sales", "business_date": DAY}).json()
        self.c.post(f"/reports/runs/{run2['id']}/approve", headers=self.h, json={"sha256": run2["sha256"]})
        MetaStub.fail = True
        try:
            with mock.patch.dict(os.environ, env), mock.patch("app.report_runs.send_email", return_value=True):
                r = self.c.post(f"/reports/runs/{run2['id']}/distribute", headers=self.mis).json()
        finally:
            MetaStub.fail = False
        self.assertEqual(r["status"], "distributed")                         # email went; WhatsApp failure reported
        self.assertIn("failed (400)", r["whatsapp_error"])


if __name__ == "__main__":
    unittest.main()
