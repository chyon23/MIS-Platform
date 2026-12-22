"""Request authentication and role checks shared by all routers."""
import re
from typing import Literal

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel

from .db import tx
from .security import read_token

Role = Literal["admin", "mis_officer", "approver", "submitter", "viewer"]
MFA_ROLES = {"admin", "approver"}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class User(BaseModel):
    id: str
    tenant_id: str
    email: str
    role: Role
    branch_id: str | None = None
    mfa: bool


def current_user(authorization: str = Header(default="")) -> User:
    claims = read_token(authorization.removeprefix("Bearer ").strip())
    if not claims:
        raise HTTPException(401, "Not signed in")
    # Role and active flag come from the database, so changes apply immediately.
    with tx(claims["tid"], claims["sub"]) as cur:
        cur.execute("SELECT email, role, branch_id FROM users WHERE id = %s AND is_active", (claims["sub"],))
        row = cur.fetchone()
    if not row:
        raise HTTPException(401, "Not signed in")
    return User(id=claims["sub"], tenant_id=claims["tid"], email=row["email"], role=row["role"],
                branch_id=str(row["branch_id"]) if row["branch_id"] else None, mfa=claims["mfa"])


def require(*roles: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Not allowed for your role")
        if user.role in MFA_ROLES and not user.mfa:
            raise HTTPException(403, "Two-factor authentication required: set it up at /auth/totp/setup")
        return user
    return check
