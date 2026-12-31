"""A company's own data: export everything as one zip, and delete everything when the company leaves.

Export runs as the app role, so row-level security guarantees it holds only that company's rows. Secrets are left
out (password and two-step hashes, key hashes, email-in tokens): they are useless to the customer and dangerous in a
file. Deletion needs the database owner and is a server command, never a button: see bootstrap.py.
"""
import csv
import datetime as dt
import io
import json
import os
import shutil
import tempfile
import uuid
import zipfile
from decimal import Decimal

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from . import audit
from .db import tx
from .deps import User, require
from .files import storage_root

router = APIRouter()

# Every table holding company rows, children before parents (the order deletion needs; export just reverses it).
TABLES = ["whatsapp_drafts", "visits", "beat_plans", "schemes", "parties", "dsr_targets", "holidays", "layouts", "ai_drafts", "kpi_alerts", "kpi_thresholds", "kpis", "recon_items", "recon_runs", "recon_defs",
          "report_recipients", "report_schedules", "report_runs", "submission_rows", "submissions", "mappings",
          "targets", "skus", "api_keys", "feed_keys", "tenant_settings", "audit_log", "users", "branches",
          "report_types"]
SECRET_COLUMNS = {"users": {"password_hash", "totp_secret", "totp_pending", "totp_last_step", "whatsapp_code"}, "api_keys": {"secret_hash"},
                  "feed_keys": {"secret_hash"}, "branches": {"intake_token"}}

README = """Company data export

data/<table>.csv   every record of the company, one file per table (UTF-8, open in Excel with Data > From Text/CSV)
files/<sha256>     every stored file: uploaded branch files and generated report files, named by their SHA-256;
                   data/submissions.csv and data/report_runs.csv say which is which
Left out on purpose: password and two-step sign-in secrets, API and feed key hashes, email-in address tokens.
Uploaded files already deleted under the retention period are not included (data/submissions.csv shows them as purged).
Exported: {at}
"""


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, default=str)
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, (Decimal, uuid.UUID)):
        return str(v)
    return v


def export_zip(tenant_id, path: str) -> dict:
    """Write the company's export to path. Returns {table: rows, "files": n}."""
    counts = {}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z, tx(tenant_id) as cur:
        z.writestr("README.txt", README.format(at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")))
        for table in reversed(TABLES):
            cur.execute(f"SELECT * FROM {table}")  # table names are constants above, never input
            rows = cur.fetchall()
            hidden = SECRET_COLUMNS.get(table, set())
            cols = [c.name for c in cur.description if c.name not in hidden]
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(cols)
            w.writerows([_cell(r[c]) for c in cols] for r in rows)
            z.writestr(f"data/{table}.csv", "\ufeff" + buf.getvalue())  # BOM: Excel then reads Bangla correctly
            counts[table] = len(rows)
        folder = storage_root() / str(tenant_id)
        files = sorted(p for p in folder.iterdir() if p.is_file() and not p.name.endswith(".part")) if folder.exists() else []
        for p in files:
            z.write(p, f"files/{p.name}")
        counts["files"] = len(files)
    return counts


@router.get("/setup/export")
def export_company(user: User = Depends(require("admin"))):
    fd, path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    try:
        counts = export_zip(user.tenant_id, path)
    except Exception:
        os.unlink(path)
        raise
    with tx(user.tenant_id, user.id) as cur:
        audit.record(cur, user.tenant_id, user.id, "company.exported", None, counts)
    name = f"company-data-{dt.date.today()}.zip"
    return FileResponse(path, media_type="application/zip", filename=name, background=BackgroundTask(os.unlink, path))


def delete_tenant(owner_url: str, tenant_id: str) -> dict:
    """Remove every row and stored file of one company. Irreversible; backups keep copies until they rotate out.

    Runs as the owner in one transaction: either all rows go or none. Files are removed after the commit."""
    import psycopg2
    counts = {}
    with psycopg2.connect(owner_url) as conn, conn.cursor() as cur:
        cur.execute("SELECT name FROM tenants WHERE id = %s FOR UPDATE", (tenant_id,))
        if not cur.fetchone():
            raise ValueError("No company with that id")
        cur.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant_id,))  # RLS policies admit this tenant
        cur.execute("""SELECT table_name FROM information_schema.columns
                        WHERE table_schema = 'public' AND column_name = 'tenant_id'""")
        missing = {r[0] for r in cur.fetchall()} - set(TABLES)
        if missing:  # a table added later must be added to TABLES before anything is deleted
            raise RuntimeError(f"Tables not covered by deletion: {sorted(missing)}")
        for table in TABLES:
            cur.execute(f"DELETE FROM {table} WHERE tenant_id = %s", (tenant_id,))
            counts[table] = cur.rowcount
        cur.execute("DELETE FROM tenants WHERE id = %s", (tenant_id,))
    folder = storage_root() / str(tenant_id)
    counts["files"] = sum(1 for p in folder.iterdir() if p.is_file()) if folder.exists() else 0
    shutil.rmtree(folder, ignore_errors=True)
    return counts
