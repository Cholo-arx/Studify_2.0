"""
Studify Backend – Authentication Routes Blueprint

Handles account registration, login verification, session token creation,
and logout cleanup under /api/auth.
"""

import json
import sqlite3
from flask import Blueprint, g, jsonify, request

from backend.authentication_utilities import auth_required, create_token, hash_password, verify_password
from backend.backend_configuration_defaults import get_default_state_for_user
from backend.database_connection_schema import get_db

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.post("/signup")
def signup():
    """Register a new user, initialize empty state, and return a session token."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        name = (body.get("name") or "").strip()
        email = (body.get("email") or "").lower().strip()
        password = str(body.get("password") or "")
        program = (body.get("program") or "BSCpE").strip()
        year = (body.get("year") or "1st Year").strip()
        school = (body.get("school") or "Polytechnic University of the Philippines").strip()

        if not name or not email or not password:
            return jsonify({"error": "Name, email, and password are required."}), 400
        if len(password) < 8:
            return jsonify({"error": "Password must be at least 8 characters."}), 400

        existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            return jsonify({"error": "An account with this email already exists."}), 409

        pw_hash = hash_password(password)
        cur = db.execute(
            """
            INSERT INTO users (name, email, program, year, school, password_hash)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (name, email, program, year, school, pw_hash),
        )
        user_id = cur.lastrowid
        user = dict(
            db.execute(
                """
                SELECT id, name, email, studno, school, program, year, xp, level
                FROM users WHERE id = ?
                """,
                (user_id,),
            ).fetchone()
        )

        default_state = get_default_state_for_user(user)
        db.execute(
            "INSERT INTO user_state (user_id, state_json) VALUES (?, ?)",
            (user_id, json.dumps(default_state)),
        )

        token = create_token()
        db.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, user_id))
        db.commit()

        return jsonify({"token": token, "user": user, "state": default_state}), 201
    except sqlite3.IntegrityError:
        db.rollback()
        return jsonify({"error": "An account with this email already exists."}), 409
    except Exception as exc:
        db.rollback()
        print("Signup error:", exc)
        return jsonify({"error": "Internal server error during signup."}), 500


@auth_bp.post("/login")
def login():
    """Authenticate an existing user and return a new session token and state."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        email = (body.get("email") or "").lower().strip()
        password = str(body.get("password") or "")
        if not email or not password:
            return jsonify({"error": "Email and password are required."}), 400

        user_row = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user_row is None or not verify_password(password, user_row["password_hash"]):
            return jsonify({"error": "Invalid email or password."}), 401

        token = create_token()
        db.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, user_row["id"]))
        db.commit()

        state_row = db.execute(
            "SELECT state_json FROM user_state WHERE user_id = ?",
            (user_row["id"],),
        ).fetchone()

        user = {
            "id": user_row["id"],
            "name": user_row["name"],
            "email": user_row["email"],
            "studno": user_row["studno"],
            "school": user_row["school"],
            "program": user_row["program"],
            "year": user_row["year"],
            "xp": user_row["xp"],
            "level": user_row["level"],
        }
        state = (
            json.loads(state_row["state_json"])
            if state_row
            else get_default_state_for_user(user)
        )
        return jsonify({"token": token, "user": user, "state": state})
    except Exception as exc:
        db.rollback()
        print("Login error:", exc)
        return jsonify({"error": "Internal server error during login."}), 500


@auth_bp.post("/logout")
@auth_required
def logout():
    """Invalidate the caller's active session token."""
    db = get_db()
    try:
        db.execute("DELETE FROM sessions WHERE token = ?", (g.token,))
        db.commit()
        return jsonify({"ok": True})
    except Exception as exc:
        db.rollback()
        print("Logout error:", exc)
        return jsonify({"error": "Failed to log out."}), 500