"""
Studify Backend – Tasks & Activity Routes Blueprint

Handles calendar task listing, creation, and completion/detail updates under
/api/tasks, plus activity logging, the 301-day contribution heatmap, and streak
calculations under /api/activity.
"""

from datetime import date
from flask import Blueprint, g, jsonify, request

from backend.activity_engine import summarize_activity
from backend.authentication_utilities import auth_required
from backend.database_connection_schema import get_db

tasks_bp = Blueprint("tasks", __name__, url_prefix="/api/tasks")
activity_bp = Blueprint("activity", __name__, url_prefix="/api/activity")


# ---------------------------------------------------------------------------
# Tasks CRUD (/api/tasks)
# ---------------------------------------------------------------------------
@tasks_bp.get("")
@auth_required
def list_tasks():
    """Return all calendar tasks for the authenticated user sorted by day."""
    rows = (
        get_db()
        .execute(
            "SELECT * FROM tasks WHERE user_id = ? ORDER BY day ASC",
            (g.user["id"],),
        )
        .fetchall()
    )
    return jsonify({"tasks": [dict(r) for r in rows]})


@tasks_bp.post("")
@auth_required
def create_task():
    """Create a new task entry for a specific calendar day."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        day = body.get("day")
        title = (body.get("title") or "").strip()
        if not day or not title:
            return jsonify({"error": "Day and title are required."}), 400

        cur = db.execute(
            """
            INSERT INTO tasks (user_id, day, title, color, meta, note, done)
            VALUES (?, ?, ?, ?, ?, ?, 0)
            """,
            (
                g.user["id"],
                int(day),
                title,
                body.get("color") or "#4b3b9c",
                body.get("meta") or "",
                body.get("note") or "",
            ),
        )
        db.commit()
        return jsonify({"id": cur.lastrowid}), 201
    except Exception as exc:
        db.rollback()
        print("Create task error:", exc)
        return jsonify({"error": "Failed to create task."}), 500


@tasks_bp.patch("/<int:task_id>")
@auth_required
def update_task(task_id: int):
    """Update a task's completion status, title, or note and log completion."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        done = None if "done" not in body else (1 if body["done"] else 0)
        db.execute(
            """
            UPDATE tasks SET
                done = COALESCE(?, done),
                title = COALESCE(?, title),
                note = COALESCE(?, note)
            WHERE id = ? AND user_id = ?
            """,
            (done, body.get("title"), body.get("note"), task_id, g.user["id"]),
        )
        if done == 1:
            db.execute(
                """
                INSERT INTO activity_logs (user_id, action_type, label, xp, activity_date)
                VALUES (?, 'task_done', ?, 10, ?)
                """,
                (
                    g.user["id"],
                    body.get("title") or "Completed task",
                    date.today().isoformat(),
                ),
            )
        db.commit()
        return jsonify({"ok": True})
    except Exception as exc:
        db.rollback()
        print("Update task error:", exc)
        return jsonify({"error": "Failed to update task."}), 500


# ---------------------------------------------------------------------------
# Activity Logs, Heatmap & Streaks (/api/activity)
# ---------------------------------------------------------------------------
@activity_bp.get("")
@auth_required
def get_activity_summary():
    """Return the user's 301-day activity heatmap, total count, and streaks."""
    rows = (
        get_db()
        .execute(
            """
            SELECT id, action_type, label, xp, activity_date
            FROM activity_logs
            WHERE user_id = ?
            ORDER BY activity_date ASC
            """,
            (g.user["id"],),
        )
        .fetchall()
    )
    row_dicts = [dict(r) for r in rows]
    summary = summarize_activity(row_dicts)
    return jsonify({**summary, "logs": row_dicts[-50:]})


@activity_bp.post("")
@auth_required
def log_activity_entry():
    """Record a study activity event and return the updated heatmap summary."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        action_type = (body.get("actionType") or "study").strip()
        label = (body.get("label") or "").strip()
        xp = max(0, int(body.get("xp") or 0))
        activity_date = (body.get("date") or date.today().isoformat()).strip()[:10]

        cur = db.execute(
            """
            INSERT INTO activity_logs (user_id, action_type, label, xp, activity_date)
            VALUES (?, ?, ?, ?, ?)
            """,
            (g.user["id"], action_type, label, xp, activity_date),
        )
        db.commit()

        rows = db.execute(
            "SELECT activity_date FROM activity_logs WHERE user_id = ?",
            (g.user["id"],),
        ).fetchall()
        summary = summarize_activity([dict(r) for r in rows])
        return jsonify({"id": cur.lastrowid, **summary}), 201
    except Exception as exc:
        db.rollback()
        print("Log activity error:", exc)
        return jsonify({"error": "Failed to log activity."}), 500