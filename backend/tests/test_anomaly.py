"""Statistical signals: robust z-score against a branch's own history (same weekday when possible)."""
import datetime as dt
import os
import tempfile
import unittest
from decimal import Decimal as D

from app.kpi import anomaly
from tests.helpers import fresh_db, reset_pool

DAY = dt.date(2026, 12, 10)  # a Thursday


def days_back(values, step=1):
    """{date: value} going back from the day before DAY, `step` days apart."""
    return {DAY - dt.timedelta(days=step * (i + 1)): D(v) for i, v in enumerate(values)}


class Pure(unittest.TestCase):
    def test_spike_and_normal(self):
        hist = days_back([98, 104, 101, 99, 103, 97, 100, 102], step=7)  # 8 previous Thursdays
        a = anomaly(D(300), hist, DAY)
        self.assertEqual((a["direction"], a["basis"], a["points"], a["usual"]), ("high", "same_weekday", 8, "100.5"))
        self.assertIsNone(anomaly(D(101), hist, DAY))
        self.assertEqual(anomaly(D(20), hist, DAY)["direction"], "low")

    def test_not_enough_or_flat_history(self):
        self.assertIsNone(anomaly(D(999), days_back([100, 101, 99]), DAY))      # 3 days: too few to judge
        self.assertIsNone(anomaly(D(999), days_back([100] * 10), DAY))          # flat: no spread to compare with

    def test_weekday_rhythm(self):
        # Thursdays are always busy (~500), other days ~100. 480 on a Thursday is normal, not a spike.
        hist = days_back([500, 520, 490, 510], step=7) | {DAY - dt.timedelta(days=d): D(100 + d % 5)
                                                          for d in (1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13)}
        self.assertIsNone(anomaly(D(480), hist, DAY))


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Signals S", "admin@sg.test", "password-sg-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


class ThroughApi(unittest.TestCase):
    def test_values_carry_signals(self):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = TestClient(app)
        h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": "admin@sg.test",
                                                                       "password": "password-sg-123"}).json()["token"]}
        secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
        h = {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}
        b = {k: c.post("/branches", headers=h, json={"code": k, "name": k}).json()["id"] for k in ("A1", "A2")}
        c.post("/report-types", headers=h, json={"code": "sales", "name": "Sales", "cutoff": "23:00", "fields": [
            {"name": "sku", "type": "text", "required": True}, {"name": "amount", "type": "number", "required": True}]})
        for k in b:
            c.post("/mappings", headers=h, json={"branch_id": b[k], "report_type": "sales", "header_row": 1,
                                                 "columns": {"sku": "sku", "amount": "amount"}})
        c.post("/kpis", headers=h, json={"code": "sales", "name": "Sales", "report_type": "sales", "field": "amount",
                                         "agg": "sum"})
        wobble = [990, 1010, 1005, 995, 1020, 980, 1000, 1015, 985, 1002]
        for i, w in enumerate(wobble, start=1):  # ten earlier days, both branches around 1000
            day = str(DAY - dt.timedelta(days=i))
            for k in b:
                c.post("/submissions", headers=h, files={"file": ("s.csv", f"sku,amount\nA,{w}\n".encode())},
                       data={"report_type": "sales", "business_date": day, "branch_id": b[k]})
        for k, amount in (("A1", 5000), ("A2", 1003)):
            c.post("/submissions", headers=h, files={"file": ("s.csv", f"sku,amount\nA,{amount}\n".encode())},
                   data={"report_type": "sales", "business_date": str(DAY), "branch_id": b[k]})
        v = c.get("/kpis/values", headers=h, params={"business_date": str(DAY)}).json()[0]
        signals = {x["branch_code"]: x["anomaly"] for x in v["branches"]}
        self.assertEqual((signals["A1"]["direction"], signals["A1"]["basis"]), ("high", "recent_days"))
        self.assertIsNone(signals["A2"])


if __name__ == "__main__":
    unittest.main()
