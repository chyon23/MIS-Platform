"""Company data: export holds only that company's rows (no secrets) and its files; deletion removes everything of
that company and nothing of another."""
import csv
import io
import os
import tempfile
import unittest
import zipfile

import psycopg2

from tests.helpers import fresh_db, reset_pool

COLS = ["bills", "covers", "net_sales", "discount", "food_cost", "wastage"]


def setUpModule():
    global STORAGE, OWNER, A, B
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    OWNER = fresh_db()
    from app import bootstrap
    A = bootstrap.create_tenant(OWNER, "Alpha Co", "admin@alpha.test", "password-al-123")[0]
    B = bootstrap.create_tenant(OWNER, "Beta Co", "admin@beta.test", "password-be-123")[0]


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


def login(c, email, password):
    from app.security import totp
    h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": email, "password": password}).json()["token"]}
    secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
    return {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}


def table(z, name):
    return list(csv.DictReader(io.StringIO(z.read(f"data/{name}.csv").decode("utf-8-sig"))))


class CompanyData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        c = cls.c = TestClient(app)
        cls.h = {}
        for t, email, pw, branch in ((A, "admin@alpha.test", "password-al-123", "A1"), (B, "admin@beta.test", "password-be-123", "B1")):
            h = cls.h[t] = login(c, email, pw)
            bid = c.post("/branches", headers=h, json={"code": branch, "name": branch}).json()["id"]
            assert c.post("/models/restaurant", headers=h).status_code == 200
            c.post("/mappings", headers=h, json={"branch_id": bid, "report_type": "outlet_day", "header_row": 1,
                                                  "columns": {f: f for f in COLS}})
            r = c.post("/submissions", headers=h, files={"file": ("d.csv", f"{','.join(COLS)}\n100,180,50000,0,15000,600\n".encode())},
                       data={"report_type": "outlet_day", "business_date": "2026-12-10", "branch_id": bid})
            assert r.json()["processing"] == "accepted", r.text
        cls.mis = c.post("/users", headers=cls.h[A], json={"email": "mis@alpha.test", "password": "password-mi-123",
                                                          "role": "mis_officer"})
        assert cls.mis.status_code == 201, cls.mis.text

    def test_1_export(self):
        r = self.c.get("/setup/export", headers=self.h[A])
        self.assertEqual(r.status_code, 200, r.text)
        z = zipfile.ZipFile(io.BytesIO(r.content))
        names = z.namelist()
        self.assertIn("README.txt", names)
        self.assertEqual([b["code"] for b in table(z, "branches")], ["A1"])  # never the other company
        users = table(z, "users")
        self.assertEqual(sorted(u["email"] for u in users), ["admin@alpha.test", "mis@alpha.test"])
        self.assertNotIn("password_hash", users[0])
        for secret in ("totp_secret", "totp_pending", "totp_last_step", "whatsapp_code"):
            self.assertNotIn(secret, users[0])
        self.assertNotIn("intake_token", table(z, "branches")[0])
        self.assertEqual(len(table(z, "submission_rows")), 1)
        self.assertEqual(len([n for n in names if n.startswith("files/")]), 1)
        self.assertTrue(any(a["action"] == "submission.received" for a in table(z, "audit_log")))

    def test_2_export_admin_only(self):
        tok = self.c.post("/auth/login", json={"email": "mis@alpha.test", "password": "password-mi-123"}).json()["token"]
        self.assertEqual(self.c.get("/setup/export", headers={"Authorization": f"Bearer {tok}"}).status_code, 403)

    def test_3_delete(self):
        from app.tenant_data import TABLES, delete_tenant
        counts = delete_tenant(OWNER, A)
        self.assertEqual(counts["files"], 1)
        self.assertGreater(counts["audit_log"], 0)
        with psycopg2.connect(OWNER) as conn, conn.cursor() as cur:
            for t in TABLES:
                cur.execute(f"SELECT count(*) FILTER (WHERE tenant_id = %s), count(*) FILTER (WHERE tenant_id = %s) FROM {t}",
                            (A, B))
                left_a, left_b = cur.fetchone()
                self.assertEqual(left_a, 0, t)
                if t in ("branches", "users", "submissions", "report_types"):
                    self.assertGreater(left_b, 0, t)  # the other company is untouched
            cur.execute("SELECT count(*) FROM tenants WHERE id = %s", (A,))
            self.assertEqual(cur.fetchone()[0], 0)
        self.assertFalse(os.path.exists(os.path.join(STORAGE.name, A)))
        self.assertTrue(os.path.exists(os.path.join(STORAGE.name, B)))
        r = self.c.post("/auth/login", json={"email": "admin@alpha.test", "password": "password-al-123"})
        self.assertEqual(r.status_code, 401)  # its users are gone
        with self.assertRaises(ValueError):
            delete_tenant(OWNER, A)
