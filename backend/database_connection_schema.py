"""
Studify Backend – SQLite Database Module

Manages per-request database connections, teardown cleanup, and idempotent
schema initialization for users, sessions, state snapshots, courses, tasks,
and chats.
"""

import sqlite3
from flask import g

from backend.backend_configuration_defaults import DB_PATH


def get_db() -> sqlite3.Connection:
    """Return the active SQLite connection for the current Flask request."""
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(_exc=None) -> None:
    """Close the request-scoped SQLite connection at teardown."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_app(app) -> None:
    """Register database teardown hooks with the Flask application."""
    app.teardown_appcontext(close_db)


def init_db() -> None:
    """Create all required SQLite tables if they do not already exist."""
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                studno TEXT DEFAULT '',
                school TEXT DEFAULT 'Polytechnic University of the Philippines',
                program TEXT DEFAULT 'BSCpE',
                year TEXT DEFAULT '2nd Year',
                xp INTEGER DEFAULT 0,
                level INTEGER DEFAULT 1,
                password_hash TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS user_state (
                user_id INTEGER PRIMARY KEY,
                state_json TEXT NOT NULL,
                updated_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS terms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                school_year TEXT DEFAULT '2026-2027',
                is_active INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                term_id INTEGER DEFAULT NULL,
                name TEXT NOT NULL,
                color TEXT DEFAULT '#4b3b9c',
                units TEXT DEFAULT '3 units',
                status TEXT DEFAULT 'Not taken',
                grade TEXT DEFAULT '',
                is_live INTEGER DEFAULT 0,
                is_pinned INTEGER DEFAULT 0,
                scale TEXT DEFAULT '1.0-5.0',
                pass_mark REAL DEFAULT 75,
                at_risk_margin REAL DEFAULT 5,
                target_grade REAL DEFAULT 2.0,
                comps_json TEXT NOT NULL,
                logs_json TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (term_id) REFERENCES terms(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                day INTEGER NOT NULL,
                title TEXT NOT NULL,
                color TEXT DEFAULT '#4b3b9c',
                meta TEXT DEFAULT '',
                note TEXT DEFAULT '',
                done INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                action_type TEXT NOT NULL,
                label TEXT DEFAULT '',
                xp INTEGER DEFAULT 0,
                activity_date TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                nick TEXT DEFAULT '',
                av TEXT DEFAULT '🙂',
                is_group INTEGER DEFAULT 0,
                theme TEXT DEFAULT '#4b3b9c',
                members_json TEXT DEFAULT '[]',
                messages_json TEXT DEFAULT '[]',
                unread INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS sections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                course_name TEXT DEFAULT '',
                invite_code TEXT UNIQUE NOT NULL,
                created_by INTEGER NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS memberships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                section_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                role TEXT DEFAULT 'member',
                joined_at TEXT DEFAULT (datetime('now')),
                UNIQUE(section_id, user_id),
                FOREIGN KEY (section_id) REFERENCES sections(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS decks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                section_id INTEGER DEFAULT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('quiz', 'deck')),
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                visibility TEXT DEFAULT 'private',
                difficulty INTEGER DEFAULT 1,
                time_per_question INTEGER DEFAULT 15,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (section_id) REFERENCES sections(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deck_id INTEGER NOT NULL,
                q_type TEXT NOT NULL DEFAULT 'mc',
                prompt TEXT NOT NULL,
                options_json TEXT DEFAULT '[]',
                correct_index INTEGER DEFAULT -1,
                answer_text TEXT DEFAULT '',
                explanation TEXT DEFAULT '',
                position INTEGER DEFAULT 0,
                FOREIGN KEY (deck_id) REFERENCES decks(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS flashcards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deck_id INTEGER NOT NULL,
                front TEXT NOT NULL,
                back TEXT NOT NULL,
                hint TEXT DEFAULT '',
                tags TEXT DEFAULT '',
                ease_factor REAL DEFAULT 2.5,
                interval_days INTEGER DEFAULT 0,
                repetitions INTEGER DEFAULT 0,
                due_date TEXT DEFAULT (date('now')),
                FOREIGN KEY (deck_id) REFERENCES decks(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS game_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                deck_id INTEGER NOT NULL,
                mode TEXT DEFAULT 'solo',
                difficulty_mult REAL DEFAULT 1.0,
                score INTEGER NOT NULL,
                total_questions INTEGER NOT NULL,
                exp_rate_pct INTEGER NOT NULL,
                exp_awarded INTEGER NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (deck_id) REFERENCES decks(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS exp_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                source_type TEXT NOT NULL,
                source_id INTEGER DEFAULT NULL,
                amount INTEGER NOT NULL,
                note TEXT DEFAULT '',
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT DEFAULT '',
                is_group INTEGER DEFAULT 0,
                avatar TEXT DEFAULT '🙂',
                theme TEXT DEFAULT '#4b3b9c',
                created_by INTEGER NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS conversation_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                nickname TEXT DEFAULT '',
                role TEXT DEFAULT 'member',
                last_read_message_id INTEGER DEFAULT 0,
                joined_at TEXT DEFAULT (datetime('now')),
                UNIQUE(conversation_id, user_id),
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                body TEXT NOT NULL,
                is_pinned INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
                FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS friend_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'accepted', 'declined')),
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now')),
                UNIQUE(sender_id, receiver_id),
                FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (receiver_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS materials (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                course_name TEXT DEFAULT '',
                filename TEXT NOT NULL,
                content_type TEXT DEFAULT 'application/octet-stream',
                size_bytes INTEGER DEFAULT 0,
                storage_mode TEXT DEFAULT 'local',
                storage_key TEXT NOT NULL,
                is_shared INTEGER DEFAULT 0,
                ocr_engine TEXT DEFAULT '',
                extracted_text TEXT DEFAULT '',
                status TEXT DEFAULT 'awaiting_upload',
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS material_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                material_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                target_kind TEXT DEFAULT 'deck',
                status TEXT DEFAULT 'queued',
                progress INTEGER DEFAULT 0,
                message TEXT DEFAULT '',
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (material_id) REFERENCES materials(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS material_drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                material_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                target_kind TEXT DEFAULT 'deck',
                items_json TEXT DEFAULT '[]',
                status TEXT DEFAULT 'pending_review',
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (material_id) REFERENCES materials(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )

        # Safe migrations for existing studify.db files created before terms/pinning
        course_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(courses)").fetchall()
        }
        if "term_id" not in course_cols:
            conn.execute("ALTER TABLE courses ADD COLUMN term_id INTEGER DEFAULT NULL")
        if "is_pinned" not in course_cols:
            conn.execute("ALTER TABLE courses ADD COLUMN is_pinned INTEGER DEFAULT 0")
        # Performance indexes for common lookup and ordering queries
        conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
            CREATE INDEX IF NOT EXISTS idx_terms_user ON terms(user_id);
            CREATE INDEX IF NOT EXISTS idx_courses_user ON courses(user_id);
            CREATE INDEX IF NOT EXISTS idx_courses_term ON courses(term_id);
            CREATE INDEX IF NOT EXISTS idx_tasks_user_day ON tasks(user_id, day);
            CREATE INDEX IF NOT EXISTS idx_activity_user_date ON activity_logs(user_id, activity_date);
            CREATE INDEX IF NOT EXISTS idx_memberships_user ON memberships(user_id);
            CREATE INDEX IF NOT EXISTS idx_decks_user_kind ON decks(user_id, kind);
            CREATE INDEX IF NOT EXISTS idx_questions_deck ON questions(deck_id);
            CREATE INDEX IF NOT EXISTS idx_flashcards_deck_due ON flashcards(deck_id, due_date);
            CREATE INDEX IF NOT EXISTS idx_game_attempts_user_deck ON game_attempts(user_id, deck_id);
            CREATE INDEX IF NOT EXISTS idx_exp_ledger_user ON exp_ledger(user_id);
            CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id);
            CREATE INDEX IF NOT EXISTS idx_conv_members_user ON conversation_members(user_id);
            CREATE INDEX IF NOT EXISTS idx_materials_user ON materials(user_id);
            CREATE INDEX IF NOT EXISTS idx_material_jobs_mat ON material_jobs(material_id);
            """
        )
        conn.commit()
    finally:
        conn.close()