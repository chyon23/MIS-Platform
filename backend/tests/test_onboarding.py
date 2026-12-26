"""New company setup: progress checklist, and branches/users imported from a file."""
import os
import tempfile
import unittest

from tests.helpers import fresh_db, reset_pool


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "New Co", "admin@nw.test", "password-nw-123")
    bootstrap.create_tenant(owner, "Taken Co", "admin@tk.test", "password-tk-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class Onboarding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": "admin@nw.test",
                                                                       "password": "password-nw-123"}).json()["token"]}
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}

    def upload(self, kind, text, headers=None):
        return self.c.post(f"/setup/{kind}/import", headers=headers or self.h, files={"file": (f"{kind}.csv", text.encode())})

    def steps(self):
        return {s["key"]: s for s in self.c.get("/setup/progress", headers=self.h).json()}

    def test_1_empty_company(self):
        s = self.steps()
        self.assertEqual(list(s), ["branches", "report_types", "senders", "formats", "masters", "first_file", "approver",
                                   "recipients", "schedule"])
        self.assertFalse(any(x["done"] for x in s.values()))

    def test_2_branches_import(self):
        bad = self.upload("branches", "Branch code,Branch name\nB1,Banani\nB1,Again\n,NoCode\n").json()
        self.assertFalse(bad["saved"])
        self.assertEqual(sorted((i["code"], i["row"]) for i in bad["issues"]), [("duplicate", 3), ("required", 4)])
        self.assertEqual(self.c.get("/branches", headers=self.h).json(), [])  # nothing saved
        ok = self.upload("branches", "Branch code,Branch name\nB1,Banani\nB2,Badda\n").json()
        self.assertEqual((ok["saved"], [x["code"] for x in ok["created"]]), (True, ["B1", "B2"]))
        again = self.upload("branches", "Branch code,Branch name\nB2,Badda Link Road\n").json()
        self.assertEqual((again["created"], again["updated"]), ([], 1))
        names = {b["code"]: b["name"] for b in self.c.get("/branches", headers=self.h).json()}
        self.assertEqual(names, {"B1": "Banani", "B2": "Badda Link Road"})
        self.assertTrue(self.steps()["branches"]["done"])

    def test_3_users_import(self):
        bad = self.upload("users", "Email,Role,Branch code\nnot-an-email,submitter,B1\nx@nw.test,boss,\n"
                                   "y@nw.test,submitter,ZZ\n").json()
        self.assertFalse(bad["saved"])
        self.assertEqual(sorted(i["code"] for i in bad["issues"]), ["bad_email", "bad_role", "unknown_code"])
        ok = self.upload("users", "Email,Role,Branch code\nB1@NW.test,submitter,b1\nboss@nw.test,approver,B1\n"
                                  "admin@tk.test,viewer,\n").json()
        self.assertTrue(ok["saved"], ok)
        self.assertEqual([u["email"] for u in ok["created"]], ["b1@nw.test", "boss@nw.test"])
        self.assertEqual(ok["skipped"], ["admin@tk.test"])  # another company's user is never touched
        self.assertEqual([i["code"] for i in ok["issues"]], ["branch_not_used"])  # approver with a branch: a warning
        pw = ok["created"][0]["password"]
        r = self.c.post("/auth/login", json={"email": "b1@nw.test", "password": pw})
        self.assertEqual(r.status_code, 200)  # the password shown once works
        again = self.upload("users", "Email,Role,Branch code\nb1@nw.test,viewer,\n").json()
        self.assertEqual((again["created"], again["skipped"]), ([], ["b1@nw.test"]))  # existing users unchanged
        users = {u["email"]: u for u in self.c.get("/users", headers=self.h).json()}
        self.assertEqual((users["b1@nw.test"]["role"], users["b1@nw.test"]["branch_code"]), ("submitter", "B1"))
        self.assertTrue(self.steps()["senders"]["done"])

    def test_4_permissions(self):
        self.c.post("/users", headers=self.h, json={"email": "mis@nw.test", "password": "long-pass-123", "role": "mis_officer"})
        mis = {"Authorization": "Bearer " + self.c.post("/auth/login", json={"email": "mis@nw.test",
                                                                             "password": "long-pass-123"}).json()["token"]}
        self.assertEqual(self.upload("users", "Email,Role\na@nw.test,viewer\n", mis).status_code, 403)
        self.assertEqual(self.upload("branches", "Branch code,Branch name\nB3,Gulshan\n", mis).json()["saved"], True)
        self.assertEqual(self.c.get("/setup/users/template", headers=mis).status_code, 200)

    def test_5_model_masters_and_missing_formats(self):
        self.assertEqual(self.c.post("/models/distributor", headers=self.h).status_code, 200)
        s = self.steps()
        self.assertEqual((s["masters"]["have"], s["masters"]["need"]), (0, 2))  # products and targets are used
        self.assertIn("B1 · DSR daily sales", s["formats"]["missing"])        # the guide names what is left
        self.c.post("/masters/skus/upload", headers=self.h, files={"file": ("s.csv", b"Code,Name\nS100,Soap\n")})
        self.c.post("/masters/targets/upload", headers=self.h,
                    files={"file": ("t.csv", b"Branch code,Month,Target amount\nB1,2026-12,1000\n")})
        self.assertTrue(self.steps()["masters"]["done"])


if __name__ == "__main__":
    unittest.main()
