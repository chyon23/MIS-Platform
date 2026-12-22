"""First-sign-in password change, raw file retention, revised reports, off-site backup copy."""
import datetime as dt
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import TEST_DB, fresh_db, reset_pool

DAY = dt.date(2026, 12, 10)


def setUpModule():
    global STORAGE, OWNER
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    os.environ.pop("PDF_RENDERER_URL", None)
    OWNER = fresh_db(forced_password_change=True)
    from app import bootstrap
    bootstrap.create_tenant(OWNER, "Rest Co", "admin@rs.test", "password-rs-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class Rest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        cls.totp = staticmethod(totp)
        cls.h = cls.mfa("admin@rs.test", "password-rs-123")
        cls.b = c.post("/branches", headers=cls.h, json={"code": "R1", "name": "R1"}).json()["id"]
        c.post("/report-types", headers=cls.h, json={"code": "sales", "name": "Sales", "cutoff": "10:00", "fields": [
            {"name": "sku", "type": "text", "required": True}, {"name": "amount", "type": "number", "required": True}]})
        c.post("/mappings", headers=cls.h, json={"branch_id": cls.b, "report_type": "sales", "header_row": 1,
                                                 "columns": {"sku": "sku", "amount": "amount"}})

    @classmethod
    def mfa(cls, email, password):
        h = {"Authorization": "Bearer " + cls.c.post("/auth/login", json={"email": email, "password": password}).json()["token"]}
        secret = cls.c.post("/auth/totp/setup", headers=h).json()["secret"]
        return {"Authorization": "Bearer " + cls.c.post("/auth/totp/enable", headers=h,
                                                         json={"code": cls.totp(secret)}).json()["token"]}

    def login(self, email, password):
        r = self.c.post("/auth/login", json={"email": email, "password": password})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": "Bearer " + r.json()["token"]}

    def user(self, email, role, password="temp-pass-123"):
        self.c.post("/users", headers=self.h, json={"email": email, "password": password, "role": role})
        return self.login(email, password)

    def upload(self, text, day=DAY):
        r = self.c.post("/submissions", headers=self.h, files={"file": ("s.csv", text.encode())},
                        data={"report_type": "sales", "business_date": str(day), "branch_id": self.b})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_first_sign_in_password_change(self):
        h = self.user("new@rs.test", "mis_officer")
        r = self.c.get("/status", headers=h, params={"report_type": "sales"})
        self.assertEqual((r.status_code, r.json()["detail"]), (403, "Change your temporary password first"))
        self.assertTrue(self.c.get("/me", headers=h).json()["must_change_password"])
        bad = {"current_password": "wrong-pass-123", "new_password": "my-own-pass-456"}
        self.assertEqual(self.c.post("/auth/password", headers=h, json=bad).status_code, 403)
        same = {"current_password": "temp-pass-123", "new_password": "temp-pass-123"}
        self.assertEqual(self.c.post("/auth/password", headers=h, json=same).status_code, 422)
        ok = {"current_password": "temp-pass-123", "new_password": "my-own-pass-456"}
        self.assertEqual(self.c.post("/auth/password", headers=h, json=ok).status_code, 200)
        self.assertEqual(self.c.get("/status", headers=h, params={"report_type": "sales"}).status_code, 200)
        uid = next(u["id"] for u in self.c.get("/users", headers=self.h).json() if u["email"] == "new@rs.test")
        self.c.patch(f"/users/{uid}", headers=self.h, json={"new_password": "reset-pass-789"})  # admin reset: again
        h = self.login("new@rs.test", "reset-pass-789")
        self.assertEqual(self.c.get("/status", headers=h, params={"report_type": "sales"}).status_code, 403)

    def test_retention(self):
        from app import jobs
        from app.db import tx
        self.assertEqual(self.c.put("/setup/retention", headers=self.h, json={"retention_days": 10}).status_code, 422)
        self.assertEqual(self.c.put("/setup/retention", headers=self.h, json={"retention_days": 30}).status_code, 200)
        old = self.upload("sku,amount\nOLD,5\n", DAY - dt.timedelta(days=50))
        shared = self.upload("sku,amount\nSAME,7\n", DAY - dt.timedelta(days=49))
        self.upload("sku,amount\nSAME,7\n", DAY - dt.timedelta(days=1))  # same bytes, recent: keeps the file
        tenant = self.c.get("/me", headers=self.h).json()["tenant_id"]
        import psycopg2
        with psycopg2.connect(OWNER) as conn, conn.cursor() as cur:  # make the first two look 50 days old
            cur.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant,))
            cur.execute("UPDATE submissions SET received_at = now() - interval '50 days' WHERE id IN (%s, %s)",
                        (old["id"], shared["id"]))
        result = jobs.purge_files()
        self.assertEqual([(r["submissions"], r["files_deleted"]) for r in result], [(1, 1)])
        r = self.c.get(f"/submissions/{old['id']}/file", headers=self.h)
        self.assertEqual(r.status_code, 410)
        self.assertEqual(self.c.get(f"/submissions/{shared['id']}/file", headers=self.h).status_code, 200)
        with tx(tenant) as cur:
            cur.execute("SELECT count(*) AS n FROM submission_rows WHERE submission_id = %s", (old["id"],))
            self.assertEqual(cur.fetchone()["n"], 1)  # the figures stay
        self.assertEqual(jobs.purge_files(), [])  # nothing twice
        log = self.c.get("/audit", headers=self.h, params={"action": "retention."}).json()
        self.assertEqual(sorted(x["action"] for x in log), ["retention.purged", "retention.set"])

    def test_revised_report(self):
        from app import report_runs
        appr = self.user("appr@rs.test", "approver")
        self.c.post("/auth/password", headers=appr, json={"current_password": "temp-pass-123", "new_password": "appr-own-pass-1"})
        appr = self.mfa("appr@rs.test", "appr-own-pass-1")
        self.c.put("/reports/recipients/sales", headers=self.h, json={"emails": ["boss@rs.test"]})
        day = DAY + dt.timedelta(days=3)
        self.upload("sku,amount\nA,100\n", day)

        def build_approve_send():
            run = self.c.post("/reports/runs", headers=self.h, json={"report_type": "sales", "business_date": str(day)}).json()
            self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/approve", headers=appr,
                                         json={"sha256": run["sha256"]}).status_code, 200)
            with mock.patch.object(report_runs, "send_email", return_value=False) as sent:
                self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/distribute", headers=self.h).status_code, 200)
            return run, sent
        first, _ = build_approve_send()
        self.upload("sku,amount\nA,100\nB,50\n", day)  # the branch corrects its file after the report went out
        second, sent = build_approve_send()
        runs = {r["version"]: r for r in self.c.get("/reports/runs", headers=self.h,
                                                    params={"report_type": "sales", "business_date": str(day)}).json()}
        self.assertIsNone(runs[1]["diff"])
        self.assertEqual(runs[2]["revises_version"], 1)
        changes = {(d["branch"], d["field"]): (d["old"], d["new"]) for d in runs[2]["diff"]}
        self.assertEqual(changes[("R1", "today")], ("100.00", "150.00"))
        self.assertEqual(changes[("TOTAL", "today")], ("100.00", "150.00"))
        subject, body = sent.call_args.args[1], sent.call_args.args[2]
        self.assertTrue(subject.startswith("REVISED: "))
        self.assertIn("R1 today: 100.00 -> 150.00", body)

    def test_offsite_backup_copy(self):
        from cryptography.fernet import Fernet
        from app import backup
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as far, \
                mock.patch.dict(os.environ, {"BACKUP_KEY": Fernet.generate_key().decode(), "BACKUP_OFFSITE_DIR": far}):
            try:
                path = backup.create(TEST_DB, Path(out), keep=2)
            except Exception as e:  # needs pg_dump in the database container
                self.skipTest(f"backup tools not available: {e}")
            copy = Path(far) / path.name
            self.assertEqual(copy.read_bytes(), path.read_bytes())


if __name__ == "__main__":
    unittest.main()
