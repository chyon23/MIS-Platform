"""General agent: its three sources, the pinned read-only SQL, DPAPI secrets and the manifest. No MIS server needed."""
import datetime as dt
import hashlib
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "connectors" / "agent"))
import mis_agent  # noqa: E402

DAY = dt.date(2026, 12, 27)


class OData(BaseHTTPRequestHandler):
    """Two pages, the way an OData v4 service pages a result."""
    def do_GET(self):
        assert self.headers["Authorization"] == "Basic abc"
        port = self.server.server_port
        if "page2" in self.path:
            body = {"value": [{"Plant": "CUM", "Material": "Rice", "Qty": 3, "Value": None}]}
        else:
            assert "Date%20eq%202026-12-27" in self.path or "Date eq 2026-12-27" in self.path, self.path
            body = {"value": [{"Plant": "DHK", "Material": "Dal", "Qty": 5, "Value": 650.5}],
                    "@odata.nextLink": f"http://127.0.0.1:{port}/page2"}
        out = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class Sources(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.patch = mock.patch.multiple(mis_agent, HERE=self.root, OUTBOX=self.root / "outbox", FAILED=self.root / "failed")
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.dir.cleanup()

    def test_folder(self):
        (self.root / "sales_2026-12-27.csv").write_bytes(b"branch,amount\nDHK,10\n")
        job = {"path": str(self.root / "sales_{date}.csv")}
        self.assertEqual(mis_agent.from_folder(job, DAY), (b"branch,amount\nDHK,10\n", "sales_2026-12-27.csv"))
        with self.assertRaises(FileNotFoundError):
            mis_agent.from_folder(job, DAY + dt.timedelta(days=1))

    def test_http_follows_pages_and_renames(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), OData)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            job = {"url": f"http://127.0.0.1:{server.server_port}/Stock?$filter=Date%20eq%20{{date}}",
                   "auth_header": "Authorization: Basic abc", "items": "value",
                   "columns": "Plant:branch, Material:item, Qty:closing_qty, Value:closing_value"}
            data, _ = mis_agent.from_http(job, DAY)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(data, b"branch,item,closing_qty,closing_value\nDHK,Dal,5,650.5\nCUM,Rice,3,\n")

    def _db(self):
        db = self.root / "erp.db"
        if not db.exists():
            c = sqlite3.connect(db)
            c.execute("CREATE TABLE sales (day TEXT, branch TEXT, amount REAL)")
            c.executemany("INSERT INTO sales VALUES (?, ?, ?)",
                          [("2026-12-27", "DHK", 100), ("2026-12-27", "CUM", 50.25), ("2026-12-26", "DHK", 9)])
            c.commit()
            c.close()  # Windows cannot delete an open file
        return db

    def _query(self, text):
        (self.root / "q.sql").write_text(text, encoding="utf-8")
        return {"dsn": f"sqlite:{self._db()}", "sql_file": "q.sql",
                "sql_sha256": hashlib.sha256(text.encode()).hexdigest()}

    def test_sql_runs_only_the_pinned_select(self):
        job = self._query("-- reviewed by IT\nSELECT branch, amount FROM sales WHERE day = ? ORDER BY branch;\n")
        self.assertEqual(mis_agent.from_sql(job, DAY)[0], b"branch,amount\nCUM,50.25\nDHK,100.0\n")
        (self.root / "q.sql").write_text("SELECT * FROM sales", encoding="utf-8")  # changed after review
        with self.assertRaises(PermissionError):
            mis_agent.from_sql(job, DAY)
        for bad in ("DELETE FROM sales WHERE day = ?", "SELECT 1; DROP TABLE sales"):
            with self.assertRaises(PermissionError):
                mis_agent.from_sql(self._query(bad), DAY)

    def test_sql_connection_is_read_only(self):
        # Even a statement that slipped past the text check cannot write: the connection is opened read-only.
        job = self._query("WITH x AS (SELECT 1) SELECT * FROM x")
        with mock.patch.object(mis_agent, "checked_query", return_value="INSERT INTO sales VALUES ('d', 'X', 1)"):
            with self.assertRaises(sqlite3.OperationalError):
                mis_agent.from_sql(job, DAY)

    def test_row_cap(self):
        job = {**self._query("SELECT branch FROM sales"), "max_rows": "2"}
        with self.assertRaises(RuntimeError):
            mis_agent.from_sql(job, DAY)

    def test_manifest_and_outbox(self):
        data = b"branch,amount\nDHK,10.5\nCUM,\n"
        m = mis_agent.manifest("sales", "2026-12-27", data, "amount")
        self.assertEqual((m["row_count"], m["control_total"]), ("2", "10.50"))
        self.assertNotIn("row_count", mis_agent.manifest("sales", "2026-12-27", b"\xff\xfe\x00", None))  # not CSV
        cfg = {"mis": {"url": "http://127.0.0.1:9/api", "api_key": "mis_k_s"}}  # nothing listens on port 9
        self.assertIn("outbox", mis_agent.send_or_queue(cfg, "sales", "2026-12-27", "s.csv", data, "amount"))
        meta = json.loads(next(mis_agent.OUTBOX.glob("*.json")).read_text())
        self.assertEqual(meta["manifest"]["idempotency_key"], m["idempotency_key"])  # a retry reuses the key


@unittest.skipUnless(sys.platform == "win32", "DPAPI is Windows only")
class Dpapi(unittest.TestCase):
    def test_round_trip_and_protect_file(self):
        enc = mis_agent.protect("mis_abc_secret")
        self.assertTrue(enc.startswith("dpapi:"))
        self.assertNotIn("secret", enc)
        self.assertEqual(mis_agent.unprotect(enc), "mis_abc_secret")
        self.assertEqual(mis_agent.unprotect("plain"), "plain")
        with tempfile.TemporaryDirectory() as d:
            ini = Path(d) / "mis_agent.ini"
            ini.write_text("[mis]\nurl = x\napi_key = mis_k_s\n[job:a]\nsource = sql\npassword = p{w}%d\n", encoding="utf-8")
            self.assertEqual(mis_agent.protect_file(ini), 2)
            self.assertEqual(mis_agent.protect_file(ini), 0)  # already encrypted
            cfg = mis_agent.load_config(ini)
            self.assertNotIn("mis_k_s", ini.read_text(encoding="utf-8"))
            self.assertEqual(mis_agent._secret(cfg["job:a"], "password"), "p{w}%d")


if __name__ == "__main__":
    unittest.main()
