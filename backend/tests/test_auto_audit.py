"""Automatic report runs (scheduler) and the audit log screen's API."""
import csv
import datetime as dt
import io
import os
import tempfile
import unittest
from unittest import mock

from tests.helpers import fresh_db, reset_pool

DAY = dt.date(2026, 12, 10)
BD = dt.timezone(dt.timedelta(hours=6))


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    os.environ.pop("PDF_RENDERER_URL", None)  # PDF is optional; the renderer has its own tests
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Auto Co", "admin@au.test", "password-au-123")
    bootstrap.create_tenant(owner, "Quiet Co", "admin@qu.test", "password-qu-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


def login(c, email, password, mfa=True):
    from app.security import totp
    h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": email, "password": password}).json()["token"]}
    if not mfa:
        return h
    secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
    return {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}


class AutoReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        c = cls.c = TestClient(app)
        cls.h = login(c, "admin@au.test", "password-au-123")
        c.post("/users", headers=cls.h, json={"email": "appr@au.test", "password": "long-pass-123", "role": "approver"})
        c.post("/users", headers=cls.h, json={"email": "mis@au.test", "password": "long-pass-123", "role": "mis_officer"})
        cls.mis = login(c, "mis@au.test", "long-pass-123", mfa=False)
        cls.appr = login(c, "appr@au.test", "long-pass-123")
        b = c.post("/branches", headers=cls.h, json={"code": "A1", "name": "A1"}).json()["id"]
        c.post("/report-types", headers=cls.h, json={"code": "sales", "name": "Sales", "cutoff": "10:00", "fields": [
            {"name": "sku", "type": "text", "required": True}, {"name": "amount", "type": "number", "required": True}]})
        c.post("/mappings", headers=cls.h, json={"branch_id": b, "report_type": "sales", "header_row": 1,
                                                 "columns": {"sku": "sku", "amount": "amount"}})
        c.post("/submissions", headers=cls.h, files={"file": ("s.csv", b"sku,amount\nA,100\n")},
               data={"report_type": "sales", "business_date": str(DAY), "branch_id": b})

    def run_job(self, at: dt.datetime):
        from app import jobs
        with mock.patch.object(jobs, "send_email", return_value=False) as sent:
            made = jobs.auto_reports(at)
        return made, sent

    def runs(self, day):
        return self.c.get("/reports/runs", headers=self.mis, params={"report_type": "sales", "business_date": str(day)}).json()

    def test_1_schedule_permissions_and_validation(self):
        r = self.c.put("/reports/schedules", headers=self.appr, json={"report_type": "sales", "run_at": "11:00"})
        self.assertEqual(r.status_code, 403)  # approvers check reports, they do not set them up
        self.assertEqual(self.c.put("/reports/schedules", headers=self.mis,
                                    json={"report_type": "nope", "run_at": "11:00"}).status_code, 422)
        r = self.c.put("/reports/schedules", headers=self.mis, json={"report_type": "sales", "run_at": "11:00"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(self.c.get("/reports/schedules", headers=self.mis).json()), 1)

    def test_2_runs_once_when_due(self):
        made, _ = self.run_job(dt.datetime.combine(DAY, dt.time(10, 30), BD))
        self.assertEqual(made, [])  # not 11:00 yet
        made, sent = self.run_job(dt.datetime.combine(DAY, dt.time(11, 5), BD))
        self.assertEqual([m["date"] for m in made], [str(DAY)])
        self.assertEqual(sorted(sent.call_args.args[0]), ["admin@au.test", "appr@au.test"])
        run = self.runs(DAY)[0]
        self.assertEqual((run["status"], run["generated_by"]), ("pending_approval", "scheduler"))
        made, _ = self.run_job(dt.datetime.combine(DAY, dt.time(11, 10), BD))
        self.assertEqual(made, [])  # never twice for the same day
        self.assertEqual(len(self.runs(DAY)), 1)

    def test_3_scheduled_run_still_needs_approval(self):
        run = self.runs(DAY)[0]
        self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/distribute", headers=self.mis).status_code, 409)
        r = self.c.post(f"/reports/runs/{run['id']}/approve", headers=self.appr, json={"sha256": run["sha256"]})
        self.assertEqual(r.status_code, 200, r.text)

    def test_4_skips_when_a_person_already_made_it_and_records_errors_once(self):
        next_day = DAY + dt.timedelta(days=1)
        self.c.post("/reports/runs", headers=self.mis, json={"report_type": "sales", "business_date": str(next_day)})
        made, _ = self.run_job(dt.datetime.combine(next_day, dt.time(12), BD))
        self.assertEqual(made, [])
        self.c.put("/reports/schedules", headers=self.mis, json={"report_type": "sales", "run_at": "11:00",
                                                                 "amount_field": "no_such_field"})
        later = DAY + dt.timedelta(days=2)
        for _ in range(2):
            made, _ = self.run_job(dt.datetime.combine(later, dt.time(12), BD))
            self.assertEqual(made, [])
        log = self.c.get("/audit", headers=self.h, params={"action": "report.auto_failed"}).json()
        self.assertEqual(len(log), 1)  # recorded once, not every five minutes

    def test_5_audit_filters_and_csv(self):
        everything = self.c.get("/audit", headers=self.h, params={"limit": 500}).json()
        self.assertTrue(any(r["actor"] == "system" and r["action"] == "report.auto_generated" for r in everything))
        mine = self.c.get("/audit", headers=self.h, params={"actor": "mis@au.test"}).json()
        self.assertTrue(mine and all(r["actor"] == "mis@au.test" for r in mine))
        page1 = self.c.get("/audit", headers=self.h, params={"limit": 3}).json()
        page2 = self.c.get("/audit", headers=self.h, params={"limit": 3, "before_id": page1[-1]["id"]}).json()
        self.assertTrue(page2 and page2[0]["id"] < page1[-1]["id"])
        self.assertEqual(self.c.get("/audit", headers=self.h, params={"action": "%"}).json(), [])  # no wildcard trick
        r = self.c.get("/audit.csv", headers=self.h, params={"action": "report."})
        rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
        self.assertTrue(rows and all(x["action"].startswith("report.") for x in rows))
        self.assertEqual(self.c.get("/audit", headers=self.mis).status_code, 403)
        self.assertEqual(self.c.get("/audit.csv", headers=self.mis).status_code, 403)

    def test_6_other_company_sees_nothing(self):
        other = login(self.c, "admin@qu.test", "password-qu-123")
        self.assertEqual(self.c.get("/reports/schedules", headers=other).json(), [])
        log = self.c.get("/audit", headers=other, params={"limit": 500}).json()
        self.assertFalse(any("report" in r["action"] for r in log))


if __name__ == "__main__":
    unittest.main()
