"""
Studify Backend – Study Group, Decks, Games, SM-2 & EXP Blueprint

Exposes REST endpoints under /api/study for:
- Sections, real invite codes, memberships, and DB-backed leaderboards
- Decks, questions, and flashcards CRUD
- Server-side quiz grading, GameAttempt tracking, and diminishing-returns EXP
- SM-2 spaced repetition flashcard reviews
- EXP ledger & level summary
"""

from datetime import date
import json
from flask import Blueprint, g, jsonify, request

from backend.authentication_utilities import auth_required
from backend.database_connection_schema import get_db
from backend.exp_engine import (
    calculate_game_exp,
    exp_rate_percent,
    generate_invite_code,
    level_from_xp,
    score_quiz_attempt,
    sm2_review,
)

study_bp = Blueprint("study", __name__, url_prefix="/api/study")


def _award_exp(db, user_id: int, source_type: str, amount: int, note: str, source_id=None):
    """Record an EXP ledger entry and update the user's cached XP/level."""
    amt = max(0, int(amount))
    if amt > 0:
        db.execute(
            """
            INSERT INTO exp_ledger (user_id, source_type, source_id, amount, note)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, source_type, source_id, amt, note),
        )
    row = db.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total_xp FROM exp_ledger WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    prog = level_from_xp(int(row["total_xp"]))
    db.execute(
        "UPDATE users SET xp = ?, level = ? WHERE id = ?",
        (prog["totalXp"], prog["level"], user_id),
    )
    return prog


# ---------------------------------------------------------------------------
# Sections, Invite Codes, Memberships & Leaderboard
# ---------------------------------------------------------------------------
@study_bp.get("/sections")
@auth_required
def list_sections():
    """List sections the authenticated user belongs to."""
    rows = (
        get_db()
        .execute(
            """
            SELECT s.*, m.role,
                   (SELECT COUNT(*) FROM memberships mm WHERE mm.section_id = s.id) AS member_count
            FROM sections s
            JOIN memberships m ON m.section_id = s.id
            WHERE m.user_id = ?
            ORDER BY s.id DESC
            """,
            (g.user["id"],),
        )
        .fetchall()
    )
    return jsonify({"sections": [dict(r) for r in rows]})


@study_bp.post("/sections")
@auth_required
def create_section():
    """Create a study section with a unique invite code and enroll the creator."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        name = (body.get("name") or "").strip()
        if not name:
            return jsonify({"error": "Section name is required."}), 400

        code = generate_invite_code()
        while db.execute("SELECT 1 FROM sections WHERE invite_code = ?", (code,)).fetchone():
            code = generate_invite_code()

        cur = db.execute(
            """
            INSERT INTO sections (name, course_name, invite_code, created_by)
            VALUES (?, ?, ?, ?)
            """,
            (name, (body.get("courseName") or "").strip(), code, g.user["id"]),
        )
        section_id = cur.lastrowid
        db.execute(
            "INSERT INTO memberships (section_id, user_id, role) VALUES (?, ?, 'owner')",
            (section_id, g.user["id"]),
        )
        db.commit()
        return jsonify({"id": section_id, "name": name, "inviteCode": code}), 201
    except Exception as exc:
        db.rollback()
        print("Create section error:", exc)
        return jsonify({"error": "Failed to create section."}), 500


@study_bp.post("/sections/join")
@auth_required
def join_section():
    """Join an existing section using its invite code."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        code = (body.get("inviteCode") or "").strip().upper()
        if not code:
            return jsonify({"error": "Invite code is required."}), 400

        sec = db.execute("SELECT * FROM sections WHERE invite_code = ?", (code,)).fetchone()
        if sec is None:
            return jsonify({"error": "Invalid invite code."}), 404

        db.execute(
            "INSERT OR IGNORE INTO memberships (section_id, user_id, role) VALUES (?, ?, 'member')",
            (sec["id"], g.user["id"]),
        )
        db.commit()
        return jsonify({"ok": True, "section": dict(sec)})
    except Exception as exc:
        db.rollback()
        print("Join section error:", exc)
        return jsonify({"error": "Failed to join section."}), 500


@study_bp.get("/sections/<int:section_id>/leaderboard")
@auth_required
def section_leaderboard(section_id: int):
    """Return a real XP leaderboard for members of a section."""
    rows = (
        get_db()
        .execute(
            """
            SELECT u.id, u.name, u.xp, u.level, m.role
            FROM memberships m
            JOIN users u ON u.id = m.user_id
            WHERE m.section_id = ?
            ORDER BY u.xp DESC, u.name ASC
            """,
            (section_id,),
        )
        .fetchall()
    )
    leaderboard = [
        {"rank": idx + 1, **dict(r), "isMe": r["id"] == g.user["id"]}
        for idx, r in enumerate(rows)
    ]
    return jsonify({"sectionId": section_id, "leaderboard": leaderboard})


# ---------------------------------------------------------------------------
# Decks, Questions & Flashcards CRUD
# ---------------------------------------------------------------------------
@study_bp.get("/decks")
@auth_required
def list_decks():
    """List decks owned by the user (or shared within their sections)."""
    db = get_db()
    kind = request.args.get("kind")
    params = [g.user["id"], g.user["id"]]
    kind_clause = ""
    if kind in ("quiz", "deck"):
        kind_clause = "AND d.kind = ?"
        params.append(kind)

    rows = db.execute(
        f"""
        SELECT d.*,
               (SELECT COUNT(*) FROM questions q WHERE q.deck_id = d.id) AS question_count,
               (SELECT COUNT(*) FROM flashcards f WHERE f.deck_id = d.id) AS card_count,
               (SELECT COUNT(*) FROM game_attempts ga WHERE ga.deck_id = d.id AND ga.user_id = ?) AS taken_count
        FROM decks d
        WHERE d.user_id = ? {kind_clause}
        ORDER BY d.id DESC
        """,
        tuple(params),
    ).fetchall()

    decks = []
    for r in rows:
        item = dict(r)
        item["expRatePct"] = exp_rate_percent(item["taken_count"])
        decks.append(item)
    return jsonify({"decks": decks})


@study_bp.post("/decks")
@auth_required
def create_deck():
    """Create a quiz or flashcard deck with optional inline questions or cards."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        kind = body.get("kind")
        title = (body.get("title") or "").strip()
        if kind not in ("quiz", "deck") or not title:
            return jsonify({"error": "Valid kind ('quiz'|'deck') and title are required."}), 400

        cur = db.execute(
            """
            INSERT INTO decks (
                user_id, section_id, kind, title, description, visibility, difficulty, time_per_question
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                g.user["id"],
                body.get("sectionId"),
                kind,
                title,
                (body.get("description") or "").strip(),
                (body.get("visibility") or "private").strip(),
                int(body.get("difficulty") or 1),
                max(5, int(body.get("timePerQuestion") or 15)),
            ),
        )
        deck_id = cur.lastrowid

        if kind == "quiz":
            for pos, q in enumerate(body.get("questions") or []):
                db.execute(
                    """
                    INSERT INTO questions (
                        deck_id, q_type, prompt, options_json, correct_index, answer_text, explanation, position
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        deck_id,
                        q.get("type") or "mc",
                        (q.get("prompt") or "").strip(),
                        json.dumps(q.get("options") or []),
                        int(q.get("correctIndex", -1)),
                        (q.get("answerText") or "").strip(),
                        (q.get("explanation") or "").strip(),
                        pos,
                    ),
                )
        else:
            for c in body.get("cards") or []:
                db.execute(
                    """
                    INSERT INTO flashcards (deck_id, front, back, hint, tags)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        deck_id,
                        (c.get("front") or "").strip(),
                        (c.get("back") or "").strip(),
                        (c.get("hint") or "").strip(),
                        (c.get("tags") or "").strip(),
                    ),
                )

        db.commit()
        return jsonify({"id": deck_id, "kind": kind, "title": title}), 201
    except Exception as exc:
        db.rollback()
        print("Create deck error:", exc)
        return jsonify({"error": "Failed to create deck."}), 500


@study_bp.get("/decks/<int:deck_id>")
@auth_required
def get_deck_detail(deck_id: int):
    """Fetch a deck with its questions or flashcards."""
    db = get_db()
    deck = db.execute("SELECT * FROM decks WHERE id = ?", (deck_id,)).fetchone()
    if deck is None:
        return jsonify({"error": "Deck not found."}), 404

    item = dict(deck)
    if deck["kind"] == "quiz":
        q_rows = db.execute(
            "SELECT * FROM questions WHERE deck_id = ? ORDER BY position ASC, id ASC",
            (deck_id,),
        ).fetchall()
        item["questions"] = [
            {
                "id": q["id"],
                "type": q["q_type"],
                "prompt": q["prompt"],
                "options": json.loads(q["options_json"] or "[]"),
                "explanation": q["explanation"],
            }
            for q in q_rows
        ]
    else:
        c_rows = db.execute(
            "SELECT * FROM flashcards WHERE deck_id = ? ORDER BY id ASC",
            (deck_id,),
        ).fetchall()
        item["cards"] = [dict(c) for c in c_rows]
    return jsonify({"deck": item})


# ---------------------------------------------------------------------------
# Server-Side Quiz Attempts & EXP Scoring
# ---------------------------------------------------------------------------
@study_bp.post("/decks/<int:deck_id>/attempt")
@auth_required
def submit_quiz_attempt(deck_id: int):
    """Grade a quiz submission server-side, log GameAttempt, and award EXP."""
    db = get_db()
    try:
        deck = db.execute(
            "SELECT * FROM decks WHERE id = ? AND kind = 'quiz'",
            (deck_id,),
        ).fetchone()
        if deck is None:
            return jsonify({"error": "Quiz deck not found."}), 404

        body = request.get_json(silent=True) or {}
        answers = body.get("answers") or []
        difficulty = int(body.get("difficulty", deck["difficulty"] or 1))
        mode = (body.get("mode") or "solo").strip()

        q_rows = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM questions WHERE deck_id = ? ORDER BY position ASC, id ASC",
                (deck_id,),
            ).fetchall()
        ]
        score, results = score_quiz_attempt(q_rows, answers)

        prior_row = db.execute(
            "SELECT COUNT(*) AS cnt FROM game_attempts WHERE user_id = ? AND deck_id = ?",
            (g.user["id"], deck_id),
        ).fetchone()
        exp_info = calculate_game_exp(score, difficulty=difficulty, prior_attempts=prior_row["cnt"])

        cur = db.execute(
            """
            INSERT INTO game_attempts (
                user_id, deck_id, mode, difficulty_mult, score, total_questions, exp_rate_pct, exp_awarded
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                g.user["id"],
                deck_id,
                mode,
                exp_info["multiplier"],
                score,
                len(q_rows),
                exp_info["expRatePct"],
                exp_info["expAwarded"],
            ),
        )
        attempt_id = cur.lastrowid
        prog = _award_exp(
            db,
            g.user["id"],
            source_type="quiz_attempt",
            source_id=attempt_id,
            amount=exp_info["expAwarded"],
            note=f"Quiz: {deck['title']} ({score}/{len(q_rows)})",
        )
        db.commit()

        return jsonify(
            {
                "attemptId": attempt_id,
                "score": score,
                "total": len(q_rows),
                "results": results,
                **exp_info,
                "progression": prog,
            }
        ), 201
    except Exception as exc:
        db.rollback()
        print("Quiz attempt error:", exc)
        return jsonify({"error": "Failed to score quiz attempt."}), 500


# ---------------------------------------------------------------------------
# SM-2 Spaced Repetition Flashcard Reviews
# ---------------------------------------------------------------------------
@study_bp.get("/decks/<int:deck_id>/flashcards/due")
@auth_required
def get_due_flashcards(deck_id: int):
    """Return all flashcards in a deck that are due for review today or earlier."""
    today = date.today().isoformat()
    rows = (
        get_db()
        .execute(
            """
            SELECT * FROM flashcards
            WHERE deck_id = ? AND due_date <= ?
            ORDER BY due_date ASC, id ASC
            """,
            (deck_id, today),
        )
        .fetchall()
    )
    return jsonify({"deckId": deck_id, "dueDate": today, "cards": [dict(r) for r in rows]})


@study_bp.post("/flashcards/<int:card_id>/review")
@auth_required
def review_flashcard(card_id: int):
    """Submit a quality rating (0–5) to reschedule a flashcard using SM-2."""
    db = get_db()
    try:
        card = db.execute("SELECT * FROM flashcards WHERE id = ?", (card_id,)).fetchone()
        if card is None:
            return jsonify({"error": "Flashcard not found."}), 404

        body = request.get_json(silent=True) or {}
        if "quality" not in body:
            return jsonify({"error": "Quality rating (0–5) is required."}), 400

        quality = int(body["quality"])
        sched = sm2_review(
            quality=quality,
            ease_factor=float(card["ease_factor"] or 2.5),
            interval_days=int(card["interval_days"] or 0),
            repetitions=int(card["repetitions"] or 0),
        )
        db.execute(
            """
            UPDATE flashcards
            SET ease_factor = ?, interval_days = ?, repetitions = ?, due_date = ?
            WHERE id = ?
            """,
            (
                sched["easeFactor"],
                sched["intervalDays"],
                sched["repetitions"],
                sched["dueDate"],
                card_id,
            ),
        )
        xp_gain = 5 if quality >= 3 else 1
        prog = _award_exp(
            db,
            g.user["id"],
            source_type="flashcard_review",
            source_id=card_id,
            amount=xp_gain,
            note=f"SM-2 review (q={quality})",
        )
        db.commit()
        return jsonify({"cardId": card_id, "schedule": sched, "expAwarded": xp_gain, "progression": prog})
    except Exception as exc:
        db.rollback()
        print("Flashcard review error:", exc)
        return jsonify({"error": "Failed to record flashcard review."}), 500


# ---------------------------------------------------------------------------
# EXP Ledger & Progression Summary
# ---------------------------------------------------------------------------
@study_bp.get("/exp")
@auth_required
def get_exp_ledger():
    """Return the user's EXP ledger history and level breakdown."""
    db = get_db()
    rows = db.execute(
        """
        SELECT id, source_type, source_id, amount, note, created_at
        FROM exp_ledger
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 50
        """,
        (g.user["id"],),
    ).fetchall()
    total_row = db.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total_xp FROM exp_ledger WHERE user_id = ?",
        (g.user["id"],),
    ).fetchone()
    return jsonify(
        {
            "progression": level_from_xp(int(total_row["total_xp"])),
            "ledger": [dict(r) for r in rows],
        }
    )