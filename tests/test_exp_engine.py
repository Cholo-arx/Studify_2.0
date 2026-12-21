"""
Unit tests for Studify's EXP, scoring, invite code, and SM-2 engine.

Run with:
    pytest
"""

from datetime import date
from backend.exp_engine import (
    calculate_game_exp,
    exp_rate_percent,
    generate_invite_code,
    level_from_xp,
    score_quiz_attempt,
    sm2_review,
)


def test_generate_invite_code():
    code = generate_invite_code(6)
    assert len(code) == 6
    assert code.isupper()


def test_exp_rate_diminishing_returns():
    assert exp_rate_percent(0) == 100
    assert exp_rate_percent(2) == 100
    assert exp_rate_percent(3) == 75
    assert exp_rate_percent(4) == 50
    assert exp_rate_percent(10) == 25


def test_calculate_game_exp():
    res = calculate_game_exp(score=4, difficulty=1, prior_attempts=3)
    # 4 * 20 * 1.5 * 0.75 = 90
    assert res["multiplier"] == 1.5
    assert res["expRatePct"] == 75
    assert res["expAwarded"] == 90


def test_level_from_xp():
    prog = level_from_xp(1240)
    assert prog["level"] == 3
    assert prog["currentLevelXp"] == 240
    assert prog["xpToNextLevel"] == 260


def test_score_quiz_attempt():
    questions = [
        {"id": 1, "q_type": "mc", "correct_index": 2, "explanation": "Because"},
        {"id": 2, "q_type": "tf", "correct_index": 0, "explanation": ""},
        {"id": 3, "q_type": "id", "answer_text": "Exact ODE", "explanation": ""},
    ]
    score, results = score_quiz_attempt(questions, [2, 1, " exact ode "])
    assert score == 2
    assert results[0]["correct"] is True
    assert results[1]["correct"] is False
    assert results[2]["correct"] is True


def test_sm2_review_progression_and_reset():
    today = date(2026, 12, 21)
    r1 = sm2_review(quality=4, today=today)
    assert r1["repetitions"] == 1
    assert r1["intervalDays"] == 1
    assert r1["dueDate"] == "2026-12-22"

    r2 = sm2_review(
        quality=5,
        ease_factor=r1["easeFactor"],
        interval_days=r1["intervalDays"],
        repetitions=r1["repetitions"],
        today=today,
    )
    assert r2["repetitions"] == 2
    assert r2["intervalDays"] == 6
    assert r2["dueDate"] == "2026-12-27"

    reset = sm2_review(
        quality=1,
        ease_factor=r2["easeFactor"],
        interval_days=r2["intervalDays"],
        repetitions=r2["repetitions"],
        today=today,
    )
    assert reset["repetitions"] == 0
    assert reset["intervalDays"] == 1