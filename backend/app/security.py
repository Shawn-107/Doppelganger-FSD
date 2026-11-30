"""Password hashing (PBKDF2, stdlib) and JWT tokens."""
import hashlib
import hmac
import os
import secrets
import time

import jwt

from . import db

ALGO = "HS256"
TOKEN_TTL = 7 * 24 * 3600
ITERATIONS = 200_000


def get_secret() -> str:
    """DOPPEL_SECRET if set. Otherwise a random key, created once and kept beside the database."""
    configured = os.environ.get("DOPPEL_SECRET")
    if configured:
        return configured
    folder = os.path.dirname(os.path.abspath(db.db_path()))
    path = os.path.join(folder, "secret.key")
    os.makedirs(folder, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        key = f.read().strip()
    if not key:
        raise RuntimeError(f"{path} is empty. Delete it or set DOPPEL_SECRET.")
    return key


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"{salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, dk_hex = stored.split("$")
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), ITERATIONS)
    return hmac.compare_digest(dk.hex(), dk_hex)


def create_token(user_id: int) -> str:
    payload = {"sub": str(user_id), "exp": int(time.time()) + TOKEN_TTL}
    return jwt.encode(payload, get_secret(), algorithm=ALGO)


def decode_token(token: str) -> int:
    """Returns the user id or raises ValueError."""
    secret = get_secret()
    try:
        data = jwt.decode(token, secret, algorithms=[ALGO])
        return int(data["sub"])
    except Exception as exc:  # expired, malformed, bad signature
        raise ValueError("invalid token") from exc
