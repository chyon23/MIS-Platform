"""Connector API: branch-scoped keys, uploads through the normal pipeline, and the Tally agent's parsing/outbox."""
import datetime as dt
import email
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from tests.helpers import fresh_db, reset_pool

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "connectors" / "tally"))
import tally_agent  # noqa: E402

DAY = dt.date(2026, 12, 10)

SALES_XML = """<ENVELOPE><BODY><DATA><COLLECTION>
<VOUCHER VCHKEY="k1"><DATE TYPE="Date">20261210</DATE><VOUCHERNUMBER>101</VOUCHERNUMBER>
  <VOUCHERTYPENAME>Sales</VOUCHERTYPENAME><PARTYLEDGERNAME>Cash&#4;</PARTYLEDGERNAME><AMOUNT TYPE="Amount">-1,500.00</AMOUNT></VOUCHER>
<VOUCHER><DATE TYPE="Date">20261210</DATE><VOUCHERNUMBER>102</VOUCHERNUMBER>
  <PARTYLEDGERNAME>রহিম স্টোর</PARTYLEDGERNAME><AMOUNT TYPE="Amount">2500.50</AMOUNT></VOUCHER>
<VOUCHER><DATE TYPE="Date">20261209</DATE><VOUCHERNUMBER>99</VOUCHERNUMBER><AMOUNT>700</AMOUNT></VOUCHER>
</COLLECTION></DATA></BODY></ENVELOPE>"""

STOCK_XML = """<ENVELOPE><BODY><DATA><COLLECTION>
<STOCKITEM NAME="Miniket rice 5kg"><CLOSINGBALANCE TYPE="Quantity"> 48 Bags</CLOSINGBALANCE>
  <CLOSINGVALUE TYPE="Amount">-21600.00</CLOSINGVALUE></STOCKITEM>
<STOCKITEM NAME="মসুর ডাল"><CLOSINGBALANCE> (-)3 Kg</CLOSINGBALANCE><CLOSINGVALUE>390.00</CLOSINGVALUE></STOCKITEM>
<STOCKITEM NAME="Salt"><CLOSINGBALANCE></CLOSINGBALANCE></STOCKITEM>
</COLLECTION></DATA></BODY></ENVELOPE>"""


class AgentParsing(unittest.TestCase):
    def test_sales(self):
        rows = tally_agent.sales_rows(SALES_XML, DAY)
        self.assertEqual(rows, [{"voucher_no": "101", "party": "Cash", "amount": "1500.00"},
                                {"voucher_no": "102", "party": "রহিম স্টোর", "amount": "2500.50"}])  # other day dropped

    def test_stock(self):
        self.assertEqual(tally_agent.stock_rows(STOCK_XML), [
            {"item": "Miniket rice 5kg", "closing_qty": "48", "closing_value": "21600.00"},
            {"item": "মসুর ডাল", "closing_qty": "-3", "closing_value": "-390.00"}])  # empty balance skipped

    def test_request_has_dates_and_escaped_company(self):
        body = tally_agent._envelope("X", "", DAY, "A & B Traders")
        self.assertIn("<SVFROMDATE>20261210</SVFROMDATE>", body)
        self.assertIn("A &amp; B Traders", body)


class FakeMis(BaseHTTPRequestHandler):
    status = 201
    received = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        msg = email.message_from_bytes(b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + body)
        FakeMis.received.append((self.headers["X-API-Key"], {p.get_param("name", header="content-disposition"): p.get_payload(decode=True)
                                                             for p in msg.get_payload()}))
        out = json.dumps({"processing": "accepted"}).encode()
        self.send_response(FakeMis.status)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class AgentOutbox(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.patch = mock.patch.multiple(tally_agent, OUTBOX=Path(self.dir.name) / "outbox", FAILED=Path(self.dir.name) / "failed")
        self.patch.start()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeMis)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.cfg = {"mis": {"url": f"http://127.0.0.1:{self.server.server_port}/api", "api_key": "mis_k_s"}}
        FakeMis.received.clear()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.patch.stop()
        self.dir.cleanup()

    def test_offline_then_flush_and_refusal(self):
        offline = {"mis": {"url": "http://127.0.0.1:9/api", "api_key": "mis_k_s"}}  # nothing listens on port 9
        self.assertIn("outbox", tally_agent.send_or_queue(offline, "tally_sales", "2026-12-10", b"voucher_no,amount\n1,5\n"))
        self.assertEqual(len(list(tally_agent.OUTBOX.glob("*.csv"))), 1)
        self.assertIn("sent", tally_agent.flush_outbox(self.cfg)[0])
        key, fields = FakeMis.received[0]
        self.assertEqual((key, fields["report_type"], fields["business_date"], fields["file"]),
                         ("mis_k_s", b"tally_sales", b"2026-12-10", b"voucher_no,amount\n1,5\n"))
        self.assertEqual(list(tally_agent.OUTBOX.glob("*")), [])
        tally_agent.send_or_queue(offline, "tally_stock", "2026-12-10", b"item\nA\n")
        FakeMis.status = 403  # MIS refuses: no point retrying, keep the file for a person to look at
        try:
            self.assertIn("failed", tally_agent.flush_outbox(self.cfg)[0])
        finally:
            FakeMis.status = 201
        self.assertEqual(len(list(tally_agent.FAILED.glob("*.csv"))), 1)


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Tally T", "admin@tl.test", "password-tl-123")
    bootstrap.create_tenant(owner, "Other O", "admin@ot.test", "password-ot-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class ConnectorApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)

        def mfa(email, pw):
            h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": email, "password": pw}).json()["token"]}
            secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
            return {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        cls.h, cls.other = mfa("admin@tl.test", "password-tl-123"), mfa("admin@ot.test", "password-ot-123")
        cls.b1 = c.post("/branches", headers=cls.h, json={"code": "T1", "name": "T one"}).json()["id"]
        cls.b2 = c.post("/branches", headers=cls.h, json={"code": "T2", "name": "T two"}).json()["id"]
        setup = c.post("/connector/tally-setup", headers=cls.h).json()
        assert setup["created"] == ["tally_sales", "tally_stock"], setup
        r = c.post("/connector/keys", headers=cls.h, json={"name": "T1 Tally PC", "branch_id": cls.b1, "report_types": ["tally_sales"]})
        cls.key_id, cls.key = r.json()["id"], r.json()["key"]

    def send(self, key, rt="tally_sales", data=b"voucher_no,party,amount\n101,Cash,1500.00\n102,Rahim,2500.50\n"):
        return self.c.post("/connector/submissions", headers={"X-API-Key": key}, files={"file": ("s.csv", data)},
                           data={"report_type": rt, "business_date": str(DAY)})

    def test_upload_goes_through_the_pipeline(self):
        r = self.send(self.key)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["processing"], "accepted")  # format set automatically from the agent's header
        subs = self.c.get("/submissions", headers=self.h, params={"report_type": "tally_sales", "business_date": str(DAY)}).json()
        self.assertEqual((subs[0]["branch"], subs[0]["channel"]), ("T1", "connector"))
        keys = self.c.get("/connector/keys", headers=self.h).json()
        self.assertIsNotNone(keys[0]["last_used_at"])
        self.assertNotIn("secret_hash", keys[0])

    def test_key_limits(self):
        self.assertEqual(self.send(self.key, "tally_stock", b"item,closing_qty\nA,1\n").status_code, 403)  # not in its list
        self.assertEqual(self.send(self.key[:-2] + "xx").status_code, 401)
        self.assertEqual(self.send("garbage").status_code, 401)
        self.assertEqual(self.c.get("/submissions", headers={"X-API-Key": self.key},
                                    params={"report_type": "tally_sales", "business_date": str(DAY)}).status_code, 401)  # cannot read
        bad = self.send(self.key, data=b"voucher_no,party,amount\n103,Cash,abc\n")
        self.assertEqual(bad.json()["processing"], "rejected")  # same validation as any branch upload

    def test_revoke_and_isolation(self):
        r = self.c.post("/connector/keys", headers=self.h, json={"name": "temp", "branch_id": self.b2, "report_types": ["tally_sales"]})
        temp_id, temp = r.json()["id"], r.json()["key"]
        self.assertEqual(self.send(temp).status_code, 201)
        self.assertEqual(self.c.post(f"/connector/keys/{temp_id}/revoke", headers=self.h).status_code, 200)
        self.assertEqual(self.send(temp).status_code, 401)
        self.assertEqual(self.c.post("/connector/keys", headers=self.other, json={"name": "x", "branch_id": self.b1,
                                                                                  "report_types": ["tally_sales"]}).status_code, 422)
        self.assertEqual(self.c.get("/connector/keys", headers=self.other).json(), [])


if __name__ == "__main__":
    unittest.main()
