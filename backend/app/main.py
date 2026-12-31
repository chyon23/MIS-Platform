"""MIS Platform API: foundation (auth, MFA, roles, tenant-scoped branches, audit log)."""
import datetime as dt
import json
import os
import secrets

import psycopg2
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from . import (ai_api, audit, business_models, chat, connector, dues, feed, field_ops, insights, kpi_api, layouts, mapping, masters, onboarding, portal, ranking,
               recon_api, report_runs, tenant_data, whatsapp, whatsapp_in)
from .db import DatabaseBusy, tx
from .deps import EMAIL, Role, User, current_user, require
from .files import FileGone, ScannerUnavailable
from .jobs import BD
from .notify import send_email
from .security import hash_password, make_token, new_totp_secret, verify_password, verify_totp

app = FastAPI(title="MIS Platform API")


@app.exception_handler(FileGone)
def file_gone(request: Request, exc: FileGone):
    return JSONResponse({"detail": "This file was deleted under the retention period; its figures are kept."},
                        status_code=410)


@app.exception_handler(DatabaseBusy)
def db_busy(request: Request, exc: DatabaseBusy):
    return JSONResponse({"detail": "The server is busy. Please try again in a minute."}, status_code=503,
                        headers={"Retry-After": "30"})


@app.exception_handler(ScannerUnavailable)
def scanner_down(request: Request, exc: ScannerUnavailable):
    return JSONResponse({"detail": "The virus scanner is not available right now. Please try again in a few minutes."},
                        status_code=503)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Cache-Control", "no-store")  # API data and files are never cached by browsers
    if not request.url.path.startswith(("/docs", "/openapi.json")):
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    return response


app.include_router(portal.router)
app.include_router(mapping.router)
app.include_router(masters.router)
app.include_router(report_runs.router)
app.include_router(recon_api.router)
app.include_router(kpi_api.router)
app.include_router(connector.router)
app.include_router(ai_api.router)
app.include_router(feed.router)
app.include_router(business_models.router)
app.include_router(onboarding.router)
app.include_router(ranking.router)
app.include_router(tenant_data.router)
app.include_router(chat.router)
app.include_router(layouts.router)
app.include_router(dues.router)
app.include_router(insights.router)
app.include_router(field_ops.router)
app.include_router(whatsapp_in.router)

# ---------- auth ----------

class LoginIn(BaseModel):
    email: str
    password: str
    totp: str | None = None


MAX_FAILS_PER_EMAIL, MAX_FAILS_PER_IP, FAIL_WINDOW = 5, 30, "15 minutes"


@app.post("/auth/login")
def login(body: LoginIn, request: Request):
    # Behind a reverse proxy, run uvicorn with --proxy-headers so this is the client's address, not the proxy's.
    ip = request.client.host if request.client else "unknown"
    email = body.email.strip().lower()
    with tx() as cur:
        cur.execute("DELETE FROM login_failures WHERE at < now() - interval '1 day'")
        cur.execute("SELECT count(*) FILTER (WHERE email_norm = %s) AS by_email, count(*) FILTER (WHERE ip = %s) AS by_ip"
                    f" FROM login_failures WHERE at > now() - interval '{FAIL_WINDOW}'", (email, ip))
        fails = cur.fetchone()
        if fails["by_email"] >= MAX_FAILS_PER_EMAIL or fails["by_ip"] >= MAX_FAILS_PER_IP:
            raise HTTPException(429, "Too many failed sign-ins. Try again in 15 minutes.")
        cur.execute("SELECT * FROM auth_lookup(%s)", (email,))
        row = cur.fetchone()
    ok = verify_password(body.password, row["password_hash"] if row else None)
    step = None
    if row and ok and row["totp_secret"]:
        if not body.totp:
            raise HTTPException(401, "TOTP code required")
        step = verify_totp(row["totp_secret"], body.totp, row["totp_last_step"])
        ok = step is not None
    with tx() as cur:
        if ok:
            cur.execute("DELETE FROM login_failures WHERE email_norm = %s", (email,))
        else:
            cur.execute("INSERT INTO login_failures (email_norm, ip) VALUES (%s, %s)", (email, ip[:64]))
    if row:
        with tx(row["tenant_id"], row["id"]) as cur:
            if step:
                cur.execute("UPDATE users SET totp_last_step = %s WHERE id = %s", (step, row["id"]))
            audit.record(cur, row["tenant_id"], row["id"], "login.success" if ok else "login.failure", None,
                         {"ip": ip})
    if not ok:
        raise HTTPException(401, "Wrong email, password or code")
    return {"token": make_token(row["id"], row["tenant_id"], bool(row["totp_secret"])),
            "role": row["role"], "mfa": bool(row["totp_secret"])}


@app.post("/auth/totp/setup")
def totp_setup(user: User = Depends(current_user)):
    secret = new_totp_secret()
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT totp_secret FROM users WHERE id = %s", (user.id,))
        if cur.fetchone()["totp_secret"]:
            raise HTTPException(409, "Two-factor authentication is already on")
        cur.execute("UPDATE users SET totp_pending = %s WHERE id = %s", (secret, user.id))
    return {"secret": secret, "otpauth_uri": f"otpauth://totp/MIS:{user.email}?secret={secret}&issuer=MIS"}


class CodeIn(BaseModel):
    code: str


@app.post("/auth/totp/enable")
def totp_enable(body: CodeIn, user: User = Depends(current_user)):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT totp_pending FROM users WHERE id = %s", (user.id,))
        pending = cur.fetchone()["totp_pending"]
        step = verify_totp(pending, body.code) if pending else None
        if not step:
            raise HTTPException(400, "Code does not match")
        cur.execute("UPDATE users SET totp_secret = totp_pending, totp_pending = NULL, totp_last_step = %s"
                    " WHERE id = %s", (step, user.id))
        audit.record(cur, user.tenant_id, user.id, "mfa.enabled", f"user:{user.id}")
    return {"token": make_token(user.id, user.tenant_id, True)}


@app.get("/me")
def me(user: User = Depends(current_user)):
    return user


class PasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=200)


@app.post("/auth/password")
def change_password(body: PasswordIn, request: Request, user: User = Depends(current_user)):
    if body.new_password == body.current_password:
        raise HTTPException(422, "Choose a new password, not the current one")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT password_hash FROM users WHERE id = %s FOR UPDATE", (user.id,))
        if not verify_password(body.current_password, cur.fetchone()["password_hash"]):
            raise HTTPException(403, "Current password is wrong")
        cur.execute("UPDATE users SET password_hash = %s, must_change_password = false WHERE id = %s",
                    (hash_password(body.new_password), user.id))
        audit.record(cur, user.tenant_id, user.id, "auth.password_changed", f"user:{user.id}",
                     {"was_temporary": user.must_change_password})
    return {"changed": True}


# ---------- users ----------

class UserIn(BaseModel):
    email: str
    password: str = Field(min_length=10)
    role: Role
    branch_id: str | None = None  # required for submitters
    branch_scope: list[str] | None = Field(None, min_length=1, max_length=500)  # viewers only: area managers


def _scope(cur, role: str, scope: list[str] | None) -> list[str] | None:
    """Validated branch ids for a viewer's scope (None = all branches)."""
    if scope is None:
        return None
    if role != "viewer":
        raise HTTPException(422, "Only viewers can be limited to some branches")
    ids = sorted({portal.as_uuid(b, "branch") for b in scope})
    cur.execute("SELECT count(*) AS n FROM branches WHERE id = ANY(%s::uuid[])", (ids,))
    if cur.fetchone()["n"] != len(ids):  # FK-free array: confirm every branch is ours
        raise HTTPException(422, "Unknown branch")
    return ids


@app.post("/users", status_code=201)
def create_user(body: UserIn, user: User = Depends(require("admin"))):
    if not EMAIL.match(body.email):
        raise HTTPException(422, "Invalid email")
    if (body.role == "submitter") != (body.branch_id is not None):
        raise HTTPException(422, "Submitters need a branch_id; other roles must not have one")
    try:
        with tx(user.tenant_id, user.id) as cur:
            if body.branch_id:  # FK checks ignore RLS, so confirm the branch is ours
                cur.execute("SELECT 1 FROM branches WHERE id = %s", (body.branch_id,))
                if not cur.fetchone():
                    raise HTTPException(422, "Unknown branch")
            scope = _scope(cur, body.role, body.branch_scope)
            cur.execute("INSERT INTO users (tenant_id, email, password_hash, role, branch_id, branch_scope,"
                        " must_change_password) VALUES (%s, %s, %s, %s, %s, %s::uuid[], true) RETURNING id",
                        (user.tenant_id, body.email.lower(), hash_password(body.password), body.role,
                         body.branch_id, scope))
            new_id = cur.fetchone()["id"]
            audit.record(cur, user.tenant_id, user.id, "user.created", f"user:{new_id}",
                         {"role": body.role, "branch_scope": scope})
    except psycopg2.errors.UniqueViolation:
        raise HTTPException(409, "Email already in use")
    return {"id": str(new_id)}


@app.get("/users")
def list_users(user: User = Depends(require("admin"))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT u.id, u.email, u.role, u.branch_id, b.code AS branch_code, u.is_active, u.branch_scope,"
                    " (SELECT array_agg(x.code ORDER BY x.code) FROM branches x WHERE x.id = ANY(u.branch_scope))"
                    " AS scope_codes,"
                    " u.totp_secret IS NOT NULL AS mfa, u.whatsapp, u.whatsapp_verified_at IS NOT NULL AS whatsapp_verified,"
                    " CASE WHEN u.whatsapp_verified_at IS NULL AND u.whatsapp_code_at > now() - interval '24 hours'"
                    " AND u.whatsapp_tries < 5 THEN u.whatsapp_code END AS whatsapp_code, u.created_at FROM users u"
                    " LEFT JOIN branches b ON b.id = u.branch_id ORDER BY u.is_active DESC, u.role, u.email")
        return cur.fetchall()


class UserPatch(BaseModel):
    role: Role | None = None
    branch_id: str | None = None
    branch_scope: list[str] | None = Field(None, min_length=1, max_length=500)  # null = all branches
    is_active: bool | None = None
    reset_mfa: bool = False
    new_password: str | None = Field(None, min_length=10)
    whatsapp: str | None = Field(None, max_length=20)  # "" or null removes it


@app.patch("/users/{user_id}")
def update_user(user_id: str, body: UserPatch, user: User = Depends(require("admin"))):
    user_id = portal.as_uuid(user_id, "user")
    changes = body.model_dump(exclude_unset=True, exclude={"new_password"})
    if user_id == user.id and (body.role or body.is_active is not None or body.reset_mfa):
        raise HTTPException(409, "You cannot change your own role, access or two-step sign-in; ask another admin")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT role, branch_id, is_active, branch_scope FROM users WHERE id = %s FOR UPDATE", (user_id,))
        target = cur.fetchone()
        if not target:
            raise HTTPException(404, "Unknown user")
        role = body.role or target["role"]
        branch_id = body.branch_id if "branch_id" in body.model_fields_set else target["branch_id"]
        if role != "submitter":
            branch_id = None
        if role == "submitter" and not branch_id:
            raise HTTPException(422, "Submitters need a branch_id")
        if branch_id:  # FK checks ignore RLS, so confirm the branch is ours
            cur.execute("SELECT 1 FROM branches WHERE id = %s", (portal.as_uuid(str(branch_id), "branch"),))
            if not cur.fetchone():
                raise HTTPException(422, "Unknown branch")
        if "branch_scope" in body.model_fields_set:
            scope = _scope(cur, role, body.branch_scope)
        else:  # a scope only exists on a viewer; changing the role drops it
            scope = [str(x) for x in target["branch_scope"]] if target["branch_scope"] and role == "viewer" else None
        active = target["is_active"] if body.is_active is None else body.is_active
        if target["role"] == "admin" and target["is_active"] and (role != "admin" or not active):
            cur.execute("SELECT count(*) AS n FROM users WHERE role = 'admin' AND is_active")
            if cur.fetchone()["n"] <= 1:
                raise HTTPException(409, "This is the last active admin; make someone else admin first")
        cur.execute("UPDATE users SET role = %s, branch_id = %s, is_active = %s, branch_scope = %s::uuid[] WHERE id = %s",
                    (role, branch_id, active, scope, user_id))
        if body.reset_mfa:  # lost phone: the user sets up two-step sign-in again at next login
            cur.execute("UPDATE users SET totp_secret = NULL, totp_pending = NULL, totp_last_step = 0 WHERE id = %s",
                        (user_id,))
        if "whatsapp" in body.model_fields_set:
            number = (body.whatsapp or "").replace(" ", "").replace("-", "") or None
            if number and not whatsapp.PHONE.match(number):
                raise HTTPException(422, "WhatsApp number must look like +8801712345678")
            if number:
                cur.execute("SELECT 1 FROM whatsapp_lookup(%s) WHERE user_id <> %s", (number, user_id))
                if cur.fetchone() or role != "submitter":
                    raise HTTPException(409, "This number is already used, or the user is not a branch user")
            code = f"{secrets.randbelow(10**6):06d}" if number else None  # its owner sends it back from that WhatsApp
            cur.execute("UPDATE users SET whatsapp = %s, whatsapp_code = %s, whatsapp_code_at = now(), whatsapp_tries = 0,"
                        " whatsapp_verified_at = NULL WHERE id = %s", (number, code, user_id))
            changes["whatsapp_code_issued"] = bool(code)
        if body.new_password:
            cur.execute("UPDATE users SET password_hash = %s, must_change_password = true WHERE id = %s",
                        (hash_password(body.new_password), user_id))
            changes["password_reset"] = True
        audit.record(cur, user.tenant_id, user.id, "user.updated", f"user:{user_id}",
                     {k: (str(v) if k == "branch_id" and v else v) for k, v in changes.items()})
    return {"id": user_id, "role": role, "is_active": active,
            **({"whatsapp_code": code} if "whatsapp" in body.model_fields_set and body.whatsapp else {})}


# ---------- branches ----------

class BranchIn(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)


@app.get("/branches")
def list_branches(user: User = Depends(current_user)):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT id, code, name, intake_token FROM branches"
                    " WHERE %s::uuid IS NULL OR id = %s::uuid ORDER BY code", (user.branch_id, user.branch_id))
        rows = cur.fetchall()
    inbox = os.environ.get("INTAKE_INBOX", "")  # e.g. mis@company.com -> mis+<token>@company.com
    for r in rows:
        if user.role not in ("admin", "mis_officer"):
            r.pop("intake_token")
        elif "@" in inbox:
            local, domain = inbox.split("@", 1)
            r["intake_address"] = f"{local}+{r['intake_token']}@{domain}"
    return rows


@app.post("/branches", status_code=201)
def create_branch(body: BranchIn, user: User = Depends(require("admin", "mis_officer"))):
    try:
        with tx(user.tenant_id, user.id) as cur:
            cur.execute("INSERT INTO branches (tenant_id, code, name) VALUES (%s, %s, %s) RETURNING id",
                        (user.tenant_id, body.code, body.name))
            new_id = cur.fetchone()["id"]
            audit.record(cur, user.tenant_id, user.id, "branch.created", f"branch:{new_id}", body.model_dump())
    except psycopg2.errors.UniqueViolation:
        raise HTTPException(409, "Branch code already exists")
    return {"id": str(new_id)}


class BranchPatch(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@app.patch("/branches/{branch_id}")
def rename_branch(branch_id: str, body: BranchPatch, user: User = Depends(require("admin", "mis_officer"))):
    branch_id = portal.as_uuid(branch_id, "branch")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("UPDATE branches SET name = %s WHERE id = %s RETURNING code", (body.name, branch_id))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Unknown branch")
        audit.record(cur, user.tenant_id, user.id, "branch.renamed", f"branch:{branch_id}", {"name": body.name})
    return {"id": branch_id, "code": row["code"], "name": body.name}


# ---------- email check ----------

@app.post("/admin/test-email")
def test_email(user: User = Depends(require("admin"))):
    """Send a test message to the signed-in admin, to check the SMTP settings."""
    try:
        sent = send_email([user.email], "MIS Platform test email / পরীক্ষামূলক ইমেইল",
                          "If you can read this, MIS Platform can send email (reminders, reports, alerts).\n"
                          "এই ইমেইল পেলে MIS Platform ইমেইল পাঠাতে পারছে।\n")
    except Exception as e:  # report the SMTP error to the admin; it never contains the password
        raise HTTPException(502, f"Email could not be sent: {type(e).__name__}: {str(e)[:200]}")
    with tx(user.tenant_id, user.id) as cur:
        audit.record(cur, user.tenant_id, user.id, "email.test", f"user:{user.id}", {"sent": sent})
    return {"sent": sent, "mode": "smtp" if sent else "dry-run (SMTP_HOST is not set)", "to": user.email}


# ---------- audit ----------

def _audit_rows(cur, action: str | None, actor: str | None, date_from: dt.date | None, date_to: dt.date | None,
                before_id: int | None, limit: int) -> list[dict]:
    where, args = [], []
    if action:
        where.append("a.action LIKE %s")
        args.append(action.replace("%", r"\%").replace("_", r"\_") + "%")
    if actor == "system":
        where.append("a.actor_id IS NULL")
    elif actor:
        where.append("u.email = %s")
        args.append(actor.lower())
    if date_from:
        where.append("a.created_at >= %s")
        args.append(dt.datetime.combine(date_from, dt.time(), BD))
    if date_to:
        where.append("a.created_at < %s")
        args.append(dt.datetime.combine(date_to + dt.timedelta(days=1), dt.time(), BD))
    if before_id:
        where.append("a.id < %s")
        args.append(before_id)
    cur.execute("SELECT a.id, a.created_at, coalesce(u.email, 'system') AS actor, a.action, a.target, a.details"
                " FROM audit_log a LEFT JOIN users u ON u.id = a.actor_id"
                + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY a.id DESC LIMIT %s", (*args, limit))
    return cur.fetchall()


@app.get("/audit")
def list_audit(action: str | None = None, actor: str | None = None, date_from: dt.date | None = None,
               date_to: dt.date | None = None, before_id: int | None = None, limit: int = Query(100, ge=1, le=500),
               user: User = Depends(require("admin"))):
    """Newest first. Page with before_id = the last id shown. action matches a prefix, e.g. 'report.'."""
    with tx(user.tenant_id, user.id) as cur:
        return _audit_rows(cur, action, actor, date_from, date_to, before_id, limit)


@app.get("/audit.csv")
def audit_csv(action: str | None = None, actor: str | None = None, date_from: dt.date | None = None,
              date_to: dt.date | None = None, user: User = Depends(require("admin"))):
    import csv
    import io
    with tx(user.tenant_id, user.id) as cur:
        rows = _audit_rows(cur, action, actor, date_from, date_to, None, 50000)
        audit.record(cur, user.tenant_id, user.id, "audit.exported", None,
                     {"action": action, "actor": actor, "from": str(date_from), "to": str(date_to), "rows": len(rows)})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "time", "actor", "action", "target", "details"])
    for r in rows:
        w.writerow([r["id"], r["created_at"].isoformat(), r["actor"], r["action"], r["target"] or "",
                    json.dumps(r["details"], ensure_ascii=False) if r["details"] else ""])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="audit_log.csv"', "Cache-Control": "no-store"})


@app.get("/audit/verify")
def verify_audit(user: User = Depends(require("admin"))):
    with tx(user.tenant_id, user.id) as cur:
        return audit.verify_chain(cur)
