"""
Unit & integration tests for Studify's Phase 8 security and launch layer.

Run with:
    pytest
"""

import sqlite3
from backend.security_validation import (
    CourseCreateSchema,
    SignupSchema,
    SlidingWindowRateLimiter,
    TaskCreateSchema,
    backup_sqlite_db,
    parse_pagination,
    validate_payload,
)


def test_signup_schema_valid_and_invalid():
    ok, err = validate_payload(
        SignupSchema,
        {"name": "Matthew", "email": "TEST@School.EDU", "password": "strongpassword123"},
    )
    assert err is None
    assert ok.email == "test@school.edu"

    bad, err = validate_payload(
        SignupSchema,
        {"name": "", "email": "not-an-email", "password": "short"},
    )
    assert bad is None
    assert err["error"] == "Validation failed."
    assert len(err["details"]) == 3


def test_course_and_task_schemas():
    c, err = validate_payload(CourseCreateSchema, {"name": "Linear Algebra"})
    assert err is None
    assert c.units == "3 units"

    t, err = validate_payload(TaskCreateSchema, {"day": 40, "title": "Bad Day"})
    assert t is None
    assert err is not None


def test_rate_limiter_enforces_limit():
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    assert limiter.allow("ip1")[0] is True
    assert limiter.allow("ip1")[0] is True
    allowed, retry = limiter.allow("ip1")
    assert allowed is False
    assert retry >= 1
    assert limiter.allow("ip2")[0] is True


def test_parse_pagination_clamps_bounds():
    assert parse_pagination({"page": "2", "limit": "10"}) == {
        "page": 2,
        "limit": 10,
        "offset": 10,
    }
    assert parse_pagination({"page": "-5", "limit": "9999"}) == {
        "page": 1,
        "limit": 100,
        "offset": 0,
    }


def test_backup_sqlite_db(tmp_path):
    src = tmp_path / "source.db"
    conn = sqlite3.connect(src)
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)")
    conn.execute("INSERT INTO notes (body) VALUES ('hello backup')")
    conn.commit()
    conn.close()

    backup_dir = tmp_path / "backups"
    dest = backup_sqlite_db(str(src), str(backup_dir))

    check = sqlite3.connect(dest)
    rows = check.execute("SELECT body FROM notes").fetchall()
    check.close()
    assert rows == [("hello backup",)]