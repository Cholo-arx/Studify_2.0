"""
Studify Backend – EXP, Scoring & SM-2 Spaced Repetition Engine

Pure-Python domain logic for:
- Real random invite code generation
- Diminishing-returns EXP calculation and level progression
- Server-side quiz grading
- SM-2 spaced repetition interval scheduling
"""

from datetime import date, timedelta
import secrets
from typing import Any, Dict, List, Optional, Tuple

XP_PER_LEVEL = 500
INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
DIFFICULTY_MULTIPLIERS = {0: 1.0, 1: 1.5, 2: 2.0}


def generate_invite_code(length: int = 6) -> str:
    """Generate a readable uppercase invite code without ambiguous characters."""
    return "".join(secrets.choice(INVITE_ALPHABET) for _ in range(max(4, length)))


def exp_rate_percent(prior_attempts: int) -> int:
    """
    Diminishing-returns EXP rate based on how many times the user has already
    played the deck:
      0, 1, 2 prior attempts -> 100%
      3 prior attempts       -> 75%
      4 prior attempts       -> 50%
      5+ prior attempts      -> 25% (floor)
    """
    penalty = max(0, int(prior_attempts) - 2) * 25
    return max(25, 100 - penalty)


def calculate_game_exp(
    score: int,
    difficulty: int = 1,
    prior_attempts: int = 0,
    base_per_correct: int = 20,
) -> Dict[str, Any]:
    """Calculate server-side EXP awarded for a quiz attempt."""
    mult = DIFFICULTY_MULTIPLIERS.get(int(difficulty), 1.0)
    rate = exp_rate_percent(prior_attempts)
    awarded = round(max(0, int(score)) * base_per_correct * mult * rate / 100.0)
    return {"multiplier": mult, "expRatePct": rate, "expAwarded": int(awarded)}


def level_from_xp(total_xp: int) -> Dict[str, int]:
    """Compute current level and XP progress from total accumulated XP."""
    xp = max(0, int(total_xp))
    level = (xp // XP_PER_LEVEL) + 1
    in_level = xp % XP_PER_LEVEL
    return {
        "totalXp": xp,
        "level": level,
        "currentLevelXp": in_level,
        "xpToNextLevel": XP_PER_LEVEL - in_level,
    }


def score_quiz_attempt(
    questions: List[Dict[str, Any]],
    submitted_answers: List[Any],
) -> Tuple[int, List[Dict[str, Any]]]:
    """
    Grade submitted answers against authoritative database question rows.
    Supports 'mc' (multiple choice index), 'tf' (true/false index), and 'id' (text).
    """
    score = 0
    results: List[Dict[str, Any]] = []

    for idx, q in enumerate(questions):
        q_type = q.get("q_type") or "mc"
        given = submitted_answers[idx] if idx < len(submitted_answers) else None
        is_correct = False

        if q_type == "id":
            expected = str(q.get("answer_text") or "").strip().lower()
            actual = str(given or "").strip().lower()
            is_correct = bool(expected) and actual == expected
        else:
            try:
                is_correct = given is not None and int(given) == int(q.get("correct_index", -1))
            except (TypeError, ValueError):
                is_correct = False

        if is_correct:
            score += 1

        results.append(
            {
                "questionId": q.get("id"),
                "correct": is_correct,
                "correctIndex": q.get("correct_index"),
                "answerText": q.get("answer_text") or "",
                "explanation": q.get("explanation") or "",
            }
        )

    return score, results


def sm2_review(
    quality: int,
    ease_factor: float = 2.5,
    interval_days: int = 0,
    repetitions: int = 0,
    today: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Apply the SM-2 spaced repetition algorithm for a review quality grade (0–5).
      - quality < 3: reset repetitions to 0 and review again in 1 day.
      - quality >= 3: advance repetitions (1d -> 6d -> interval * ease_factor).
    """
    q = max(0, min(5, int(quality)))
    ef = max(1.3, float(ease_factor))
    reps = max(0, int(repetitions))
    interval = max(0, int(interval_days))
    ref = today or date.today()

    if q < 3:
        reps = 0
        interval = 1
    else:
        if reps == 0:
            interval = 1
        elif reps == 1:
            interval = 6
        else:
            interval = max(1, round(interval * ef))
        reps += 1

    # Standard SM-2 ease factor adjustment
    new_ef = ef + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
    new_ef = round(max(1.3, new_ef), 2)
    due = ref + timedelta(days=interval)

    return {
        "easeFactor": new_ef,
        "intervalDays": interval,
        "repetitions": reps,
        "dueDate": due.isoformat(),
    }