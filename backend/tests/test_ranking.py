"""Branch ranking (on time / late / missing / sent back) and the morning summary email."""
import datetime as dt
import os
import tempfile
import unittest

import psycopg2

from tests.helpers import fresh_db, reset_pool

COLS = ["bills", "covers", "net_sales", "discount", "food_cost", "wastage"]


def setUpModule():
    global STORAGE, OWNER
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    OWNER = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(OWNER, "Rank Co", "admin@rk.test", "password-rk-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class Ranking(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": "admin@rk.test",
                                                                       "password": "password-rk-123"}).json()["token"]}
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        cls.h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        cls.b = {k: c.post("/branches", headers=cls.h, json={"code": k, "name": k}).json()["id"] for k in ("R1", "R2", "R3")}
        assert c.post("/models/restaurant", headers=cls.h).status_code == 200
        for k in cls.b:
            c.post("/mappings", headers=cls.h, json={"branch_id": cls.b[k], "report_type": "outlet_day", "header_row": 1,
                                                     "columns": {f: f for f in COLS}})
        cls.d1, cls.d2 = dt.date.today() - dt.timedelta(days=3), dt.date.today() - dt.timedelta(days=2)
        good, bad = "100,180,50000,1000,15000,600", "100,180,abc,1000,15000,600"
        # R1: both days on time. R2: day 1 late; day 2 one file sent back, never fixed. R3: nothing.
        sends = [("R1", cls.d1, good), ("R1", cls.d2, good), ("R2", cls.d1, good), ("R2", cls.d2, bad)]
        for k, day, line in sends:
            r = c.post("/submissions", headers=cls.h, files={"file": ("d.csv", (",".join(COLS) + "\n" + line + "\n").encode())},
                       data={"report_type": "outlet_day", "business_date": str(day), "branch_id": cls.b[k]})
            assert r.status_code == 201, r.text
        with psycopg2.connect(OWNER) as conn, conn.cursor() as cur:
            # files were uploaded just now; move R1's to an hour before each cut-off, and everything into the past
            cur.execute("""UPDATE submissions s SET received_at = ((s.business_date + rt.cutoff) AT TIME ZONE rt.timezone)
                                                                  - interval '1 hour'
                             FROM report_types rt, branches b
                            WHERE rt.id = s.report_type_id AND b.id = s.branch_id AND b.code = 'R1'""")
            cur.execute("UPDATE branches SET created_at = now() - interval '10 days'")
            cur.execute("UPDATE report_types SET created_at = now() - interval '10 days'")
            cur.execute("SELECT id FROM tenants")
            cls.tenant = cur.fetchone()[0]

    def rank(self):
        from app.db import tx
        from app.ranking import branch_ranking
        with tx(self.tenant) as cur:
            return {r["code"]: r for r in branch_ranking(cur, self.d1, self.d2)}

    def test_counts_and_order(self):
        r = self.rank()
        pick = lambda x: (x["rank"], x["expected"], x["on_time"], x["late"], x["missing"], x["rejected_files"])  # noqa: E731
        self.assertEqual(pick(r["R1"]), (1, 2, 2, 0, 0, 0))
        self.assertEqual(pick(r["R2"]), (2, 2, 0, 2, 0, 1))  # a rejected file still counts as sent (late)
        self.assertEqual(pick(r["R3"]), (3, 2, 0, 0, 2, 0))  # missing ranks below late
        self.assertEqual(r["R1"]["on_time_pct"], 100.0)

    def test_new_branch_not_missing_before_it_existed(self):
        from app.db import tx
        from app.ranking import branch_ranking
        new = self.c.post("/branches", headers=self.h, json={"code": "R4", "name": "R4"}).json()["id"]
        with tx(self.tenant) as cur:
            codes = {r["code"] for r in branch_ranking(cur, self.d1, self.d2)}
        self.assertNotIn("R4", codes)
        self.assertTrue(new)

    def test_api(self):
        r = self.c.get("/ranking", headers=self.h, params={"days": 7})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["branches"][0]["code"], "R1")
        self.assertEqual(self.c.get("/ranking", headers=self.h, params={"days": 3}).status_code, 422)

    def test_morning_summary(self):
        from app.ranking import morning_summaries
        self.assertEqual(morning_summaries(self.d2), [])  # nobody chosen: not sent
        bad = self.c.put("/setup/summary", headers=self.h, json={"summary_to": ["not-an-email"]})
        self.assertEqual(bad.status_code, 422)
        r = self.c.put("/setup/summary", headers=self.h, json={"summary_to": ["Owner@RK.test", "owner@rk.test"]})
        self.assertEqual(r.json(), {"summary_to": ["owner@rk.test"]})
        sent = morning_summaries(self.d2)
        self.assertEqual([s["to"] for s in sent], [["owner@rk.test"]])
        self.assertEqual(morning_summaries(self.d2), [])  # once per day
        body = self.c.get("/setup/summary/preview", headers=self.h).json()["body"]
        self.assertIn("Least punctual branches", body)
