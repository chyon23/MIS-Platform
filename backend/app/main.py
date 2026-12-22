"""MIS Platform API: foundation (auth, MFA, roles, tenant-scoped branches, audit log)."""
import psycopg2
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import audit, mapping, masters, portal, report_runs
from .db import tx
from .deps import EMAIL, Role, User, current_user, require
from .files import ScannerUnavailable
from .security import hash_password, make_token, new_totp_secret, verify_password, verify_totp

app = FastAPI(title="MIS Platform API")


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


# ---------- users ----------

class UserIn(BaseModel):
    email: str
    password: str = Field(min_length=10)
    role: Role
    branch_id: str | None = None  # required for submitters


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
            cur.execute("INSERT INTO users (tenant_id, email, password_hash, role, branch_id)"
                        " VALUES (%s, %s, %s, %s, %s) RETURNING id",
                        (user.tenant_id, body.email.lower(), hash_password(body.password), body.role,
                         body.branch_id))
            new_id = cur.fetchone()["id"]
            audit.record(cur, user.tenant_id, user.id, "user.created", f"user:{new_id}", {"role": body.role})
    except psycopg2.errors.UniqueViolation:
        raise HTTPException(409, "Email already in use")
    return {"id": str(new_id)}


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
    if user.role not in ("admin", "mis_officer"):
        for r in rows:
            r.pop("intake_token")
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


# ---------- audit ----------

@app.get("/audit")
def list_audit(user: User = Depends(require("admin"))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT id, actor_id, action, target, details, created_at FROM audit_log"
                    " ORDER BY id DESC LIMIT 200")
        return cur.fetchall()


@app.get("/audit/verify")
def verify_audit(user: User = Depends(require("admin"))):
    with tx(user.tenant_id, user.id) as cur:
        return audit.verify_chain(cur)
