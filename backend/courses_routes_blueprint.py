"""
Studify Backend – Courses Routes Blueprint

Provides CRUD endpoints for user courses and their grading setups under /api/courses.
"""

import json
from flask import Blueprint, g, jsonify, request

from backend.authentication_utilities import auth_required
from backend.database_connection_schema import get_db
from backend.grade_engine import compute_course_grade, compute_gwa

courses_bp = Blueprint("courses", __name__, url_prefix="/api/courses")
terms_bp = Blueprint("terms", __name__, url_prefix="/api/terms")


# ---------------------------------------------------------------------------
# Terms CRUD (/api/terms)
# ---------------------------------------------------------------------------
@terms_bp.get("")
@auth_required
def list_terms():
    """List all academic terms belonging to the authenticated user."""
    rows = (
        get_db()
        .execute(
            "SELECT * FROM terms WHERE user_id = ? ORDER BY is_active DESC, id DESC",
            (g.user["id"],),
        )
        .fetchall()
    )
    return jsonify({"terms": [dict(r) for r in rows]})


@terms_bp.post("")
@auth_required
def create_term():
    """Create a new academic term (optionally marking it as active)."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        name = (body.get("name") or "").strip()
        if not name:
            return jsonify({"error": "Term name is required."}), 400

        is_active = 1 if body.get("isActive") else 0
        if is_active:
            db.execute("UPDATE terms SET is_active = 0 WHERE user_id = ?", (g.user["id"],))

        cur = db.execute(
            """
            INSERT INTO terms (user_id, name, school_year, is_active)
            VALUES (?, ?, ?, ?)
            """,
            (
                g.user["id"],
                name,
                (body.get("schoolYear") or "2026-2027").strip(),
                is_active,
            ),
        )
        db.commit()
        return jsonify({"id": cur.lastrowid}), 201
    except Exception as exc:
        db.rollback()
        print("Create term error:", exc)
        return jsonify({"error": "Failed to create term."}), 500


@terms_bp.patch("/<int:term_id>")
@auth_required
def update_term(term_id: int):
    """Update a term's name, school year, or active flag."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        is_active = None
        if "isActive" in body:
            is_active = 1 if body["isActive"] else 0
            if is_active:
                db.execute("UPDATE terms SET is_active = 0 WHERE user_id = ?", (g.user["id"],))

        db.execute(
            """
            UPDATE terms SET
                name = COALESCE(?, name),
                school_year = COALESCE(?, school_year),
                is_active = COALESCE(?, is_active)
            WHERE id = ? AND user_id = ?
            """,
            (body.get("name"), body.get("schoolYear"), is_active, term_id, g.user["id"]),
        )
        db.commit()
        return jsonify({"ok": True})
    except Exception as exc:
        db.rollback()
        print("Update term error:", exc)
        return jsonify({"error": "Failed to update term."}), 500


@terms_bp.delete("/<int:term_id>")
@auth_required
def delete_term(term_id: int):
    """Delete a term owned by the authenticated user."""
    db = get_db()
    try:
        db.execute(
            "DELETE FROM terms WHERE id = ? AND user_id = ?",
            (term_id, g.user["id"]),
        )
        db.commit()
        return jsonify({"ok": True})
    except Exception as exc:
        db.rollback()
        print("Delete term error:", exc)
        return jsonify({"error": "Failed to delete term."}), 500


# ---------------------------------------------------------------------------
# Courses CRUD (/api/courses)
# ---------------------------------------------------------------------------
@courses_bp.get("")
@auth_required
def list_courses():
    """List all courses belonging to the authenticated user (pinned first)."""
    term_id = request.args.get("termId")
    if term_id:
        rows = (
            get_db()
            .execute(
                """
                SELECT * FROM courses
                WHERE user_id = ? AND term_id = ?
                ORDER BY is_pinned DESC, id ASC
                """,
                (g.user["id"], int(term_id)),
            )
            .fetchall()
        )
    else:
        rows = (
            get_db()
            .execute(
                """
                SELECT * FROM courses
                WHERE user_id = ?
                ORDER BY is_pinned DESC, id ASC
                """,
                (g.user["id"],),
            )
            .fetchall()
        )
    courses = []
    for row in rows:
        item = dict(row)
        item["isPinned"] = bool(item.get("is_pinned"))
        item["comps"] = json.loads(item.get("comps_json") or "[]")
        item["logs"] = json.loads(item.get("logs_json") or "[]")
        courses.append(item)
    return jsonify({"courses": courses})


@courses_bp.post("")
@auth_required
def create_course():
    """Create a new course with default or provided grading components."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        name = (body.get("name") or "").strip()
        if not name:
            return jsonify({"error": "Course name is required."}), 400

        default_comps = body.get("comps") or [
            {"n": "Quizzes", "w": 20, "m": "avg"},
            {"n": "Exams", "w": 40, "m": "total"},
            {"n": "Class Standing", "w": 20, "m": "avg"},
            {"n": "Project", "w": 20, "m": "total"},
        ]
        cur = db.execute(
            """
            INSERT INTO courses (
                user_id, term_id, name, color, units, status, is_pinned, comps_json, logs_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                g.user["id"],
                body.get("termId"),
                name,
                body.get("color") or "#4b3b9c",
                body.get("units") or "3 units",
                body.get("status") or "Not taken",
                1 if body.get("isPinned") else 0,
                json.dumps(default_comps),
                json.dumps(body.get("logs") or []),
            ),
        )
        db.commit()
        return jsonify({"id": cur.lastrowid}), 201
    except Exception as exc:
        db.rollback()
        print("Create course error:", exc)
        return jsonify({"error": "Failed to create course."}), 500


@courses_bp.patch("/<int:course_id>")
@auth_required
def update_course(course_id: int):
    """Partially update a course's metadata, pin status, grading setup, or logs."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        is_pinned = None if "isPinned" not in body else (1 if body["isPinned"] else 0)
        comps_json = None if "comps" not in body else json.dumps(body["comps"])
        logs_json = None if "logs" not in body else json.dumps(body["logs"])

        db.execute(
            """
            UPDATE courses SET
                term_id = COALESCE(?, term_id),
                name = COALESCE(?, name),
                color = COALESCE(?, color),
                units = COALESCE(?, units),
                status = COALESCE(?, status),
                grade = COALESCE(?, grade),
                is_pinned = COALESCE(?, is_pinned),
                scale = COALESCE(?, scale),
                pass_mark = COALESCE(?, pass_mark),
                at_risk_margin = COALESCE(?, at_risk_margin),
                target_grade = COALESCE(?, target_grade),
                comps_json = COALESCE(?, comps_json),
                logs_json = COALESCE(?, logs_json)
            WHERE id = ? AND user_id = ?
            """,
            (
                body.get("termId"),
                body.get("name"),
                body.get("color"),
                body.get("units"),
                body.get("status"),
                body.get("grade"),
                is_pinned,
                body.get("scale"),
                body.get("passMark"),
                body.get("atRiskMargin"),
                body.get("targetGrade"),
                comps_json,
                logs_json,
                course_id,
                g.user["id"],
            ),
        )
        db.commit()
        return jsonify({"ok": True})
    except Exception as exc:
        db.rollback()
        print("Update course error:", exc)
        return jsonify({"error": "Failed to update course."}), 500


@courses_bp.patch("/<int:course_id>/pin")
@auth_required
def toggle_course_pin(course_id: int):
    """Toggle or explicitly set the pin/star status on a course."""
    db = get_db()
    try:
        row = db.execute(
            "SELECT is_pinned FROM courses WHERE id = ? AND user_id = ?",
            (course_id, g.user["id"]),
        ).fetchone()
        if row is None:
            return jsonify({"error": "Course not found."}), 404

        body = request.get_json(silent=True) or {}
        new_pin = (
            (1 if body["isPinned"] else 0)
            if "isPinned" in body
            else (0 if row["is_pinned"] else 1)
        )
        db.execute(
            "UPDATE courses SET is_pinned = ? WHERE id = ? AND user_id = ?",
            (new_pin, course_id, g.user["id"]),
        )
        db.commit()
        return jsonify({"id": course_id, "isPinned": bool(new_pin)})
    except Exception as exc:
        db.rollback()
        print("Toggle course pin error:", exc)
        return jsonify({"error": "Failed to toggle pin."}), 500


@courses_bp.delete("/<int:course_id>")
@auth_required
def delete_course(course_id: int):
    """Delete a course owned by the authenticated user."""
    db = get_db()
    try:
        db.execute(
            "DELETE FROM courses WHERE id = ? AND user_id = ?",
            (course_id, g.user["id"]),
        )
        db.commit()
        return jsonify({"ok": True})
    except Exception as exc:
        db.rollback()
        print("Delete course error:", exc)
        return jsonify({"error": "Failed to delete course."}), 500


@courses_bp.get("/gwa")
@auth_required
def get_courses_gwa():
    """Calculate and return the unit-weighted GWA for the user's graded courses."""
    rows = (
        get_db()
        .execute("SELECT units, grade FROM courses WHERE user_id = ?", (g.user["id"],))
        .fetchall()
    )
    return jsonify(compute_gwa([dict(r) for r in rows]))


@courses_bp.post("/<int:course_id>/compute")
@auth_required
def compute_and_finalize_course(course_id: int):
    """Compute (or recompute) a course's final grade and save it to the database."""
    db = get_db()
    try:
        row = db.execute(
            "SELECT * FROM courses WHERE id = ? AND user_id = ?",
            (course_id, g.user["id"]),
        ).fetchone()
        if row is None:
            return jsonify({"error": "Course not found."}), 404

        comps = json.loads(row["comps_json"] or "[]")
        logs = json.loads(row["logs_json"] or "[]")
        result = compute_course_grade(
            comps=comps,
            logs=logs,
            scale=row["scale"] or "1.0-5.0",
            pass_mark=float(row["pass_mark"] or 75.0),
            at_risk_margin=float(row["at_risk_margin"] or 5.0),
            target_grade=float(row["target_grade"] or 2.0),
        )
        db.execute(
            "UPDATE courses SET status = ?, grade = ? WHERE id = ? AND user_id = ?",
            (result["status"], result["grade"], course_id, g.user["id"]),
        )
        db.commit()
        return jsonify({"id": course_id, "computed": True, **result})
    except Exception as exc:
        db.rollback()
        print("Compute course error:", exc)
        return jsonify({"error": "Failed to compute course grade."}), 500


@courses_bp.post("/<int:course_id>/reopen")
@auth_required
def reopen_course(course_id: int):
    """Reopen a computed course, clearing its finalized grade badge."""
    db = get_db()
    try:
        db.execute(
            "UPDATE courses SET status = 'Not taken', grade = '' WHERE id = ? AND user_id = ?",
            (course_id, g.user["id"]),
        )
        db.commit()
        return jsonify({"id": course_id, "computed": False, "status": "Not taken", "grade": ""})
    except Exception as exc:
        db.rollback()
        print("Reopen course error:", exc)
        return jsonify({"error": "Failed to reopen course."}), 500