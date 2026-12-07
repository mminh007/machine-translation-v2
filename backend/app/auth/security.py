"""Password hashing (scrypt) and JWT token creation/verification."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
import uuid

import jwt


@dataclass(frozen=True)
class TokenPayload:
    user_id: uuid.UUID
    email: str
    jti: str
    exp: int


def hash_password(password: str) -> str:
    """Hash a plaintext password using stdlib scrypt with a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${base64.b64encode(salt).decode('ascii')}${base64.b64encode(derived).decode('ascii')}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored scrypt hash in constant time."""
    try:
        scheme, n_s, r_s, p_s, salt_b64, dk_b64 = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(dk_b64.encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_access_token(
    *,
    user_id: uuid.UUID,
    email: str,
    secret_key: str,
    algorithm: str = "HS256",
    expire_minutes: int = 1440,
    jti: str | None = None,
) -> tuple[str, str, int]:
    """Create a signed JWT and return (token, jti, exp_epoch)."""
    token_jti = jti or uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    exp_dt = now + timedelta(minutes=expire_minutes)
    exp_epoch = int(exp_dt.timestamp())
    payload = {
        "sub": str(user_id),
        "email": email,
        "jti": token_jti,
        "iat": int(now.timestamp()),
        "exp": exp_epoch,
    }
    token = jwt.encode(payload, secret_key, algorithm=algorithm)
    return token, token_jti, exp_epoch


def decode_access_token(token: str, *, secret_key: str, algorithm: str = "HS256") -> TokenPayload:
    """Decode and validate a JWT access token."""
    raw = jwt.decode(token, secret_key, algorithms=[algorithm])
    return TokenPayload(
        user_id=uuid.UUID(raw["sub"]),
        email=str(raw["email"]),
        jti=str(raw["jti"]),
        exp=int(raw["exp"]),
    )
