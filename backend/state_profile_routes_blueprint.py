"""
Studify Backend – State Sync & Profile Routes Blueprint

Handles full workspace state synchronization (/api/state) used by studify.html
and profile metadata read/update endpoints (/api/profile).
"""

import json
from datetime import datetime, timezone
from flask import Blueprint, g, jsonify, request

from backend.authentication_utilities import auth_required
from backend.backend_configuration_defaults import get_default_state_for_user
from backend.database_connection_schema import get_db

state_bp = Blueprint("state", __name__, url_prefix="/api")


@state_bp.get("/state")
@auth_required
def get_state():
    """Fetch the authenticated user's persisted JSON state snapshot."""
    row = (
        get_db()
        .execute(
            "SELECT state_json, updated_at FROM user_state WHERE user_id = ?",
            (g.user["id"],),
        )
        .fetchone()
    )
    if row is None:
        return jsonify(
            {
                "state": get_default_state_for_user(g.user),
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }
        )
    return jsonify({"state": json.loads(row["state_json"]), "updatedAt": row["updated_at"]})


@state_bp.put("/state")
@auth_required
def put_state():
    """Persist the authenticated user's full workspace state and sync profile fields."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        new_state = body.get("state")
        if not isinstance(new_state, dict):
            return jsonify({"error": "Invalid state payload."}), 400

        db.execute(
            """
            INSERT INTO user_state (user_id, state_json, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(user_id) DO UPDATE SET
                state_json = excluded.state_json,
                updated_at = datetime('now')
            """,
            (g.user["id"], json.dumps(new_state)),
        )

        profile = new_state.get("profile")
        if isinstance(profile, dict):
            db.execute(
                """
                UPDATE users
                SET name = ?, studno = ?, school = ?, program = ?, year = ?, xp = ?, level = ?
                WHERE id = ?
                """,
                (
                    profile.get("name") or g.user["name"],
                    profile.get("studno") or "",
                    profile.get("school") or g.user["school"],
                    profile.get("program") or g.user["program"],
                    profile.get("year") or g.user["year"],
                    int(profile.get("xp") or 0),
                    int(profile.get("level") or 1),
                    g.user["id"],
                ),
            )
        db.commit()
        return jsonify({"ok": True, "updatedAt": datetime.now(timezone.utc).isoformat()})
    except Exception as exc:
        db.rollback()
        print("State save error:", exc)
        return jsonify({"error": "Failed to save state."}), 500


@state_bp.get("/profile")
@auth_required
def get_profile():
    """Return the authenticated user's profile record."""
    return jsonify({"user": g.user})


@state_bp.patch("/profile")
@auth_required
def update_profile():
    """Partially update profile metadata fields for the current user."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        db.execute(
            """
            UPDATE users SET
                name = COALESCE(?, name),
                studno = COALESCE(?, studno),
                school = COALESCE(?, school),
                program = COALESCE(?, program),
                year = COALESCE(?, year)
            WHERE id = ?
            """,
            (
                body.get("name"),
                body.get("studno"),
                body.get("school"),
                body.get("program"),
                body.get("year"),
                g.user["id"],
            ),
        )
        db.commit()
        updated = dict(
            db.execute(
                """
                SELECT id, name, email, studno, school, program, year, xp, level
                FROM users WHERE id = ?
                """,
                (g.user["id"],),
            ).fetchone()
        )
        return jsonify({"user": updated})
    except Exception as exc:
        db.rollback()
        print("Profile update error:", exc)
        return jsonify({"error": "Failed to update profile."}), 500