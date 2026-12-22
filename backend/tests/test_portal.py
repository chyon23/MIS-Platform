"""Submission portal tests: uploads, file checks, status board, scoping, reminders, email-in."""
import datetime as dt
import io
import os
import tempfile
import unittest
import zipfile
from email.message import EmailMessage

from tests.helpers import fresh_db, reset_pool

DHAKA = dt.timezone(dt.timedelta(hours=6))  # Bangladesh has no daylight saving


def xlsx(extra: dict | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "<workbook/>")
        for name, body in (extra or {}).items():
            z.writestr(name, body)
    return buf.getvalue()


def setUpModule():
    global OWNER_TEST, STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    OWNER_TEST = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(OWNER_TEST, "Retail P", "admin@p.test", "password-p-123")
    bootstrap.create_tenant(OWNER_TEST, "Retail Q", "admin@q.test", "password-q-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class Portal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        cls.c = TestClient(app)
        cls.today = dt.datetime.now(DHAKA).date()
        cls.hp = cls.mfa_login(totp, "admin@p.test", "password-p-123")
        cls.hq = cls.mfa_login(totp, "admin@q.test", "password-q-123")
        cls.branch = {}
        for code in ("P1", "P2", "P3"):
            r = cls.c.post("/branches", headers=cls.hp, json={"code": code, "name": f"Branch {code}"})
            cls.branch[code] = r.json()["id"]
        # cut-off 00:00 is always past for today; 23:59:59 is (almost) never past
        cls.c.post("/report-types", headers=cls.hp, json={"code": "late_rt", "name": "Daily sales", "cutoff": "00:00"})
        cls.c.post("/report-types", headers=cls.hp, json={"code": "open_rt", "name": "Stock", "cutoff": "23:59:59"})
        for code in ("P1", "P2"):
            r = cls.c.post("/users", headers=cls.hp, json={"email": f"sub{code.lower()}@p.test", "password": "submit-pass-1",
                                                          "role": "submitter", "branch_id": cls.branch[code]})
            assert r.status_code == 201, r.text
        cls.hs1 = cls.login("subp1@p.test", "submit-pass-1")

    @classmethod
    def login(cls, email, password, code=None):
        r = cls.c.post("/auth/login", json={"email": email, "password": password, "totp": code})
        assert r.status_code == 200, r.text
        return {"Authorization": "Bearer " + r.json()["token"]}

    @classmethod
    def mfa_login(cls, totp, email, password):
        h = cls.login(email, password)
        secret = cls.c.post("/auth/totp/setup", headers=h).json()["secret"]
        return {"Authorization": "Bearer " + cls.c.post("/auth/totp/enable", headers=h,
                                                         json={"code": totp(secret)}).json()["token"]}

    def upload(self, headers, report_type, name, data, date=None, branch_id=None):
        form = {"report_type": report_type, "business_date": str(date or self.today)}
        if branch_id:
            form["branch_id"] = branch_id
        return self.c.post("/submissions", headers=headers, data=form, files={"file": (name, data)})

    def board(self, headers, report_type, date=None):
        params = {"report_type": report_type} | ({"business_date": str(date)} if date else {})
        r = self.c.get("/status", headers=headers, params=params)
        self.assertEqual(r.status_code, 200, r.text)
        return {b["branch_code"]: b["status"] for b in r.json()["branches"]}, r.json()

    def test_1_upload_and_status_board(self):
        r = self.upload(self.hs1, "late_rt", "sales.xlsx", xlsx())
        self.assertEqual(r.status_code, 201, r.text)
        self.assertTrue(r.json()["late"])
        statuses, raw = self.board(self.hp, "late_rt")
        self.assertEqual(statuses, {"P1": "late", "P2": "missing", "P3": "missing"})  # missing is never zero
        self.assertEqual(raw["summary"], "1/3 submitted")
        r = self.upload(self.hs1, "open_rt", "stock.csv", "sku,qty\nA,1\n".encode())
        self.assertEqual(r.status_code, 201, r.text)
        self.assertFalse(r.json()["late"])
        statuses, _ = self.board(self.hp, "open_rt")
        self.assertEqual(statuses, {"P1": "on_time", "P2": "pending", "P3": "pending"})

    def test_2_submitter_is_scoped_to_own_branch(self):
        r = self.upload(self.hs1, "late_rt", "x.csv", b"a,b\n1,2\n", branch_id=self.branch["P3"])
        self.assertEqual(r.status_code, 201)
        statuses, raw = self.board(self.hs1, "late_rt")
        self.assertEqual(list(statuses), ["P1"])  # sees only own branch
        statuses, _ = self.board(self.hp, "late_rt")
        self.assertEqual(statuses["P3"], "missing")  # the forced branch_id was ignored
        self.assertEqual(self.c.post("/report-types", headers=self.hs1,
                                     json={"code": "zz", "name": "z", "cutoff": "10:00"}).status_code, 403)

    def test_3_bad_files_rejected(self):
        cases = [("macro.xlsm", xlsx()), ("run.exe", b"MZ"), ("empty.csv", b""),
                 ("macro.xlsx", xlsx({"xl/vbaProject.bin": "x"})), ("fake.xlsx", b"not a zip"),
                 ("fake.xls", b"plain text"), ("latin.csv", "café".encode("latin-1"))]
        for name, data in cases:
            with self.subTest(name=name):
                self.assertEqual(self.upload(self.hs1, "late_rt", name, data).status_code, 422)
        future = self.today + dt.timedelta(days=2)
        self.assertEqual(self.upload(self.hs1, "late_rt", "a.csv", b"a\n", date=future).status_code, 422)
        self.assertEqual(self.upload(self.hs1, "nope", "a.csv", b"a\n").status_code, 422)
        self.assertEqual(self.upload(self.hp, "late_rt", "a.csv", b"a\n", branch_id="not-a-uuid").status_code, 422)

    def test_4_other_tenant_sees_nothing(self):
        subs = self.c.get("/submissions", headers=self.hp,
                          params={"report_type": "late_rt", "business_date": str(self.today)}).json()
        self.assertTrue(subs)
        sid = subs[0]["id"]
        self.assertEqual(self.c.get(f"/status", headers=self.hq, params={"report_type": "late_rt"}).status_code, 404)
        self.assertEqual(self.c.get(f"/submissions/{sid}/file", headers=self.hq).status_code, 404)
        self.assertEqual(self.c.get("/submissions", headers=self.hq,
                                    params={"report_type": "late_rt", "business_date": str(self.today)}).json(), [])
        self.assertEqual(self.upload(self.hq, "late_rt", "a.csv", b"a\n", branch_id=self.branch["P1"]).status_code, 422)

    def test_5_download_is_unchanged_and_staff_only(self):
        data = xlsx({"xl/sheet1.xml": "<sheet>raw</sheet>"})
        sid = self.upload(self.hs1, "open_rt", "raw.xlsx", data).json()["id"]
        r = self.c.get(f"/submissions/{sid}/file", headers=self.hp)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, data)
        self.assertEqual(self.c.get(f"/submissions/{sid}/file", headers=self.hs1).status_code, 403)

    def test_6_reminders_once_per_day(self):
        from app.jobs import remind
        first = remind()
        sent = {(s["branch"], s["report_type"]) for s in first}
        self.assertIn(("P2", "late_rt"), sent)          # missing after cut-off, has a submitter
        self.assertNotIn(("P1", "late_rt"), sent)       # already submitted
        self.assertNotIn(("P3", "late_rt"), sent)       # no submitter to remind
        self.assertFalse(any(rt == "open_rt" for _, rt in sent))  # before cut-off
        self.assertEqual(remind(), [])                  # not repeated the same day

    def test_7_email_in(self):
        from app.email_in import ingest
        token = next(b["intake_token"] for b in self.c.get("/branches", headers=self.hp).json() if b["code"] == "P1")
        self.assertNotIn("intake_token", self.c.get("/branches", headers=self.hs1).json()[0])

        def mail(to, sender, subject, attach=("s.csv", b"a,b\n1,2\n")):
            m = EmailMessage()
            m["To"], m["From"], m["Subject"] = to, sender, subject
            m.set_content("see attached")
            if attach:
                m.add_attachment(attach[1], maintype="application", subtype="octet-stream", filename=attach[0])
            return m

        ok = ingest(mail(f"mis+{token}@inbox.test", "SubP1@p.test", f"[open_rt] {self.today}"))
        self.assertEqual(ok[0]["status"], "received", ok)
        self.assertEqual(ingest(mail(f"mis+{token}@inbox.test", "subp2@p.test", "[open_rt]"))[0]["status"], "ignored")
        self.assertEqual(ingest(mail("mis+" + "0" * 32 + "@inbox.test", "subp1@p.test", "[open_rt]"))[0]["status"],
                         "ignored")
        bad = ingest(mail(f"mis+{token}@inbox.test", "subp1@p.test", "[open_rt]", ("m.xlsm", b"x")))
        self.assertEqual(bad[0]["status"], "rejected")
        audit = self.c.get("/audit", headers=self.hp).json()
        self.assertTrue(any(a["action"] == "submission.rejected" for a in audit))
        self.assertTrue(any(a["details"].get("channel") == "email" and a["action"] == "submission.received"
                            for a in audit))


if __name__ == "__main__":
    unittest.main()
