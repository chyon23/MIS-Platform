"""Getting a new company started: a progress checklist, and branches/users imported from one Excel or CSV file.

Imports are all-or-nothing like master data: any blocking problem and nothing is saved, with row numbers.
Existing branches keep their code and get the new name; existing users are never changed by an import.
"""
import io
import secrets
from typing import Literal

import xlsxwriter
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import audit
from .db import tx
from .deps import EMAIL, User, require
from .files import MAX_BYTES, FileRejected, check_file
from .masters import XLSX
from .parse import Unreadable, apply_mapping, code_norm, issue, norm_header, read_sheet
from .portal import STAFF
from .security import hash_password

router = APIRouter(prefix="/setup")
ROLES = ("admin", "mis_officer", "approver", "submitter", "viewer")
KINDS = {
    "branches": {"fields": [{"name": "code", "label": "Branch code", "type": "text", "required": True},
                            {"name": "name", "label": "Branch name", "type": "text", "required": True}],
                 "example": ["D06", "Uttara"], "key": ["code"], "roles": ("admin", "mis_officer")},
    "users": {"fields": [{"name": "email", "label": "Email", "type": "text", "required": True},
                         {"name": "role", "label": "Role", "type": "text", "required": True},
                         {"name": "branch_code", "label": "Branch code", "type": "text"}],
              "example": ["d06@company.com", "submitter", "D06"], "key": ["email"], "roles": ("admin",)},
}


@router.get("/progress")
def progress(user: User = Depends(require(*STAFF))):
    """The steps from an empty company to the first approved report, each with what is there so far."""
    with tx(user.tenant_id, user.id) as cur:
        def n(sql: str, *args) -> int:
            cur.execute(sql, args)
            return cur.fetchone()["n"]
        branches = n("SELECT count(*) AS n FROM branches")
        expected = n("""SELECT count(*) AS n FROM report_types rt JOIN branches b
                         ON rt.expected_branches IS NULL OR b.id = ANY(rt.expected_branches)
                        WHERE jsonb_array_length(rt.fields) > 0""")
        mapped = n("""SELECT count(DISTINCT (m.branch_id, m.report_type_id)) AS n FROM mappings m
                        JOIN report_types rt ON rt.id = m.report_type_id JOIN branches b ON b.id = m.branch_id
                       WHERE rt.expected_branches IS NULL OR b.id = ANY(rt.expected_branches)""")
        # the pairs still without a format, so the guide can say which branch and report are left
        cur.execute("""SELECT b.code, rt.name FROM report_types rt JOIN branches b
                         ON rt.expected_branches IS NULL OR b.id = ANY(rt.expected_branches)
                       WHERE jsonb_array_length(rt.fields) > 0
                         AND NOT EXISTS (SELECT 1 FROM mappings m WHERE m.branch_id = b.id AND m.report_type_id = rt.id)
                       ORDER BY rt.name, b.code LIMIT 20""")
        missing = [f"{r['code']} · {r['name']}" for r in cur.fetchall()]
        uses_skus = n("SELECT count(*) AS n FROM report_types WHERE fields @> '[{\"lookup\": \"sku\"}]'::jsonb")
        uses_targets = n("SELECT count(*) AS n FROM kpis WHERE agg = 'achievement'")
        types = n("SELECT count(*) AS n FROM report_types WHERE jsonb_array_length(fields) > 0")
        masters = 0 if not types else (n("SELECT count(*) AS n FROM skus WHERE active") > 0 or not uses_skus) + \
            (n("SELECT count(*) AS n FROM targets") > 0 or not uses_targets)
        steps = [
            ("branches", branches, 1),
            ("report_types", types, 1),
            ("senders", n("SELECT count(*) AS n FROM users WHERE role = 'submitter' AND is_active"), 1),
            ("formats", mapped, max(expected, 1)),
            ("masters", masters, 2),  # product list and targets, when the reports and KPIs use them
            ("first_file", n("SELECT count(*) AS n FROM submissions WHERE processing = 'accepted'"), 1),
            ("approver", n("SELECT count(*) AS n FROM users WHERE role IN ('approver', 'admin') AND is_active"
                           " AND totp_secret IS NOT NULL AND id <> %s", user.id), 1),  # someone other than you
            ("recipients", n("SELECT count(DISTINCT report_type_id) AS n FROM report_recipients"), 1),
            ("schedule", n("SELECT count(*) AS n FROM report_schedules WHERE active"), 1),
        ]
    return [{"key": k, "have": have, "need": need, "done": have >= need, **({"missing": missing} if k == "formats" else {})}
            for k, have, need in steps]


@router.get("/{kind}/template")
def template(kind: Literal["branches", "users"], user: User = Depends(require(*STAFF))):
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    ws = wb.add_worksheet(kind)
    ws.write_row(0, 0, [f["label"] for f in KINDS[kind]["fields"]], wb.add_format({"bold": True}))
    ws.write_row(1, 0, KINDS[kind]["example"])
    if kind == "users":
        ws.write(3, 0, "Roles: " + ", ".join(ROLES) + ". Branch code only for submitter.")
    ws.set_column(0, 2, 22)
    wb.close()
    return Response(buf.getvalue(), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{kind}_template.xlsx"'})


@router.post("/{kind}/import")
def import_file(kind: Literal["branches", "users"], file: UploadFile = File(...),
                      user: User = Depends(require(*STAFF))):
    spec = KINDS[kind]
    if user.role not in spec["roles"]:
        raise HTTPException(403, "Not allowed")
    data = file.file.read(MAX_BYTES + 1)  # plain def: runs in a worker thread, so DB work does not block the event loop
    try:
        _, _, rows = read_sheet(check_file(file.filename or "upload", data), data)
    except (FileRejected, Unreadable) as e:
        raise HTTPException(422, str(e))
    present = {norm_header(h) for h in (rows[0] if rows else [])}
    columns = {f["name"]: f["label"] for f in spec["fields"] if f.get("required") or norm_header(f["label"]) in present}
    if kind == "users":  # the template's note row is not a user
        rows = [r for r in rows if not (r and str(r[0] or "").startswith("Roles:"))]
    records, issues, layout_ok = apply_mapping(rows, 1, columns, spec["fields"], spec["key"])
    if not layout_ok:
        return {"saved": False, "issues": issues}

    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT id, code FROM branches")
        branches = {code_norm(b["code"]): b["id"] for b in cur.fetchall()}
        created, updated, skipped = [], 0, []
        if kind == "branches":
            for row, r in records:
                if r["code"] and len(r["code"].strip()) > 50:
                    issues.append(issue("too_long", row, "code", r["code"]))
        else:
            cur.execute("SELECT lower(email) AS email FROM users WHERE lower(email) = ANY(%s)",
                        ([str(r["email"]).strip().lower() for _, r in records if r["email"]],))
            mine = {r["email"] for r in cur.fetchall()}  # only this company's users are visible here
            for row, r in records:
                r["email"] = str(r["email"] or "").strip().lower()
                r["role"] = str(r["role"] or "").strip().lower().replace(" ", "_")
                if not EMAIL.match(r["email"]):
                    issues.append(issue("bad_email", row, "email", r["email"]))
                if r["role"] not in ROLES:
                    issues.append(issue("bad_role", row, "role", r["role"], roles=", ".join(ROLES)))
                code = code_norm(r["branch_code"] or "")
                if r["role"] == "submitter" and code not in branches:
                    issues.append(issue("unknown_code" if code else "required", row, "branch_code", r["branch_code"],
                                        master="branches"))
                if r["role"] != "submitter" and code:
                    issues.append(issue("branch_not_used", row, "branch_code", r["branch_code"], severity="warn"))
        if any(i["severity"] == "block" for i in issues):
            return {"saved": False, "issues": issues}

        for row, r in records:
            if kind == "branches":
                cur.execute("INSERT INTO branches (tenant_id, code, name) VALUES (%s, %s, %s)"
                            " ON CONFLICT (tenant_id, code) DO UPDATE SET name = EXCLUDED.name RETURNING (xmax = 0) AS new",
                            (user.tenant_id, r["code"].strip(), r["name"].strip()))
                if cur.fetchone()["new"]:
                    created.append({"code": r["code"].strip()})
                else:
                    updated += 1
            else:
                if r["email"] in mine:
                    skipped.append(r["email"])
                    continue
                password = secrets.token_urlsafe(9)
                cur.execute("INSERT INTO users (tenant_id, email, password_hash, role, branch_id, must_change_password)"
                            " VALUES (%s, %s, %s, %s, %s, true) ON CONFLICT (email) DO NOTHING RETURNING id",
                            (user.tenant_id, r["email"], hash_password(password), r["role"],
                             branches[code_norm(r["branch_code"])] if r["role"] == "submitter" else None))
                if not cur.fetchone():  # the address belongs to a user of another company
                    skipped.append(r["email"])
                    continue
                created.append({"email": r["email"], "role": r["role"], "password": password})  # shown once
        audit.record(cur, user.tenant_id, user.id, f"setup.{kind}_imported", None,
                     {"created": [c.get("code") or c["email"] for c in created], "updated": updated,
                      "skipped": skipped, "file": file.filename})
    return {"saved": True, "created": created, "updated": updated, "skipped": skipped, "issues": issues}


# ---------- retention ----------

class RetentionIn(BaseModel):
    retention_days: int = Field(ge=30, le=3650)


@router.get("/retention")
def get_retention(user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT coalesce((SELECT retention_days FROM tenant_settings), 90) AS retention_days")
        days = cur.fetchone()["retention_days"]
        cur.execute("SELECT count(*) AS n FROM submissions WHERE file_purged_at IS NOT NULL")
        return {"retention_days": days, "purged": cur.fetchone()["n"]}


@router.put("/retention")
def set_retention(body: RetentionIn, user: User = Depends(require("admin"))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("INSERT INTO tenant_settings (tenant_id, retention_days) VALUES (%s, %s) ON CONFLICT (tenant_id)"
                    " DO UPDATE SET retention_days = EXCLUDED.retention_days, updated_at = now()",
                    (user.tenant_id, body.retention_days))
        audit.record(cur, user.tenant_id, user.id, "retention.set", None, body.model_dump())
    return body
