"""
Studify Backend – Configuration & Default State

Centralizes filesystem paths, runtime environment settings, and the default
empty workspace snapshot seeded for newly registered users.
"""

import os

# File sits inside backend/, so step up one level to reach the project root (NEW DSA/)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Database and frontend file locations in the project root
DB_PATH = os.path.join(BASE_DIR, "studify.db")
FRONTEND_FILE = "studify.html"

# Server runtime configuration
PORT = int(os.environ.get("PORT", 3000))
MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB request payload limit


def get_default_state_for_user(user: dict) -> dict:
    """Build the default empty workspace state matching studify.html."""
    return {
        "remembered": True,
        "loggedIn": True,
        "profile": {
            "name": user["name"],
            "studno": user.get("studno") or "",
            "email": user["email"],
            "school": user.get("school") or "Polytechnic University of the Philippines",
            "program": user.get("program") or "BSCpE",
            "year": user.get("year") or "2nd Year",
            "xp": user.get("xp") if user.get("xp") is not None else 0,
            "level": user.get("level") if user.get("level") is not None else 1,
        },
        "options": {
            "theme": "light",
            "reduceMotion": False,
            "soundEffects": True,
            "focus": 25,
            "short": 5,
            "long": 15,
            "dailyGoal": 2,
            "weekStart": "Monday",
            "studyReminders": True,
            "streakAlerts": True,
            "taskDeadlines": True,
            "groupInvites": False,
            "showLeaderboards": True,
            "publicProfile": False,
        },
        "courses": [],
        "courseData": {},
        "bag": [],
        "tasks": {},
        "decks": {
            "quiz": [],
            "deck": [],
        },
        "materials": [],
        "chats": [],
        "addedFriends": [],
    }