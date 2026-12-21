"""
Studify Backend – Chats & Group Chats Routes Blueprint

Handles direct message threads, group chats, and appending messages under /api/chats.
"""

import json
from flask import Blueprint, g, jsonify, request

from backend.authentication_utilities import auth_required
from backend.database_connection_schema import get_db

chats_bp = Blueprint("chats", __name__, url_prefix="/api/chats")


@chats_bp.get("")
@auth_required
def list_chats():
    """Return all direct and group chat threads for the authenticated user."""
    rows = (
        get_db()
        .execute("SELECT * FROM chats WHERE user_id = ?", (g.user["id"],))
        .fetchall()
    )
    chats = []
    for row in rows:
        item = dict(row)
        item["members"] = json.loads(item.get("members_json") or "[]")
        item["messages"] = json.loads(item.get("messages_json") or "[]")
        chats.append(item)
    return jsonify({"chats": chats})


@chats_bp.post("")
@auth_required
def create_chat():
    """Create a new direct message or group chat thread."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        name = (body.get("name") or "").strip()
        if not name:
            return jsonify({"error": "Chat name is required."}), 400

        is_group = 1 if body.get("isGroup") else 0
        cur = db.execute(
            """
            INSERT INTO chats (user_id, name, is_group, av, theme, members_json, messages_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                g.user["id"],
                name,
                is_group,
                "👥" if is_group else "🙂",
                body.get("theme") or "#4b3b9c",
                json.dumps(body.get("members") or ["You"]),
                json.dumps([["t", "Chat created! Say hi 👋"]]),
            ),
        )
        db.commit()
        return jsonify({"id": cur.lastrowid}), 201
    except Exception as exc:
        db.rollback()
        print("Create chat error:", exc)
        return jsonify({"error": "Failed to create chat."}), 500


@chats_bp.post("/<int:chat_id>/messages")
@auth_required
def add_chat_message(chat_id: int):
    """Append a message to an existing chat thread."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        text = (body.get("text") or "").strip()
        if not text:
            return jsonify({"error": "Message text is required."}), 400

        row = db.execute(
            "SELECT messages_json FROM chats WHERE id = ? AND user_id = ?",
            (chat_id, g.user["id"]),
        ).fetchone()
        if row is None:
            return jsonify({"error": "Chat not found."}), 404

        msgs = json.loads(row["messages_json"] or "[]")
        msgs.append([body.get("sender") or "me", text])
        db.execute(
            "UPDATE chats SET messages_json = ? WHERE id = ? AND user_id = ?",
            (json.dumps(msgs), chat_id, g.user["id"]),
        )
        db.commit()
        return jsonify({"messages": msgs}), 201
    except Exception as exc:
        db.rollback()
        print("Add chat message error:", exc)
        return jsonify({"error": "Failed to send message."}), 500