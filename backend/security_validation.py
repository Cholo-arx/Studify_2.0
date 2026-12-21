"""
Studify Backend – Security, Validation, Rate Limiting & Backup Helpers

Provides:
- Pydantic v2 request validation schemas & clean error formatting
- Thread-safe in-memory sliding-window rate limiter (zero extra deps)
- Standard HTTP security headers
- Consistent query pagination helper
- Safe online SQLite backup helper using sqlite3.Connection.backup()
"""

from collections import defaultdict, deque
from datetime import datetime, timezone
import os
import sqlite3
import threading
import time
from typing import Any, Dict, Optional, Tuple, Type

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


# ---------------------------------------------------------------------------
# Pydantic Validation Schemas
# ---------------------------------------------------------------------------
class SignupSchema(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=8, max_length=128)
    program: str = Field(default="BSCpE", max_length=60)
    year: str = Field(default="1st Year", max_length=40)
    school: str = Field(
        default="Polytechnic University of the Philippines", max_length=180
    )

    @field_validator("email")
    @classmethod
    def validate_email_shape(cls, v: str) -> str:
        s = v.strip().lower()
        if "@" not in s or "." not in s.split("@", 1)[-1]:
            raise ValueError("Must be a valid email address.")
        return s

    @field_validator("name", "program", "year", "school")
    @classmethod
    def strip_text(cls, v: str) -> str:
        return v.strip()


class LoginSchema(BaseModel):
    model_config = ConfigDict(extra="ignore")

    email: str = Field(min_length=3, max_length=180)
    password: str = Field(min_length=1, max_length=128)


class CourseCreateSchema(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=120)
    color: str = Field(default="#4b3b9c", max_length=20)
    units: str = Field(default="3 units", max_length=20)
    status: str = Field(default="Not taken", max_length=40)
    isPinned: bool = False
    termId: Optional[int] = None


class TaskCreateSchema(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day: int = Field(ge=1, le=31)
    title: str = Field(min_length=1, max_length=160)
    color: str = Field(default="#4b3b9c", max_length=20)
    meta: str = Field(default="", max_length=160)
    note: str = Field(default="", max_length=1000)


def validate_payload(
    schema: Type[BaseModel], data: Any
) -> Tuple[Optional[BaseModel], Optional[Dict[str, Any]]]:
    """Validate a JSON dictionary against a Pydantic model and return (obj, err_dict)."""
    try:
        return schema.model_validate(data or {}), None
    except ValidationError as exc:
        details = [
            {
                "field": ".".join(str(p) for p in err.get("loc", [])),
                "message": err.get("msg", "Invalid value"),
            }
            for err in exc.errors()
        ]
        return None, {"error": "Validation failed.", "details": details}


# ---------------------------------------------------------------------------
# Sliding-Window Rate Limiter
# ---------------------------------------------------------------------------
class SlidingWindowRateLimiter:
    """Thread-safe in-memory rate limiter keyed by client IP and route bucket."""

    def __init__(self, max_requests: int = 120, window_seconds: int = 60) -> None:
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(1, int(window_seconds))
        self._lock = threading.Lock()
        self._hits: Dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> Tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# Shared rate limiter instances
api_limiter = SlidingWindowRateLimiter(max_requests=180, window_seconds=60)
auth_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)


# ---------------------------------------------------------------------------
# Security Headers & Pagination Helpers
# ---------------------------------------------------------------------------
def apply_security_headers(response):
    """Attach baseline security headers to every HTTP response."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-XSS-Protection", "1; mode=block")
    if os.environ.get("FLASK_ENV") == "production":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


def parse_pagination(
    args: Any, default_limit: int = 25, max_limit: int = 100
) -> Dict[str, int]:
    """Parse `page` and `limit` query params into safe SQL LIMIT/OFFSET values."""
    try:
        page = max(1, int(args.get("page", 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        limit = max(1, min(max_limit, int(args.get("limit", default_limit))))
    except (TypeError, ValueError):
        limit = default_limit
    return {"page": page, "limit": limit, "offset": (page - 1) * limit}


# ---------------------------------------------------------------------------
# SQLite Hot Backup Utility
# ---------------------------------------------------------------------------
def backup_sqlite_db(src_path: str, backup_dir: str) -> str:
    """Create a timestamped hot backup of a live SQLite database."""
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dest_path = os.path.join(backup_dir, f"studify_backup_{stamp}.db")

    src = sqlite3.connect(src_path)
    dest = sqlite3.connect(dest_path)
    try:
        with dest:
            src.backup(dest)
    finally:
        dest.close()
        src.close()
    return dest_path