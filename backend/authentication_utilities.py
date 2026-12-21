"""
Studify Backend – Authentication & Security Utilities

Provides salted scrypt password hashing, constant-time password verification,
cryptographically secure session tokens, and the auth_required route decorator.
"""

import hashlib
import hmac
import secrets
from functools import wraps
from flask import g, jsonify, request

from backend.database_connection_schema import get_db


def hash_password(password: str) -> str:
    """Hash a plaintext password using scrypt with a random 16-byte salt."""
    salt = secrets.token_hex(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=bytes.fromhex(salt),
        n=16384,
        r=8,
        p=1,
        dklen=64,
    ).hex()
    return f"{salt}:{derived}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored 'salt:hash' string."""
    try:
        salt, key = str(stored_hash).split(":", 1)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt),
            n=16384,
            r=8,
            p=1,
            dklen=64,
        )
        return hmac.compare_digest(bytes.fromhex(key), derived)
    except Exception:
        return False


def create_token() -> str:
    """Generate a random 256-bit hexadecimal session token."""
    return secrets.token_hex(32)


def auth_required(fn):
    """Protect a route by validating its Bearer token against the sessions table."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        token = header[7:].strip() if header.startswith("Bearer ") else ""
        if not token:
            return jsonify({"error": "Missing authentication token."}), 401

        row = (
            get_db()
            .execute(
                """
                SELECT u.id, u.name, u.email, u.studno, u.school, u.program, u.year, u.xp, u.level
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token = ?
                """,
                (token,),
            )
            .fetchone()
        )
        if row is None:
            return jsonify({"error": "Invalid or expired session token."}), 401

        g.user = dict(row)
        g.token = token
        return fn(*args, **kwargs)

    return wrapper