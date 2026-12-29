"""Foundation tests against a real Postgres (throwaway database mis_test).
Run from backend/:  ..\\.venv\\Scripts\\python -m unittest -v
Needs the compose database running and ../.env filled in.
"""
import os
import time
import unittest

import psycopg2

from tests.helpers import fresh_db, reset_pool


def setUpModule():
    global OWNER_TEST, A, B
    OWNER_TEST = fresh_db()
    from app import bootstrap
    A = bootstrap.create_tenant(OWNER_TEST, "Company A", "admin@a.test", "password-a-123")
    B = bootstrap.create_tenant(OWNER_TEST, "Company B", "admin@b.test", "password-b-123")
    bootstrap.create_tenant(OWNER_TEST, "Company C", "admin@c.test", "password-c-123")


def tearDownModule():
    reset_pool()


class Foundation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        cls.c, cls.totp = TestClient(app), staticmethod(totp)
        cls.ha = cls.enable_mfa("admin@a.test", "password-a-123")
        cls.hb = cls.enable_mfa("admin@b.test", "password-b-123")

    @classmethod
    def login(cls, email, password, code=None):
        r = cls.c.post("/auth/login", json={"email": email, "password": password, "totp": code})
        assert r.status_code == 200, r.text
        return {"Authorization": "Bearer " + r.json()["token"]}

    @classmethod
    def enable_mfa(cls, email, password):
        h = cls.login(email, password)
        secret = cls.c.post("/auth/totp/setup", headers=h).json()["secret"]
        r = cls.c.post("/auth/totp/enable", headers=h, json={"code": cls.totp(secret)})
        assert r.status_code == 200, r.text
        cls.last_secret = secret
        return {"Authorization": "Bearer " + r.json()["token"]}

    def test_admin_needs_mfa(self):
        h = self.login("admin@c.test", "password-c-123")
        self.assertEqual(self.c.post("/branches", headers=h, json={"code": "X", "name": "x"}).status_code, 403)
        self.enable_mfa("admin@c.test", "password-c-123")
        secret = self.last_secret
        self.assertEqual(self.c.post("/auth/login", json={"email": "admin@c.test", "password": "password-c-123"})
                         .status_code, 401)  # code now required
        wrong = "000000" if self.totp(secret) != "000000" else "111111"
        self.assertEqual(self.c.post("/auth/login", json={"email": "admin@c.test", "password": "password-c-123",
                                                          "totp": wrong}).status_code, 401)
        used = self.totp(secret)  # this code was just used to turn MFA on
        self.assertEqual(self.c.post("/auth/login", json={"email": "admin@c.test", "password": "password-c-123",
                                                          "totp": used}).status_code, 401)  # no replay
        nxt = self.totp(secret, time.time() + 30)  # the next code (accepted within the clock-drift window)
        h = self.login("admin@c.test", "password-c-123", nxt)
        self.assertEqual(self.c.post("/branches", headers=h, json={"code": "X", "name": "x"}).status_code, 201)
        self.assertEqual(self.c.post("/auth/login", json={"email": "admin@c.test", "password": "password-c-123",
                                                          "totp": nxt}).status_code, 401)  # each code works once

    def test_login_throttling(self):
        bad = {"email": "Throttle@x.test", "password": "wrong-wrong-1"}
        codes = [self.c.post("/auth/login", json=bad).status_code for _ in range(6)]
        self.assertEqual(codes, [401] * 5 + [429])
        self.assertEqual(self.c.post("/auth/login", json={"email": "throttle@x.test",
                                                          "password": "anything-1"}).status_code, 429)

    def test_wrong_password_and_bad_token(self):
        self.assertEqual(self.c.post("/auth/login", json={"email": "admin@a.test", "password": "nope-nope-nope"})
                         .status_code, 401)
        self.assertEqual(self.c.post("/auth/login", json={"email": "nobody@x.test", "password": "nope-nope-nope"})
                         .status_code, 401)
        self.assertEqual(self.c.get("/me", headers={"Authorization": "Bearer abc.def"}).status_code, 401)

    def test_tenant_isolation_api(self):
        ha, hb = self.ha, self.hb
        self.assertEqual(self.c.post("/branches", headers=ha, json={"code": "A1", "name": "A branch"}).status_code, 201)
        self.assertEqual(self.c.post("/branches", headers=hb, json={"code": "B1", "name": "B branch"}).status_code, 201)
        codes_a = {b["code"] for b in self.c.get("/branches", headers=ha).json()}
        codes_b = {b["code"] for b in self.c.get("/branches", headers=hb).json()}
        self.assertIn("A1", codes_a)
        self.assertNotIn("B1", codes_a)
        self.assertNotIn("A1", codes_b)
        # audit logs are per tenant too
        audit_b = self.c.get("/audit", headers=hb).json()
        self.assertIn("B1", str(audit_b))
        self.assertNotIn("A1", str(audit_b))

    def test_role_limits(self):
        ha = self.ha
        r = self.c.post("/users", headers=ha, json={"email": "viewer@a.test", "password": "viewer-pass-1", "role": "viewer"})
        self.assertEqual(r.status_code, 201, r.text)
        hv = self.login("viewer@a.test", "viewer-pass-1")
        self.assertEqual(self.c.get("/branches", headers=hv).status_code, 200)
        self.assertEqual(self.c.post("/branches", headers=hv, json={"code": "V", "name": "v"}).status_code, 403)
        self.assertEqual(self.c.get("/audit", headers=hv).status_code, 403)
        self.assertEqual(self.c.post("/users", headers=hv, json={"email": "x@a.test", "password": "xxxxxxxxxx",
                                                                 "role": "admin"}).status_code, 403)

    def test_busy_database_says_retry(self):
        import threading
        from unittest import mock
        from app import db
        with mock.patch.object(db, "_slots", threading.BoundedSemaphore(1)), mock.patch.object(db, "POOL_WAIT", 0.1):
            db._slots.acquire()                                  # every connection in use
            r = self.c.get("/branches", headers=self.ha)
        self.assertEqual((r.status_code, r.headers.get("Retry-After")), (503, "30"))
        self.assertEqual(self.c.get("/branches", headers=self.ha).status_code, 200)  # free again afterwards

    def test_rls_at_database_level(self):
        app = psycopg2.connect(os.environ["DATABASE_URL"])
        with app, app.cursor() as cur:
            cur.execute("SELECT rolbypassrls, rolsuper FROM pg_roles WHERE rolname = current_user")
            self.assertEqual(cur.fetchone(), (False, False))
            cur.execute("SELECT count(*) FROM pg_tables WHERE tableowner = current_user")
            self.assertEqual(cur.fetchone()[0], 0)
            cur.execute("SELECT count(*) FROM users")  # no tenant set -> nothing visible
            self.assertEqual(cur.fetchone()[0], 0)
            cur.execute("SELECT set_config('app.tenant_id', %s, true)", (A[0],))
            cur.execute("SELECT DISTINCT tenant_id::text FROM users")
            self.assertEqual([r[0] for r in cur.fetchall()], [A[0]])
        with self.assertRaises(psycopg2.errors.InsufficientPrivilege):  # cannot write into another tenant
            with app, app.cursor() as cur:
                cur.execute("SELECT set_config('app.tenant_id', %s, true)", (A[0],))
                cur.execute("INSERT INTO branches (tenant_id, code, name) VALUES (%s, 'EVIL', 'x')", (B[0],))
        with self.assertRaises(psycopg2.errors.InsufficientPrivilege):  # cannot read tenants list
            with app, app.cursor() as cur:
                cur.execute("SELECT * FROM tenants")
        app.close()

    def test_audit_append_only_and_tamper_evident(self):
        hb = self.hb
        self.c.post("/branches", headers=hb, json={"code": "B2", "name": "B two"})
        self.assertTrue(self.c.get("/audit/verify", headers=hb).json()["ok"])
        app = psycopg2.connect(os.environ["DATABASE_URL"])
        for sql in ("UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log"):
            with self.assertRaises(psycopg2.errors.InsufficientPrivilege):
                with app, app.cursor() as cur:
                    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (B[0],))
                    cur.execute(sql)
        app.close()
        owner = psycopg2.connect(OWNER_TEST)  # simulate tampering by someone with owner access
        with owner, owner.cursor() as cur:
            cur.execute("UPDATE audit_log SET details = '{\"code\": \"FORGED\"}'"
                        " WHERE id = (SELECT min(id) FROM audit_log WHERE tenant_id = %s AND action = 'branch.created')",
                        (B[0],))
        owner.close()
        result = self.c.get("/audit/verify", headers=hb).json()
        self.assertFalse(result["ok"])
        self.assertIsNotNone(result["broken_at"])


if __name__ == "__main__":
    unittest.main()
