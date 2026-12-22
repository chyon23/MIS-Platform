"""MIS Platform API: foundation (auth, MFA, roles, tenant-scoped branches, audit log)."""
import re
from typing import Literal

import psycopg2
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from . import audit
from .db import tx
from .security import (hash_password, make_token, new_totp_secret, read_token, verify_password,
                       verify_totp)

app = FastAPI(title="MIS Platform API")

Role = Literal["admin", "mis_officer", "approver", "submitter", "viewer"]
MFA_ROLES = {"admin", "approver"}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class User(BaseModel):
    id: str
    tenant_id: str
    email: str
    role: Role
    mfa: bool


def current_user(authorization: str = Header(default="")) -> User:
    claims = read_token(authorization.removeprefix("Bearer ").strip())
    if not claims:
        raise HTTPException(401, "Not signed in")
    # Role and active flag come from the database, so changes apply immediately.
    with tx(claims["tid"], claims["sub"]) as cur:
        cur.execute("SELECT email, role FROM users WHERE id = %s AND is_active", (claims["sub"],))
        row = cur.fetchone()
    if not row:
        raise HTTPException(401, "Not signed in")
    return User(id=claims["sub"], tenant_id=claims["tid"], email=row["email"], role=row["role"],
                mfa=claims["mfa"])


def require(*roles: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Not allowed for your role")
        if user.role in MFA_ROLES and not user.mfa:
            raise HTTPException(403, "Two-factor authentication required: set it up at /auth/totp/setup")
        return user
    return check


# ---------- auth ----------

class LoginIn(BaseModel):
    email: str
    password: str
    totp: str | None = None


@app.post("/auth/login")
def login(body: LoginIn):
    # shortcut: no login rate limit yet; add per-IP/per-email throttling before going public
    with tx() as cur:
        cur.execute("SELECT * FROM auth_lookup(%s)", (body.email,))
        row = cur.fetchone()
    ok = verify_password(body.password, row["password_hash"] if row else None)
    if row and ok and row["totp_secret"]:
        if not body.totp:
            raise HTTPException(401, "TOTP code required")
        ok = verify_totp(row["totp_secret"], body.totp)
    if row:
        with tx(row["tenant_id"], row["id"]) as cur:
            audit.record(cur, row["tenant_id"], row["id"], "login.success" if ok else "login.failure")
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
        if not pending or not verify_totp(pending, body.code):
            raise HTTPException(400, "Code does not match")
        cur.execute("UPDATE users SET totp_secret = totp_pending, totp_pending = NULL WHERE id = %s",
                    (user.id,))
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


@app.post("/users", status_code=201)
def create_user(body: UserIn, user: User = Depends(require("admin"))):
    if not EMAIL.match(body.email):
        raise HTTPException(422, "Invalid email")
    try:
        with tx(user.tenant_id, user.id) as cur:
            cur.execute("INSERT INTO users (tenant_id, email, password_hash, role) VALUES (%s, %s, %s, %s)"
                        " RETURNING id", (user.tenant_id, body.email.lower(), hash_password(body.password),
                                          body.role))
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
        cur.execute("SELECT id, code, name FROM branches ORDER BY code")
        return cur.fetchall()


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
