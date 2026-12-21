"""
Studify Backend – Multiplayer, Friend Requests & Conversations Blueprint

Exposes REST endpoints under /api/social for:
- Friend requests (send, list, accept/decline, friends list)
- Normalized Conversations / ConversationMembers / Messages CRUD
- In-memory Multiplayer Rooms & Live Now strip
Plus optional Flask-SocketIO real-time event handlers via register_socket_events().
"""

from flask import Blueprint, g, jsonify, request

from backend.authentication_utilities import auth_required
from backend.database_connection_schema import get_db
from backend.multiplayer_engine import room_manager

social_bp = Blueprint("social", __name__, url_prefix="/api/social")


def _is_member(db, conversation_id: int, user_id: int) -> bool:
    row = db.execute(
        "SELECT 1 FROM conversation_members WHERE conversation_id = ? AND user_id = ?",
        (conversation_id, user_id),
    ).fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# Friend Requests (/api/social/friends)
# ---------------------------------------------------------------------------
@social_bp.get("/friends")
@auth_required
def list_friends():
    """Return accepted friends for the authenticated user."""
    rows = (
        get_db()
        .execute(
            """
            SELECT u.id, u.name, u.email, u.program, u.year, u.xp, u.level
            FROM friend_requests fr
            JOIN users u ON u.id = CASE
                WHEN fr.sender_id = ? THEN fr.receiver_id
                ELSE fr.sender_id
            END
            WHERE fr.status = 'accepted' AND (fr.sender_id = ? OR fr.receiver_id = ?)
            ORDER BY u.name ASC
            """,
            (g.user["id"], g.user["id"], g.user["id"]),
        )
        .fetchall()
    )
    return jsonify({"friends": [dict(r) for r in rows]})


@social_bp.get("/friends/requests")
@auth_required
def list_friend_requests():
    """Return incoming and outgoing pending friend requests."""
    db = get_db()
    incoming = db.execute(
        """
        SELECT fr.id, fr.status, fr.created_at, u.id AS user_id, u.name, u.email, u.program, u.year
        FROM friend_requests fr
        JOIN users u ON u.id = fr.sender_id
        WHERE fr.receiver_id = ? AND fr.status = 'pending'
        ORDER BY fr.id DESC
        """,
        (g.user["id"],),
    ).fetchall()
    outgoing = db.execute(
        """
        SELECT fr.id, fr.status, fr.created_at, u.id AS user_id, u.name, u.email, u.program, u.year
        FROM friend_requests fr
        JOIN users u ON u.id = fr.receiver_id
        WHERE fr.sender_id = ? AND fr.status = 'pending'
        ORDER BY fr.id DESC
        """,
        (g.user["id"],),
    ).fetchall()
    return jsonify(
        {
            "incoming": [dict(r) for r in incoming],
            "outgoing": [dict(r) for r in outgoing],
        }
    )


@social_bp.post("/friends/requests")
@auth_required
def send_friend_request():
    """Send a friend request by receiverId or email."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        receiver_id = body.get("receiverId")
        email = (body.get("email") or "").strip().lower()

        if receiver_id is None and email:
            row = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            receiver_id = row["id"] if row else None

        if receiver_id is None:
            return jsonify({"error": "Valid receiverId or email is required."}), 400
        receiver_id = int(receiver_id)
        if receiver_id == g.user["id"]:
            return jsonify({"error": "You cannot add yourself."}), 400

        existing = db.execute(
            """
            SELECT id, status FROM friend_requests
            WHERE (sender_id = ? AND receiver_id = ?) OR (sender_id = ? AND receiver_id = ?)
            """,
            (g.user["id"], receiver_id, receiver_id, g.user["id"]),
        ).fetchone()
        if existing:
            return jsonify({"error": f"Request already exists ({existing['status']})."}), 409

        cur = db.execute(
            "INSERT INTO friend_requests (sender_id, receiver_id, status) VALUES (?, ?, 'pending')",
            (g.user["id"], receiver_id),
        )
        db.commit()
        return jsonify({"id": cur.lastrowid, "status": "pending"}), 201
    except Exception as exc:
        db.rollback()
        print("Send friend request error:", exc)
        return jsonify({"error": "Failed to send friend request."}), 500


@social_bp.post("/friends/requests/<int:req_id>/respond")
@auth_required
def respond_friend_request(req_id: int):
    """Accept or decline a pending incoming friend request."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        action = (body.get("action") or "").strip().lower()
        if action not in ("accept", "decline"):
            return jsonify({"error": "Action must be 'accept' or 'decline'."}), 400

        row = db.execute(
            "SELECT * FROM friend_requests WHERE id = ? AND receiver_id = ? AND status = 'pending'",
            (req_id, g.user["id"]),
        ).fetchone()
        if row is None:
            return jsonify({"error": "Pending friend request not found."}), 404

        new_status = "accepted" if action == "accept" else "declined"
        db.execute(
            "UPDATE friend_requests SET status = ?, updated_at = datetime('now') WHERE id = ?",
            (new_status, req_id),
        )
        db.commit()
        return jsonify({"id": req_id, "status": new_status})
    except Exception as exc:
        db.rollback()
        print("Respond friend request error:", exc)
        return jsonify({"error": "Failed to respond to friend request."}), 500


# ---------------------------------------------------------------------------
# Normalized Conversations, Members & Messages (/api/social/conversations)
# ---------------------------------------------------------------------------
@social_bp.get("/conversations")
@auth_required
def list_conversations():
    """List conversations the authenticated user belongs to with latest message."""
    db = get_db()
    rows = db.execute(
        """
        SELECT c.*,
               cm.nickname,
               cm.role,
               (SELECT COUNT(*) FROM conversation_members m2 WHERE m2.conversation_id = c.id) AS member_count,
               (SELECT body FROM messages msg WHERE msg.conversation_id = c.id ORDER BY msg.id DESC LIMIT 1) AS last_message,
               (SELECT COUNT(*) FROM messages msg
                WHERE msg.conversation_id = c.id AND msg.id > cm.last_read_message_id AND msg.sender_id != ?) AS unread_count
        FROM conversations c
        JOIN conversation_members cm ON cm.conversation_id = c.id
        WHERE cm.user_id = ?
        ORDER BY c.id DESC
        """,
        (g.user["id"], g.user["id"]),
    ).fetchall()
    return jsonify({"conversations": [dict(r) for r in rows]})


@social_bp.post("/conversations")
@auth_required
def create_conversation():
    """Create a DM or group conversation and enroll creator + invited memberIds."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        is_group = 1 if body.get("isGroup") else 0
        name = (body.get("name") or "").strip()
        member_ids = [int(mid) for mid in (body.get("memberIds") or []) if int(mid) != g.user["id"]]

        cur = db.execute(
            """
            INSERT INTO conversations (name, is_group, avatar, theme, created_by)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                name or ("Group Chat" if is_group else ""),
                is_group,
                "👥" if is_group else "🙂",
                body.get("theme") or "#4b3b9c",
                g.user["id"],
            ),
        )
        conv_id = cur.lastrowid
        db.execute(
            "INSERT INTO conversation_members (conversation_id, user_id, role) VALUES (?, ?, 'owner')",
            (conv_id, g.user["id"]),
        )
        for mid in set(member_ids):
            db.execute(
                "INSERT OR IGNORE INTO conversation_members (conversation_id, user_id, role) VALUES (?, ?, 'member')",
                (conv_id, mid),
            )
        db.commit()
        return jsonify({"id": conv_id, "isGroup": bool(is_group), "name": name}), 201
    except Exception as exc:
        db.rollback()
        print("Create conversation error:", exc)
        return jsonify({"error": "Failed to create conversation."}), 500


@social_bp.get("/conversations/<int:conv_id>/messages")
@auth_required
def list_messages(conv_id: int):
    """Fetch messages in a conversation (requires membership)."""
    db = get_db()
    if not _is_member(db, conv_id, g.user["id"]):
        return jsonify({"error": "Not a member of this conversation."}), 403

    rows = db.execute(
        """
        SELECT m.id, m.conversation_id, m.sender_id, u.name AS sender_name,
               m.body, m.is_pinned, m.created_at
        FROM messages m
        JOIN users u ON u.id = m.sender_id
        WHERE m.conversation_id = ?
        ORDER BY m.id ASC
        """,
        (conv_id,),
    ).fetchall()
    return jsonify({"messages": [dict(r) for r in rows]})


@social_bp.post("/conversations/<int:conv_id>/messages")
@auth_required
def send_message(conv_id: int):
    """Persist a message inside a conversation."""
    db = get_db()
    try:
        if not _is_member(db, conv_id, g.user["id"]):
            return jsonify({"error": "Not a member of this conversation."}), 403

        body = request.get_json(silent=True) or {}
        text = (body.get("body") or body.get("text") or "").strip()
        if not text:
            return jsonify({"error": "Message body is required."}), 400

        cur = db.execute(
            "INSERT INTO messages (conversation_id, sender_id, body) VALUES (?, ?, ?)",
            (conv_id, g.user["id"], text),
        )
        msg_id = cur.lastrowid
        db.execute(
            "UPDATE conversation_members SET last_read_message_id = ? WHERE conversation_id = ? AND user_id = ?",
            (msg_id, conv_id, g.user["id"]),
        )
        db.commit()
        return jsonify(
            {
                "id": msg_id,
                "conversationId": conv_id,
                "senderId": g.user["id"],
                "senderName": g.user["name"],
                "body": text,
            }
        ), 201
    except Exception as exc:
        db.rollback()
        print("Send message error:", exc)
        return jsonify({"error": "Failed to send message."}), 500


@social_bp.patch("/conversations/<int:conv_id>")
@auth_required
def update_conversation(conv_id: int):
    """Update conversation theme/name or the caller's personal nickname."""
    db = get_db()
    try:
        if not _is_member(db, conv_id, g.user["id"]):
            return jsonify({"error": "Not a member of this conversation."}), 403

        body = request.get_json(silent=True) or {}
        if "theme" in body or "name" in body:
            db.execute(
                "UPDATE conversations SET theme = COALESCE(?, theme), name = COALESCE(?, name) WHERE id = ?",
                (body.get("theme"), body.get("name"), conv_id),
            )
        if "nickname" in body:
            db.execute(
                "UPDATE conversation_members SET nickname = ? WHERE conversation_id = ? AND user_id = ?",
                (str(body["nickname"]).strip(), conv_id, g.user["id"]),
            )
        db.commit()
        return jsonify({"ok": True})
    except Exception as exc:
        db.rollback()
        print("Update conversation error:", exc)
        return jsonify({"error": "Failed to update conversation."}), 500


@social_bp.patch("/messages/<int:msg_id>/pin")
@auth_required
def toggle_pin_message(msg_id: int):
    """Toggle pinned status on a conversation message."""
    db = get_db()
    try:
        row = db.execute("SELECT conversation_id, is_pinned FROM messages WHERE id = ?", (msg_id,)).fetchone()
        if row is None:
            return jsonify({"error": "Message not found."}), 404
        if not _is_member(db, row["conversation_id"], g.user["id"]):
            return jsonify({"error": "Forbidden."}), 403

        new_pin = 0 if row["is_pinned"] else 1
        db.execute("UPDATE messages SET is_pinned = ? WHERE id = ?", (new_pin, msg_id))
        db.commit()
        return jsonify({"id": msg_id, "isPinned": bool(new_pin)})
    except Exception as exc:
        db.rollback()
        print("Pin message error:", exc)
        return jsonify({"error": "Failed to toggle pin."}), 500


# ---------------------------------------------------------------------------
# Multiplayer Rooms & Live Now Strip (/api/social/rooms)
# ---------------------------------------------------------------------------
@social_bp.get("/rooms/live")
@auth_required
def live_rooms():
    """Return active/waiting multiplayer rooms for the Live Now strip."""
    return jsonify({"rooms": room_manager.list_live_rooms()})


@social_bp.post("/rooms")
@auth_required
def create_room():
    """Create a new in-memory multiplayer quiz room."""
    body = request.get_json(silent=True) or {}
    room = room_manager.create_room(
        host_id=g.user["id"],
        host_name=g.user["name"],
        title=body.get("title") or "Live Quiz",
        deck_id=body.get("deckId"),
        course_name=body.get("courseName") or "",
        difficulty=int(body.get("difficulty", 1)),
        max_players=int(body.get("maxPlayers", 8)),
        total_questions=int(body.get("totalQuestions", 0)),
    )
    return jsonify({"room": room.to_detail()}), 201


@social_bp.post("/rooms/join")
@auth_required
def join_room():
    """Join an existing multiplayer room by room code."""
    body = request.get_json(silent=True) or {}
    try:
        room = room_manager.join_room(body.get("code") or "", g.user["id"], g.user["name"])
        return jsonify({"room": room.to_detail()})
    except KeyError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@social_bp.post("/rooms/<code>/start")
@auth_required
def start_room(code: str):
    """Host endpoint to start an active multiplayer quiz."""
    try:
        room = room_manager.start_room(code, g.user["id"])
        return jsonify({"room": room.to_detail()})
    except KeyError as exc:
        return jsonify({"error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403


@social_bp.post("/rooms/<code>/answer")
@auth_required
def answer_room(code: str):
    """Record a player's answer for the current question."""
    body = request.get_json(silent=True) or {}
    try:
        room = room_manager.submit_answer(
            code=code,
            user_id=g.user["id"],
            is_correct=bool(body.get("isCorrect")),
            points=int(body.get("points", 100)),
        )
        return jsonify({"room": room.to_detail()})
    except KeyError as exc:
        return jsonify({"error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@social_bp.post("/rooms/<code>/leave")
@auth_required
def leave_room(code: str):
    """Remove the caller from a multiplayer room."""
    room = room_manager.leave_room(code, g.user["id"])
    return jsonify({"ok": True, "room": room.to_detail() if room else None})


# ---------------------------------------------------------------------------
# Optional WebSocket Events (Flask-SocketIO)
# ---------------------------------------------------------------------------
def register_socket_events(socketio) -> None:
    """
    Attach real-time Socket.IO event handlers if flask-socketio is installed.
    Usage in app.py:
        from flask_socketio import SocketIO
        socketio = SocketIO(app, cors_allowed_origins="*")
        register_socket_events(socketio)
    """
    try:
        from flask_socketio import emit, join_room as ws_join, leave_room as ws_leave
    except ImportError:
        print("flask-socketio is not installed; skipping WebSocket event registration.")
        return

    @socketio.on("room:join")
    def on_room_join(data):
        code = str((data or {}).get("code") or "").strip().upper()
        user_id = int((data or {}).get("userId") or 0)
        name = str((data or {}).get("name") or "Player")
        try:
            room = room_manager.join_room(code, user_id, name)
            ws_join(f"room:{code}")
            emit("room:update", room.to_detail(), to=f"room:{code}")
            emit("live:update", room_manager.list_live_rooms(), broadcast=True)
        except Exception as exc:
            emit("room:error", {"error": str(exc)})

    @socketio.on("room:leave")
    def on_room_leave(data):
        code = str((data or {}).get("code") or "").strip().upper()
        user_id = int((data or {}).get("userId") or 0)
        room = room_manager.leave_room(code, user_id)
        ws_leave(f"room:{code}")
        if room:
            emit("room:update", room.to_detail(), to=f"room:{code}")
        emit("live:update", room_manager.list_live_rooms(), broadcast=True)

    @socketio.on("chat:send")
    def on_chat_send(data):
        conv_id = (data or {}).get("conversationId")
        if conv_id:
            emit("chat:message", data, to=f"conv:{conv_id}")