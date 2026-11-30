"""Password hashing (PBKDF2, stdlib) and JWT tokens."""
import hashlib
import hmac
import os
import time

import jwt

SECRET = os.environ.get("DOPPEL_SECRET", "dev-secret-change-me")
ALGO = "HS256"
TOKEN_TTL = 7 * 24 * 3600
ITERATIONS = 200_000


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
    return jwt.encode(payload, SECRET, algorithm=ALGO)


def decode_token(token: str) -> int:
    """Returns the user id or raises ValueError."""
    try:
        data = jwt.decode(token, SECRET, algorithms=[ALGO])
        return int(data["sub"])
    except Exception as exc:  # expired, malformed, bad signature
        raise ValueError("invalid token") from exc
