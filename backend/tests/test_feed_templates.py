"""Templates (production, headcount), ratio KPIs, new cross-checks, KPI trend and the read-only data feed."""
import csv
import datetime as dt
import io
import os
import tempfile
import unittest

from tests.helpers import fresh_db, reset_pool

DAY = dt.date(2026, 12, 10)


def setUpModule():
    global STORAGE
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Feed Co", "admin@fd.test", "password-fd-123")
    bootstrap.create_tenant(owner, "Other Co", "admin@ot.test", "password-ot-123")


def tearDownModule():
    reset_pool()
    STORAGE.cleanup()


def login(c, email, password):
    from app.security import totp
    h = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": email, "password": password}).json()["token"]}
    secret = c.post("/auth/totp/setup", headers=h).json()["secret"]
    return {"Authorization": "Bearer " + c.post("/auth/totp/enable", headers=h, json={"code": totp(secret)}).json()["token"]}


def rows(resp):
    assert resp.status_code == 200, resp.text
    return list(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig"))))


class FeedAndTemplates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        c = cls.c = TestClient(app)
        cls.h = login(c, "admin@fd.test", "password-fd-123")
        cls.b = {k: c.post("/branches", headers=cls.h, json={"code": k, "name": k}).json()["id"] for k in ("F1", "F2", "F3")}
        for key in ("production", "headcount"):
            r = c.post(f"/templates/{key}", headers=cls.h)
            assert r.status_code == 200, r.text
        cls.again = c.post("/templates/headcount", headers=cls.h).json()
        cols = {"production": ["line", "style", "target_qty", "produced_qty", "rejected_qty", "operators"],
                "headcount": ["department", "on_roll", "present", "absent", "leave", "late"]}
        for k in cls.b:
            for rt, names in cols.items():
                c.post("/mappings", headers=cls.h, json={"branch_id": cls.b[k], "report_type": rt, "header_row": 1,
                                                         "columns": {n: n for n in names}})
        cls.subs = {}

        def send(rt, branch, text, day=DAY):
            r = c.post("/submissions", headers=cls.h, files={"file": ("f.csv", text.encode())},
                       data={"report_type": rt, "business_date": str(day), "branch_id": cls.b[branch]})
            assert r.status_code == 201, r.text
            cls.subs[(rt, branch, str(day))] = r.json()
        send("production", "F1", "line,style,target_qty,produced_qty,rejected_qty,operators\n"
                                 "L1,=HYPERLINK(1),1000,900,9,30\nL2,S2,1000,800,16,28\n")
        send("production", "F2", "line,style,target_qty,produced_qty,rejected_qty,operators\nL1,S1,500,500,50,20\n")
        send("production", "F3", "line,style,target_qty,produced_qty,rejected_qty,operators\nL1,S1,500,100,200,20\n")
        send("production", "F1", "line,style,target_qty,produced_qty,rejected_qty,operators\nL1,S1,1000,1000,0,30\n",
             DAY - dt.timedelta(days=1))
        send("headcount", "F1", "department,on_roll,present,absent,leave,late\nCutting,100,90,6,4,3\nSewing,200,180,10,5,40\n")

    def submission(self, rt, branch, day=DAY):
        return self.subs[(rt, branch, str(day))]

    def test_template_created_once(self):
        self.assertEqual(self.again["created"], [])
        kpis = {k["code"]: k for k in self.c.get("/kpis", headers=self.h).json()}
        self.assertEqual(kpis["attendance_rate"]["agg"], "ratio")
        self.assertEqual(kpis["attendance_rate"]["denominator"], "on_roll")

    def test_cross_checks(self):
        self.assertEqual(self.submission("production", "F3")["processing"], "rejected")  # rejected > produced blocks
        hc = self.submission("headcount", "F1")
        self.assertEqual(hc["processing"], "accepted")  # warnings only
        codes = sorted((i["code"], i["row"]) for i in hc["issues"])
        self.assertEqual(codes, [("sum_mismatch", 3)])  # Sewing: 180+10+5 = 195, not 200; late 40 <= present 180

    def test_ratio_values(self):
        v = {k["code"]: k for k in self.c.get("/kpis/values", headers=self.h, params={"business_date": str(DAY)}).json()}
        by = {b["branch_code"]: b["value"] for b in v["prod_achievement"]["branches"]}
        self.assertEqual(by, {"F1": "85", "F2": "100", "F3": None})  # F3 rejected: empty, never 0
        self.assertEqual(v["prod_achievement"]["total"], "88")  # (900+800+500) / (1000+1000+500), weighted
        self.assertEqual(v["prod_rejection"]["total"], "3.4091")  # 75 / 2200, to 4 decimal places
        self.assertEqual(v["attendance_rate"]["total"], "90")

    def test_trend(self):
        r = self.c.get("/kpis/trend", headers=self.h, params={"end": str(DAY), "days": 3})
        self.assertEqual(r.status_code, 200, r.text)
        t = {k["code"]: k for k in r.json()}["prod_output"]
        self.assertEqual(t["dates"], [str(DAY - dt.timedelta(days=2)), str(DAY - dt.timedelta(days=1)), str(DAY)])
        self.assertEqual(t["total"], [None, "1000", "2200"])
        self.assertEqual(t["branches"]["F2"], [None, None, "500"])
        self.assertEqual(self.c.get("/kpis/trend", headers=self.h, params={"end": str(DAY), "days": 400}).status_code, 422)

    def test_feed(self):
        c = self.c
        key = c.post("/feed/keys", headers=self.h, json={"name": "Power BI", "report_types": ["production"]}).json()["key"]
        fh = {"X-Api-Key": key}
        params = {"report_type": "production", "date_from": str(DAY - dt.timedelta(days=1)), "date_to": str(DAY)}
        data = rows(c.get("/feed/rows.csv", headers=fh, params=params))
        self.assertEqual([(r["business_date"], r["branch_code"], r["produced_qty"]) for r in data],
                         [(str(DAY - dt.timedelta(days=1)), "F1", "1000"), (str(DAY), "F1", "900"),
                          (str(DAY), "F1", "800"), (str(DAY), "F2", "500")])  # F3 was rejected: not in the feed
        self.assertEqual(data[1]["style"], "'=HYPERLINK(1)")  # never a live formula in Excel
        kp = rows(c.get("/feed/kpis.csv", headers=fh, params={"date_from": str(DAY), "date_to": str(DAY)}))
        self.assertEqual({r["kpi_code"] for r in kp}, {"prod_achievement", "prod_rejection", "prod_output"})  # no headcount
        f3 = next(r for r in kp if r["kpi_code"] == "prod_output" and r["branch_code"] == "F3")
        self.assertEqual((f3["value"], f3["status"]), ("", "not_accepted"))
        # the key cannot read other report types, upload, or act as a user; a revoked key stops working
        self.assertEqual(c.get("/feed/rows.csv", headers=fh, params={**params, "report_type": "headcount"}).status_code, 403)
        self.assertEqual(c.get("/kpis", headers={"Authorization": "Bearer " + key}).status_code, 401)
        self.assertEqual(c.post("/connector/submissions", headers=fh, files={"file": ("f.csv", b"a")},
                                data={"report_type": "production", "business_date": str(DAY)}).status_code, 401)
        self.assertEqual(c.get("/feed/rows.csv", headers={"X-Api-Key": key[:-2] + "xx"}, params=params).status_code, 401)
        key_id = next(k["id"] for k in c.get("/feed/keys", headers=self.h).json() if k["name"] == "Power BI")
        c.post(f"/feed/keys/{key_id}/revoke", headers=self.h)
        self.assertEqual(c.get("/feed/rows.csv", headers=fh, params=params).status_code, 401)

    def test_feed_is_per_company(self):
        other = login(self.c, "admin@ot.test", "password-ot-123")
        self.c.post("/templates/production", headers=other)
        key = self.c.post("/feed/keys", headers=other, json={"name": "BI", "report_types": ["production"]}).json()["key"]
        data = rows(self.c.get("/feed/rows.csv", headers={"X-Api-Key": key},
                               params={"report_type": "production", "date_from": str(DAY), "date_to": str(DAY)}))
        self.assertEqual(data, [])

    def test_only_admin_makes_feed_keys(self):
        self.c.post("/users", headers=self.h, json={"email": "mis@fd.test", "password": "long-pass-123", "role": "mis_officer"})
        mis = {"Authorization": "Bearer " + self.c.post("/auth/login", json={"email": "mis@fd.test",
                                                                             "password": "long-pass-123"}).json()["token"]}
        self.assertEqual(self.c.post("/feed/keys", headers=mis, json={"name": "x", "report_types": ["production"]}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
