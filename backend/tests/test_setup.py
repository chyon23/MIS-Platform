"""Setup endpoints: users (list, role, access, two-step reset, password), branch rename, report type edit."""
import os
import time
import unittest
from unittest import mock

from tests.helpers import fresh_db, reset_pool


def setUpModule():
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Setup U", "admin@u.test", "password-u-123")
    bootstrap.create_tenant(owner, "Other V", "admin@v.test", "password-v-123")


def tearDownModule():
    reset_pool()


class Setup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        cls.c = TestClient(app)
        cls.totp = staticmethod(totp)
        cls.hu = cls.mfa("admin@u.test", "password-u-123")
        cls.hv = cls.mfa("admin@v.test", "password-v-123")
        cls.b1 = cls.c.post("/branches", headers=cls.hu, json={"code": "U1", "name": "U one"}).json()["id"]
        cls.b2 = cls.c.post("/branches", headers=cls.hu, json={"code": "U2", "name": "U two"}).json()["id"]
        cls.vb = cls.c.post("/branches", headers=cls.hv, json={"code": "V1", "name": "V one"}).json()["id"]

    @classmethod
    def login(cls, email, password, code=None):
        r = cls.c.post("/auth/login", json={"email": email, "password": password, "totp": code})
        assert r.status_code == 200, r.text
        return {"Authorization": "Bearer " + r.json()["token"]}

    @classmethod
    def mfa(cls, email, password):
        h = cls.login(email, password)
        secret = cls.c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.secret = secret
        return {"Authorization": "Bearer " + cls.c.post("/auth/totp/enable", headers=h,
                                                         json={"code": cls.totp(secret)}).json()["token"]}

    def add(self, email, role, branch=None):
        r = self.c.post("/users", headers=self.hu, json={"email": email, "password": "start-pass-123", "role": role,
                                                         "branch_id": branch})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["id"]

    def patch(self, uid, body, headers=None):
        return self.c.patch(f"/users/{uid}", headers=headers or self.hu, json=body)

    def test_role_branch_and_access(self):
        uid = self.add("s1@u.test", "submitter", self.b1)
        hs = self.login("s1@u.test", "start-pass-123")
        self.assertEqual(self.patch(uid, {"branch_id": self.b2}).status_code, 200)
        self.assertEqual(self.c.get("/me", headers=hs).json()["branch_id"], self.b2)  # applies at once
        self.assertEqual(self.patch(uid, {"branch_id": self.vb}).status_code, 422)  # other company's branch
        self.assertEqual(self.patch(uid, {"role": "viewer"}).json()["role"], "viewer")
        users = {u["email"]: u for u in self.c.get("/users", headers=self.hu).json()}
        self.assertIsNone(users["s1@u.test"]["branch_id"])  # only submitters keep a branch
        self.assertEqual(self.patch(uid, {"role": "submitter"}).status_code, 422)  # needs a branch again
        self.assertEqual(self.patch(uid, {"is_active": False}).status_code, 200)
        self.assertEqual(self.c.get("/me", headers=hs).status_code, 401)  # old token stops working
        self.assertEqual(self.c.post("/auth/login", json={"email": "s1@u.test", "password": "start-pass-123"}).status_code, 401)

    def test_admin_guards(self):
        me = next(u for u in self.c.get("/users", headers=self.hu).json() if u["email"] == "admin@u.test")
        for body in ({"role": "viewer"}, {"is_active": False}, {"reset_mfa": True}):
            self.assertEqual(self.patch(me["id"], body).status_code, 409)
        mid = self.add("mis@u.test", "mis_officer")
        hm = self.login("mis@u.test", "start-pass-123")
        self.assertEqual(self.c.get("/users", headers=hm).status_code, 403)
        self.assertEqual(self.patch(mid, {"role": "admin"}, hm).status_code, 403)
        vid = next(u for u in self.c.get("/users", headers=self.hv).json())["id"]
        self.assertEqual(self.patch(vid, {"is_active": False}).status_code, 404)  # other company's user

    def test_reset_mfa_and_password(self):
        aid = self.add("appr@u.test", "approver")
        h = self.login("appr@u.test", "start-pass-123")
        secret = self.c.post("/auth/totp/setup", headers=h).json()["secret"]
        self.c.post("/auth/totp/enable", headers=h, json={"code": self.totp(secret)})
        self.assertEqual(self.c.post("/auth/login", json={"email": "appr@u.test", "password": "start-pass-123"})
                         .status_code, 401)  # code required now
        self.assertEqual(self.patch(aid, {"reset_mfa": True, "new_password": "fresh-pass-456"}).status_code, 200)
        h = self.login("appr@u.test", "fresh-pass-456")  # no code needed until set up again
        self.assertEqual(self.c.get("/reports/runs", headers=h, params={"report_type": "x", "business_date": "2026-12-01"})
                         .status_code, 403)  # approver must set up two-step sign-in again before acting

    def test_test_email(self):
        r = self.c.post("/admin/test-email", headers=self.hu)
        self.assertEqual((r.status_code, r.json()["to"], r.json()["sent"]), (200, "admin@u.test", False))  # dry-run here
        with mock.patch("app.main.send_email", side_effect=OSError("connection refused")):
            r = self.c.post("/admin/test-email", headers=self.hu)
        self.assertEqual(r.status_code, 502)
        self.assertIn("connection refused", r.json()["detail"])
        self.add("mis2@u.test", "mis_officer")
        self.assertEqual(self.c.post("/admin/test-email", headers=self.login("mis2@u.test", "start-pass-123")).status_code, 403)

    def test_branches_and_report_types(self):
        r = self.c.patch(f"/branches/{self.b1}", headers=self.hu, json={"name": "Dhanmondi 27"})
        self.assertEqual(r.json()["name"], "Dhanmondi 27")
        self.assertEqual(self.c.patch(f"/branches/{self.vb}", headers=self.hu, json={"name": "x"}).status_code, 404)
        with mock.patch.dict(os.environ, {"INTAKE_INBOX": "mis@company.test"}):
            b = next(b for b in self.c.get("/branches", headers=self.hu).json() if b["code"] == "U1")
        self.assertEqual(b["intake_address"], f"mis+{b['intake_token']}@company.test")
        self.c.post("/report-types", headers=self.hu, json={"code": "sales", "name": "Sales", "cutoff": "10:00"})
        self.assertEqual(self.c.patch("/report-types/sales", headers=self.hu, json={"cutoff": "11:30"}).status_code, 200)
        rt = next(r for r in self.c.get("/report-types", headers=self.hu).json() if r["code"] == "sales")
        self.assertEqual((rt["name"], rt["cutoff"]), ("Sales", "11:30:00"))
        self.assertEqual(self.c.patch("/report-types/sales", headers=self.hv, json={"name": "x"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
