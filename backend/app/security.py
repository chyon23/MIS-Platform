"""Password hashing (scrypt), signed tokens (HMAC-SHA256) and TOTP (RFC 6238). Standard library only."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import time

_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${key.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        hash_password(password)  # same work as a real check, so unknown emails aren't faster
        return False
    _, salt, key = stored.split("$")
    calc = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **_SCRYPT)
    return hmac.compare_digest(calc, bytes.fromhex(key))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _secret() -> bytes:
    secret = os.environ.get("TOKEN_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("TOKEN_SECRET must be set to at least 32 characters")
    return secret.encode()


def make_token(user_id, tenant_id, mfa: bool) -> str:
    ttl = int(os.environ.get("TOKEN_TTL_MINUTES", "480")) * 60
    body = _b64(json.dumps({"sub": str(user_id), "tid": str(tenant_id), "mfa": mfa,
                            "exp": int(time.time()) + ttl}).encode())
    sig = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(token: str) -> dict | None:
    try:
        body, sig = token.split(".")
        expected = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        claims = json.loads(_unb64(body))
        return claims if claims["exp"] > time.time() else None
    except (ValueError, KeyError):
        return None


AGENT_TOKEN_MINUTES = 30


def _agent_secret() -> bytes:
    # Its own signing key, so an agent token can never pass as a user token or the other way round.
    return hmac.new(_secret(), b"agent-token", hashlib.sha256).digest()


def make_agent_token(key_id) -> str:
    body = _b64(json.dumps({"key": str(key_id), "exp": int(time.time()) + AGENT_TOKEN_MINUTES * 60}).encode())
    return f"{body}.{_b64(hmac.new(_agent_secret(), body.encode(), hashlib.sha256).digest())}"


def read_agent_token(token: str) -> str | None:
    """The API key id inside a valid, unexpired agent token."""
    try:
        body, sig = token.split(".")
        if not hmac.compare_digest(sig, _b64(hmac.new(_agent_secret(), body.encode(), hashlib.sha256).digest())):
            return None
        claims = json.loads(_unb64(body))
        return claims["key"] if claims["exp"] > time.time() else None
    except (ValueError, KeyError):
        return None


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def totp(secret: str, at: float | None = None) -> str:
    counter = int((time.time() if at is None else at) // 30)
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{code:06d}"


def verify_totp(secret: str, code: str, last_step: int = 0) -> int | None:
    """Return the matching time step, or None. Steps at or before last_step are refused, so a code works once."""
    now = time.time()
    for d in (-1, 0, 1):
        step = int((now + d * 30) // 30)
        if step > last_step and hmac.compare_digest(totp(secret, step * 30), code.strip()):
            return step
    return None
