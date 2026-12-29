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
    status, tokens = 201, True  # tokens=False: an MIS from before agent tokens
    received = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.endswith("/connector/token"):
            out = json.dumps({"access_token": "tok-" + self.headers["X-API-Key"], "expires_in": 1800}).encode()
            self.send_response(200 if FakeMis.tokens else 404)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        msg = email.message_from_bytes(b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + body)
        FakeMis.received.append((self.headers["Authorization"] or self.headers["X-API-Key"], {p.get_param("name", header="content-disposition"): p.get_payload(decode=True)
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
                         ("Bearer tok-mis_k_s", b"tally_sales", b"2026-12-10", b"voucher_no,amount\n1,5\n"))
        self.assertEqual(list(tally_agent.OUTBOX.glob("*")), [])
        tally_agent.send_or_queue(offline, "tally_stock", "2026-12-10", b"item\nA\n")
        FakeMis.status = 403  # MIS refuses: no point retrying, keep the file for a person to look at
        try:
            self.assertIn("failed", tally_agent.flush_outbox(self.cfg)[0])
        finally:
            FakeMis.status = 201
        self.assertEqual(len(list(tally_agent.FAILED.glob("*.csv"))), 1)

    def test_manifest_travels_and_survives_the_outbox(self):
        data = b"voucher_no,party,amount\n1,A,10.50\n2,B,\n3,C,4\n"
        m = tally_agent.manifest("tally_sales", "2026-12-10", data, "amount")
        self.assertEqual((m["row_count"], m["control_total"]), ("3", "14.50"))
        offline = {"mis": {"url": "http://127.0.0.1:9/api", "api_key": "mis_k_s"}}
        tally_agent.send_or_queue(offline, "tally_sales", "2026-12-10", data, "amount")
        tally_agent.flush_outbox(self.cfg)
        fields = FakeMis.received[0][1]
        self.assertEqual(fields["idempotency_key"].decode(), m["idempotency_key"])  # a retry reuses the key
        self.assertEqual((fields["control_field"], fields["agent_version"]), (b"amount", tally_agent.VERSION.encode()))

    def test_older_mis_without_tokens_gets_the_key(self):
        tally_agent._TOKENS.clear()
        FakeMis.tokens = False
        try:
            tally_agent.send_or_queue(self.cfg, "tally_sales", "2026-12-10", b"voucher_no,amount\n1,5\n")
        finally:
            FakeMis.tokens = True
        self.assertEqual(FakeMis.received[0][0], "mis_k_s")


def setUpModule():
    global STORAGE, OWNER
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = OWNER = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Tally T", "admin@tl.test", "password-tl-123")
    bootstrap.create_tenant(owner, "Other O", "admin@ot.test", "password-ot-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class Manifest(unittest.TestCase):
    def test_problems(self):
        from app.connector import manifest_problem
        import hashlib
        data = b"item,closing_value\nA,10\nB,2.5\n"
        self.assertIsNone(manifest_problem(data, hashlib.sha256(data).hexdigest(), 2, "closing_value", 12.5))
        self.assertIn("sha256", manifest_problem(data, "0" * 64, None, None, None))
        self.assertIn("3", manifest_problem(data, None, 3, None, None))
        self.assertIn("12.50", manifest_problem(data, None, None, "closing_value", 13))
        self.assertIn("no column", manifest_problem(data, None, None, "amount", 1))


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

    def test_agent_token(self):
        t = self.c.post("/connector/token", headers={"X-API-Key": self.key}).json()
        self.assertEqual((t["token_type"], t["expires_in"]), ("bearer", 1800))
        bearer = {"Authorization": "Bearer " + t["access_token"]}
        up = self.c.post("/connector/submissions", headers=bearer, files={"file": ("s.csv", b"voucher_no,party,amount\n301,Cash,10\n")},
                         data={"report_type": "tally_sales", "business_date": str(DAY)})
        self.assertEqual(up.status_code, 201, up.text)
        self.assertEqual(self.c.post("/connector/token", headers=bearer).status_code, 401)        # a token cannot mint tokens
        self.assertEqual(self.c.post("/connector/heartbeat", headers=self.h, json={"ok": True}).status_code, 401)  # user token
        self.assertEqual(self.c.get("/connector/keys", headers=bearer).status_code, 401)         # agent token is not a login
        from app import security
        with mock.patch.object(security.time, "time", return_value=security.time.time() + 1801):
            self.assertEqual(self.c.post("/connector/heartbeat", headers=bearer, json={"ok": True}).status_code, 401)
        r = self.c.post("/connector/keys", headers=self.h, json={"name": "tok", "branch_id": self.b2, "report_types": ["tally_sales"]})
        kid, k = r.json()["id"], r.json()["key"]
        tb = {"Authorization": "Bearer " + self.c.post("/connector/token", headers={"X-API-Key": k}).json()["access_token"]}
        self.assertEqual(self.c.post("/connector/heartbeat", headers=tb, json={"ok": True}).status_code, 200)
        self.c.post(f"/connector/keys/{kid}/revoke", headers=self.h)
        self.assertEqual(self.c.post("/connector/heartbeat", headers=tb, json={"ok": True}).status_code, 401)  # revoked at once
        with mock.patch.dict(os.environ, {"CONNECTOR_TOKEN_ONLY": "true"}):
            self.assertEqual(self.send(self.key).status_code, 401)                                  # key alone refused
            self.assertEqual(self.c.post("/connector/token", headers={"X-API-Key": self.key}).status_code, 200)
            self.assertEqual(self.c.post("/connector/heartbeat", headers=bearer, json={"ok": True}).status_code, 200)

    def test_revoke_and_isolation(self):
        r = self.c.post("/connector/keys", headers=self.h, json={"name": "temp", "branch_id": self.b2, "report_types": ["tally_sales"]})
        temp_id, temp = r.json()["id"], r.json()["key"]
        self.assertEqual(self.send(temp).status_code, 201)
        self.assertEqual(self.c.post(f"/connector/keys/{temp_id}/revoke", headers=self.h).status_code, 200)
        self.assertEqual(self.send(temp).status_code, 401)
        self.assertEqual(self.c.post("/connector/keys", headers=self.other, json={"name": "x", "branch_id": self.b1,
                                                                                  "report_types": ["tally_sales"]}).status_code, 422)
        self.assertEqual(self.c.get("/connector/keys", headers=self.other).json(), [])

    def test_idempotent_repeat_and_manifest_check(self):
        data = b"voucher_no,party,amount\n201,Cash,100\n202,Rahim,50.25\n"
        m = {"idempotency_key": "tally_sales:2026-12-10:abc", "row_count": "2", "control_field": "amount",
             "control_total": "150.25", "agent_version": "1.1"}

        def post(body, extra):
            return self.c.post("/connector/submissions", headers={"X-API-Key": self.key}, files={"file": ("s.csv", body)},
                               data={"report_type": "tally_sales", "business_date": str(DAY), **extra})
        first = post(data, m)
        self.assertEqual((first.status_code, first.json()["duplicate"]), (201, False), first.text)
        again = post(data, m)
        self.assertEqual((again.status_code, again.json()["duplicate"], again.json()["id"]), (200, True, first.json()["id"]))
        self.assertEqual(post(data + b"203,X,1\n", {**m, "row_count": "3", "control_total": "151.25"}).status_code, 409)
        self.assertEqual(post(data, {**m, "idempotency_key": "k2", "control_total": "150"}).status_code, 422)
        self.assertEqual(post(data, {**m, "idempotency_key": "k3", "row_count": "5"}).status_code, 422)
        keys = {k["id"]: k for k in self.c.get("/connector/keys", headers=self.h).json()}
        self.assertEqual(keys[self.key_id]["agent_version"], "1.1")

    def test_company_key_splits_rows_by_branch(self):
        r = self.c.post("/connector/keys", headers=self.h, json={"name": "Central ERP", "report_types": ["tally_sales"]})
        self.assertEqual(r.status_code, 201, r.text)
        key = r.json()["key"]
        data = b"branch,voucher_no,party,amount\nT1,301,A,10\nT2,302,B,20\nT1,303,C,5\n"

        def post(body, extra=None):
            return self.c.post("/connector/submissions", headers={"X-API-Key": key}, files={"file": ("all.csv", body)},
                               data={"report_type": "tally_sales", "business_date": "2026-12-09", **(extra or {})})
        first = post(data, {"idempotency_key": "erp:1", "row_count": "3", "control_field": "amount", "control_total": "35"})
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual([x["processing"] for x in first.json()["submissions"]], ["accepted", "accepted"])
        subs = self.c.get("/submissions", headers=self.h, params={"report_type": "tally_sales", "business_date": "2026-12-09"}).json()
        self.assertEqual(sorted(x["branch"] for x in subs), ["T1", "T2"])
        again = post(data, {"idempotency_key": "erp:1"})
        self.assertEqual((again.status_code, again.json()["duplicate"]), (200, True))
        self.assertIn("XX", post(b"branch,voucher_no,amount\nXX,1,1\n").json()["detail"])  # unknown branch: nothing lands
        self.assertEqual(post(b"voucher_no,amount\n1,1\n").status_code, 422)  # no branch column
        keys = self.c.get("/connector/keys", headers=self.h).json()
        self.assertIsNone(next(k for k in keys if k["name"] == "Central ERP")["branch_code"])

    def test_other_company_cannot_open_our_files(self):
        sub = self.send(self.key).json()["id"]
        self.assertEqual(self.c.get(f"/submissions/{sub}/file", headers=self.h).status_code, 200)
        self.assertEqual(self.c.get(f"/submissions/{sub}/file", headers=self.other).status_code, 404)

    def test_silent_alert_goes_only_to_its_own_company(self):
        import psycopg2
        from app import jobs
        mine = self.c.post("/connector/keys", headers=self.h, json={"name": "ours", "branch_id": self.b1,
                                                                     "report_types": ["tally_sales"], "silent_hours": 1}).json()["id"]
        ob = self.c.post("/branches", headers=self.other, json={"code": "O1", "name": "O one"}).json()["id"]
        self.c.post("/connector/tally-setup", headers=self.other)
        theirs = self.c.post("/connector/keys", headers=self.other, json={"name": "theirs", "branch_id": ob,
                                                                           "report_types": ["tally_sales"], "silent_hours": 1}).json()["id"]
        with psycopg2.connect(OWNER) as conn, conn.cursor() as cur:
            cur.execute("UPDATE api_keys SET created_at = now() - interval '2 hours' WHERE id IN (%s, %s)", (mine, theirs))
        sent = {a["key"]: a["to"] for a in jobs.silent_agents()}
        self.assertEqual((sent[mine], sent[theirs]), (["admin@tl.test"], ["admin@ot.test"]))

    def test_heartbeat_and_silent_alert(self):
        import psycopg2
        from app import jobs
        r = self.c.post("/connector/keys", headers=self.h, json={"name": "quiet PC", "branch_id": self.b2,
                                                                  "report_types": ["tally_sales"], "silent_hours": 2})
        kid, key = r.json()["id"], r.json()["key"]
        hb = self.c.post("/connector/heartbeat", headers={"X-API-Key": key},
                         json={"ok": False, "error": "Cannot reach Tally", "agent_version": "1.1"})
        self.assertEqual(hb.status_code, 200, hb.text)
        k = next(x for x in self.c.get("/connector/keys", headers=self.h).json() if x["id"] == kid)
        self.assertEqual((k["last_run_ok"], k["last_error"], k["silent"]), (False, "Cannot reach Tally", False))
        with psycopg2.connect(OWNER) as conn, conn.cursor() as cur:  # a failed run is not a good contact: age the key
            cur.execute("UPDATE api_keys SET created_at = now() - interval '3 hours' WHERE id = %s", (kid,))
        self.assertTrue(next(x for x in self.c.get("/connector/keys", headers=self.h).json() if x["id"] == kid)["silent"])
        mine = lambda: [a for a in jobs.silent_agents() if a["key"] == kid]
        self.assertEqual(len(mine()), 1)
        self.assertEqual(mine(), [])  # once per silence
        self.c.post("/connector/heartbeat", headers={"X-API-Key": key}, json={"ok": True})
        k = next(x for x in self.c.get("/connector/keys", headers=self.h).json() if x["id"] == kid)
        self.assertEqual((k["last_run_ok"], k["last_error"], k["silent"]), (True, None, False))


if __name__ == "__main__":
    unittest.main()
