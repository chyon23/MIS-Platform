"""Hardening: macro checks, virus-scan hook, headers, email-in replies, audit anchors, encrypted backup + restore."""
import datetime as dt
import io
import os
import socketserver
import subprocess
import tempfile
import threading
import unittest
import zipfile
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

import psycopg2
from cryptography.fernet import Fernet

from app.files import OLE_MAGIC, FileRejected, check_file
from tests.helpers import TEST_DB, fresh_db, reset_pool

DHAKA = dt.timezone(dt.timedelta(hours=6))


def xlsx(extra=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        for name in extra:
            z.writestr(name, "x")
    return buf.getvalue()


class FakeClamd(socketserver.BaseRequestHandler):
    """Speaks just enough clamd INSTREAM: anything containing EICAR-LIKE is 'infected'."""

    def handle(self):
        data = b""
        assert self.request.recv(10) == b"zINSTREAM\0"
        while True:
            size = int.from_bytes(self._read(4), "big")
            if size == 0:
                break
            data += self._read(size)
        self.request.sendall(b"stream: Eicar-Test FOUND\0" if b"EICAR-LIKE" in data else b"stream: OK\0")

    def _read(self, n):
        out = b""
        while len(out) < n:
            out += self.request.recv(n - len(out))
        return out


class FileChecks(unittest.TestCase):
    def test_macro_parts_rejected(self):
        for parts in (["xl/vbaProject.bin"], ["xl/macrosheets/sheet1.xml"], ["xl/activeX/activeX1.xml"]):
            with self.subTest(parts=parts), self.assertRaises(FileRejected):
                check_file("a.xlsx", xlsx(parts))
        with self.assertRaises(FileRejected):
            check_file("old.xls", OLE_MAGIC + b"\0" * 100 + "_VBA_PROJECT".encode("utf-16-le"))
        self.assertEqual(check_file("old.xls", OLE_MAGIC + b"\0" * 100), "xls")

    def test_virus_scan_hook(self):
        server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), FakeClamd)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with mock.patch.dict(os.environ, {"CLAMD_HOST": "127.0.0.1", "CLAMD_PORT": str(server.server_address[1])}):
                self.assertEqual(check_file("a.csv", b"a,b\n1,2\n"), "csv")
                with self.assertRaises(FileRejected):
                    check_file("a.csv", b"a\nEICAR-LIKE\n")
        finally:
            server.shutdown()
            server.server_close()


def setUpModule():
    global OWNER, STORAGE, ANCHORS
    STORAGE = tempfile.TemporaryDirectory()
    ANCHORS = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    os.environ["ANCHOR_FILE"] = str(Path(ANCHORS.name) / "anchors.jsonl")
    OWNER = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(OWNER, "Hard H", "admin@h.test", "password-h-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()
    ANCHORS.cleanup()


class Hardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        cls.c = TestClient(app)
        h = {"Authorization": "Bearer " + cls.c.post("/auth/login", json={"email": "admin@h.test",
                                                                           "password": "password-h-123"}).json()["token"]}
        secret = cls.c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + cls.c.post("/auth/totp/enable", headers=h,
                                                          json={"code": totp(secret)}).json()["token"]}
        cls.branch = cls.c.post("/branches", headers=cls.h, json={"code": "H1", "name": "H one"}).json()["id"]
        cls.c.post("/report-types", headers=cls.h, json={"code": "sales", "name": "Sales", "cutoff": "23:59:59"})
        cls.c.post("/users", headers=cls.h, json={"email": "sub@h.test", "password": "submit-pass-1",
                                                  "role": "submitter", "branch_id": cls.branch})

    def test_headers_and_scanner_down(self):
        r = self.c.get("/me", headers=self.h)
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self.assertIn("default-src 'none'", r.headers["Content-Security-Policy"])
        with mock.patch.dict(os.environ, {"CLAMD_HOST": "127.0.0.1", "CLAMD_PORT": "9"}):  # nothing listens
            r = self.c.post("/submissions", headers=self.h, files={"file": ("a.csv", b"a\n1\n")},
                            data={"report_type": "sales", "business_date": str(dt.datetime.now(DHAKA).date()),
                                  "branch_id": self.branch})
        self.assertEqual(r.status_code, 503)  # fail closed: no unscanned file gets in

    def test_email_in_tells_sender(self):
        from app.email_in import ingest
        token = self.c.get("/branches", headers=self.h).json()[0]["intake_token"]
        m = EmailMessage()
        m["To"], m["From"], m["Subject"] = f"mis+{token}@inbox.test", "sub@h.test", "[sales]"
        m.set_content("x")
        m.add_attachment(b"MZ", maintype="application", subtype="octet-stream", filename="run.exe")
        with mock.patch("app.email_in.send_email") as send:
            self.assertEqual(ingest(m)[0]["status"], "rejected")
        self.assertEqual(send.call_args.args[0], ["sub@h.test"])
        self.assertIn("run.exe", send.call_args.args[2])

    def test_anchors_detect_rewrite(self):
        from app.jobs import anchor, verify_anchors
        self.assertTrue(anchor())
        self.assertEqual(verify_anchors(), [])
        conn = psycopg2.connect(OWNER)
        with conn, conn.cursor() as cur:
            # A careless edit breaks the chain...
            cur.execute("UPDATE audit_log SET action = 'login.success' WHERE id = (SELECT max(id) FROM audit_log)")
        self.assertTrue(any(p["problem"] == "chain broken" for p in verify_anchors()))
        with conn, conn.cursor() as cur:
            # ...a careful one recomputes the hash so the chain looks fine. Only the outside anchor catches that.
            cur.execute("UPDATE audit_log a SET hash = audit_row_hash(a) WHERE id = (SELECT max(id) FROM audit_log)")
        conn.close()
        problems = verify_anchors()
        self.assertFalse(any(p["problem"] == "chain broken" for p in problems))
        self.assertTrue(any(p["problem"] == "anchored row missing or changed" for p in problems))

    def test_aa_backup_and_restore(self):  # runs first: later tests tamper with the audit log
        container = os.environ.get("BACKUP_PG_CONTAINER", "mis-platform-db-1")
        if subprocess.run(["docker", "inspect", container], capture_output=True).returncode != 0:
            self.skipTest("database container not running")
        from app import backup
        with tempfile.TemporaryDirectory() as out, mock.patch.dict(os.environ, {"BACKUP_KEY": Fernet.generate_key().decode(),
                                                                                "BACKUP_DIR": out}):
            path = backup.create(TEST_DB, Path(out), keep=2)
            self.assertNotIn(b"admin@h.test", path.read_bytes())  # encrypted at rest
            result = backup.restore_test(path)
            self.assertTrue(result["ok"], result["problems"])
            self.assertGreater(result["rows"]["audit_log"], 0)
            with mock.patch.dict(os.environ, {"BACKUP_KEY": Fernet.generate_key().decode()}):
                self.assertFalse(backup.restore_test(path)["ok"])  # wrong key is a failed test, not a crash


if __name__ == "__main__":
    unittest.main()
