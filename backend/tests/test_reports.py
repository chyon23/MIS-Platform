"""Sales flash numbers, Excel content, and the maker-checker workflow up to distribution."""
import datetime as dt
import io
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import httpx

from python_calamine import CalamineWorkbook

from tests.helpers import fresh_db, reset_pool

DAY, PREV = "2026-12-10", "2026-12-09"
FIELDS = [{"name": "sku", "type": "text", "required": True}, {"name": "amount", "type": "number", "required": True}]


REAL_RENDERER = os.environ.get("PDF_RENDERER_URL")
SEEN_HTML = []


class StubRenderer(BaseHTTPRequestHandler):
    """Stands in for the WeasyPrint container so these tests run without Docker."""

    def do_POST(self):
        SEEN_HTML.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
        body = b"%PDF-1.7 stub"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def setUpModule():
    global STORAGE, STUB
    STORAGE = tempfile.TemporaryDirectory()
    os.environ["STORAGE_DIR"] = STORAGE.name
    STUB = ThreadingHTTPServer(("127.0.0.1", 0), StubRenderer)
    threading.Thread(target=STUB.serve_forever, daemon=True).start()
    os.environ["PDF_RENDERER_URL"] = f"http://127.0.0.1:{STUB.server_port}"
    owner = fresh_db()
    from app import bootstrap
    bootstrap.create_tenant(owner, "Reports R", "admin@r.test", "password-r-123")
    bootstrap.create_tenant(owner, "Other S", "admin@s.test", "password-s-123")


def tearDownModule():
    reset_pool()
    STUB.shutdown()
    STORAGE.cleanup()


class Reports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.security import totp
        c = cls.c = TestClient(app)
        cls.totp = staticmethod(totp)
        cls.admin = cls.mfa("admin@r.test", "password-r-123")
        cls.other = cls.mfa("admin@s.test", "password-s-123")
        cls.b = {}
        for code, name in (("R1", "Branch R1"), ("R2", "<script>alert(1)</script>"), ("R3", "মিরপুর")):
            cls.b[code] = c.post("/branches", headers=cls.admin, json={"code": code, "name": name}).json()["id"]
        c.post("/report-types", headers=cls.admin, json={"code": "sales", "name": "Daily sales", "cutoff": "10:00",
                                                         "fields": FIELDS, "key_fields": ["sku"]})
        for role, email in (("mis_officer", "mis@r.test"), ("approver", "appr@r.test"), ("viewer", "view@r.test")):
            r = c.post("/users", headers=cls.admin, json={"email": email, "password": "long-pass-123", "role": role})
            assert r.status_code == 201, r.text
        cls.mis = cls.login("mis@r.test", "long-pass-123")
        cls.appr = cls.mfa("appr@r.test", "long-pass-123")
        cls.viewer = cls.login("view@r.test", "long-pass-123")
        for code in ("R1", "R2"):
            c.post("/mappings", headers=cls.admin, json={"branch_id": cls.b[code], "report_type": "sales", "header_row": 1,
                                                         "columns": {"sku": "sku", "amount": "amount"}})
        c.post("/masters/targets/upload", headers=cls.admin,
               files={"file": ("t.csv", b"Branch code,Month,Target amount\nR1,2026-12,3100000\n")})
        cls.send("R1", PREV, "sku,amount\nA,100\nB,200\n")
        cls.send("R1", DAY, "sku,amount\nA,1000.50\nB,499.50\nTotal,1500\n")
        cls.send("R2", PREV, "sku,amount\nA,700\n")
        cls.send("R2", DAY, "sku,amount\nA,\n")  # rejected: amount missing
        # R3 sends nothing

    @classmethod
    def login(cls, email, password, code=None):
        r = cls.c.post("/auth/login", json={"email": email, "password": password, "totp": code})
        assert r.status_code == 200, r.text
        return {"Authorization": "Bearer " + r.json()["token"]}

    @classmethod
    def mfa(cls, email, password):
        h = cls.login(email, password)
        secret = cls.c.post("/auth/totp/setup", headers=h).json()["secret"]
        return {"Authorization": "Bearer " + cls.c.post("/auth/totp/enable", headers=h,
                                                         json={"code": cls.totp(secret)}).json()["token"]}

    @classmethod
    def send(cls, branch, day, csv_text):
        r = cls.c.post("/submissions", headers=cls.admin, files={"file": ("s.csv", csv_text.encode())},
                       data={"report_type": "sales", "business_date": day, "branch_id": cls.b[branch]})
        assert r.status_code == 201, r.text

    def generate(self, headers=None):
        r = self.c.post("/reports/runs", headers=headers or self.mis, json={"report_type": "sales", "business_date": DAY})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def runs(self, headers=None):
        return self.c.get("/reports/runs", headers=headers or self.mis, params={"report_type": "sales", "business_date": DAY})

    def test_1_numbers_and_excel(self):
        run = self.generate()
        s = next(r for r in self.runs().json() if r["id"] == run["id"])["summary"]
        rows = {r["branch_code"]: r for r in s["rows"]}
        self.assertEqual((rows["R1"]["today"], rows["R1"]["mtd"], rows["R1"]["days_reported"]), ("1500.00", "1800.00", 2))
        self.assertEqual((rows["R1"]["mtd_target"], rows["R1"]["achievement_pct"]), ("1000000.00", "0.2"))
        self.assertEqual((rows["R2"]["day_status"], rows["R2"]["today"], rows["R2"]["mtd"]), ("not_accepted", None, "700.00"))
        self.assertEqual((rows["R3"]["day_status"], rows["R3"]["today"], rows["R3"]["target"]), ("missing", None, None))
        self.assertEqual((s["branches_reported"], s["total"]["today"], s["total"]["mtd"]), (1, "1500.00", "2500.00"))
        # R2 has no target: its 700 counts in the MTD total but not against R1's target (1,800 / 1,000,000)
        self.assertEqual((s["total"]["achievement_pct"], s["total"]["mtd_target"]), ("0.2", "1000000.00"))
        self.assertEqual(s["total"]["need_per_day"], rows["R1"]["need_per_day"])

        f = self.c.get(f"/reports/runs/{run['id']}/file", headers=self.appr)
        self.assertEqual(f.headers["X-Content-SHA256"], run["sha256"])
        wb = CalamineWorkbook.from_filelike(io.BytesIO(f.content))
        flash = [str(c) for row in wb.get_sheet_by_name("Flash").to_python() for c in row]
        self.assertIn("MISSING", flash)
        self.assertIn("NOT ACCEPTED", flash)
        sources = wb.get_sheet_by_name("Sources").to_python()
        self.assertEqual(len(sources) - 1, 3)  # R1 x2 and R2's earlier day; R2's rejected file is not a source

    def test_1b_pdf(self):
        run = self.generate()
        self.assertTrue(run["pdf_sha256"])
        html_sent = SEEN_HTML[-1]
        self.assertIn("&lt;script&gt;", html_sent)  # branch names are escaped, never markup
        self.assertNotIn("<script>", html_sent)
        self.assertIn("মিরপুর", html_sent)
        self.assertIn("MISSING", html_sent)
        pdf = self.c.get(f"/reports/runs/{run['id']}/pdf", headers=self.appr)
        self.assertEqual((pdf.status_code, pdf.content), (200, b"%PDF-1.7 stub"))
        before = len(self.runs().json())
        with mock.patch.dict(os.environ, {"PDF_RENDERER_URL": "http://127.0.0.1:9"}):  # nothing listens there
            r = self.c.post("/reports/runs", headers=self.mis, json={"report_type": "sales", "business_date": DAY})
        self.assertEqual(r.status_code, 503)
        self.assertEqual(len(self.runs().json()), before)  # no half-made run

    @unittest.skipUnless(REAL_RENDERER, "PDF renderer container not configured")
    def test_1c_real_weasyprint(self):
        from app.reports import flash_html, render_pdf
        run = next(r for r in self.runs().json())
        try:
            httpx.get(f"{REAL_RENDERER}/health", timeout=3)
        except httpx.HTTPError:
            self.skipTest("PDF renderer container not running")
        with mock.patch.dict(os.environ, {"PDF_RENDERER_URL": REAL_RENDERER}):
            pdf = render_pdf(flash_html(run["summary"], [], 1, dt.datetime.now(dt.timezone.utc), "0" * 64))
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 5000)

    def test_2_maker_checker_and_distribution(self):
        run = self.generate(self.admin)
        self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/approve", headers=self.admin,
                                     json={"sha256": run["sha256"]}).status_code, 403)  # own report
        self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/approve", headers=self.mis,
                                     json={"sha256": run["sha256"]}).status_code, 403)  # not an approver
        self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/distribute", headers=self.mis).status_code, 409)
        self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/approve", headers=self.appr,
                                     json={"sha256": "0" * 64}).status_code, 409)  # not the reviewed file
        self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/approve", headers=self.appr,
                                     json={"sha256": run["sha256"]}).json()["status"], "approved")
        self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/distribute", headers=self.mis).status_code, 422)  # no list
        self.assertEqual(self.c.put("/reports/recipients/sales", headers=self.admin,
                                    json={"emails": ["boss@r.test\nBcc: x@y.z"]}).status_code, 422)
        self.c.put("/reports/recipients/sales", headers=self.admin, json={"emails": ["Boss@R.test", "cfo@r.test"]})
        with mock.patch("app.report_runs.send_email", return_value=False) as send:
            sent = self.c.post(f"/reports/runs/{run['id']}/distribute", headers=self.mis).json()
        names = [a[0] for a in send.call_args.args[3]]
        self.assertEqual([n.rsplit(".", 1)[1] for n in names], ["pdf", "xlsx"])
        self.assertEqual((sent["status"], sent["to"], sent["revised"]), ("distributed", ["boss@r.test", "cfo@r.test"], False))
        self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/distribute", headers=self.mis).status_code, 409)  # once

        # A correction later is a new version, sent as REVISED; the sent one is untouched.
        fix = self.generate()
        self.c.post(f"/reports/runs/{fix['id']}/approve", headers=self.appr, json={"sha256": fix["sha256"]})
        self.assertTrue(self.c.post(f"/reports/runs/{fix['id']}/distribute", headers=self.mis).json()["revised"])
        statuses = {r["id"]: r["status"] for r in self.runs().json()}
        self.assertEqual(statuses[run["id"]], "distributed")

    def test_3_regenerate_supersedes_and_reject(self):
        a, b = self.generate(), self.generate()
        statuses = {r["id"]: r["status"] for r in self.runs().json()}
        self.assertEqual((statuses[a["id"]], statuses[b["id"]]), ("superseded", "pending_approval"))
        self.assertEqual(self.c.post(f"/reports/runs/{a['id']}/approve", headers=self.appr,
                                     json={"sha256": a["sha256"]}).status_code, 409)
        self.assertEqual(self.c.post(f"/reports/runs/{b['id']}/reject", headers=self.appr,
                                     json={"note": "R2 must resubmit first"}).json()["status"], "rejected")

    def test_4_access(self):
        run = self.generate()
        self.assertEqual(self.runs(self.viewer).status_code, 403)
        self.assertEqual(self.runs(self.other).json(), [])
        self.assertEqual(self.c.get(f"/reports/runs/{run['id']}/file", headers=self.other).status_code, 404)
        self.assertEqual(self.c.post(f"/reports/runs/{run['id']}/approve", headers=self.other,
                                     json={"sha256": run["sha256"]}).status_code, 404)
        self.assertEqual(self.c.post("/reports/runs", headers=self.mis,
                                     json={"report_type": "sales", "business_date": DAY, "amount_field": "sku"}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
