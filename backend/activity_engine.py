"""
Studify Backend – Activity Log, Heatmap & Streak Engine

Pure-Python module for computing current/longest study streaks and building
a 301-day (43-week) contribution heatmap series from dated activity records.
"""

from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional


def _to_iso(d: date) -> str:
    return d.isoformat()


def _parse_date(val: Any) -> Optional[date]:
    if isinstance(val, date):
        return val
    try:
        return date.fromisoformat(str(val).strip()[:10])
    except ValueError:
        return None


def calculate_streaks(
    activity_dates: Iterable[Any],
    today: Optional[date] = None,
) -> Dict[str, int]:
    """
    Calculate current and longest consecutive-day streaks.

    The current streak stays alive if the user was active today OR yesterday.
    """
    ref = today or date.today()
    unique_days = sorted({d for raw in activity_dates if (d := _parse_date(raw)) is not None})
    if not unique_days:
        return {"currentStreak": 0, "longestStreak": 0}

    # Longest streak across all history
    longest = 1
    run = 1
    for i in range(1, len(unique_days)):
        if unique_days[i] == unique_days[i - 1] + timedelta(days=1):
            run += 1
            if run > longest:
                longest = run
        else:
            run = 1

    # Current streak ending today or yesterday
    day_set = set(unique_days)
    if ref in day_set:
        cursor = ref
    elif (ref - timedelta(days=1)) in day_set:
        cursor = ref - timedelta(days=1)
    else:
        return {"currentStreak": 0, "longestStreak": longest}

    current = 0
    while cursor in day_set:
        current += 1
        cursor -= timedelta(days=1)

    return {"currentStreak": current, "longestStreak": longest}


def build_heatmap_series(
    counts_by_date: Dict[str, int],
    today: Optional[date] = None,
    days: int = 301,
) -> List[Dict[str, Any]]:
    """
    Build an ordered list of `days` (default 301 = 43 x 7 grid) entries ending
    on `today`, each with `date`, `count`, and heat intensity `level` (0–4).
    """
    ref = today or date.today()
    start = ref - timedelta(days=days - 1)
    series: List[Dict[str, Any]] = []

    for offset in range(days):
        d = start + timedelta(days=offset)
        key = _to_iso(d)
        count = max(0, int(counts_by_date.get(key, 0)))
        if count == 0:
            level = 0
        elif count == 1:
            level = 1
        elif count <= 3:
            level = 2
        elif count <= 5:
            level = 3
        else:
            level = 4
        series.append({"date": key, "count": count, "level": level})

    return series


def summarize_activity(
    rows: List[Dict[str, Any]],
    today: Optional[date] = None,
    days: int = 301,
) -> Dict[str, Any]:
    """Aggregate raw activity log rows into heatmap data, total count, and streaks."""
    counts: Dict[str, int] = {}
    dates: List[str] = []
    for row in rows:
        raw_date = row.get("activity_date") or row.get("date")
        parsed = _parse_date(raw_date)
        if parsed is None:
            continue
        key = _to_iso(parsed)
        counts[key] = counts.get(key, 0) + 1
        dates.append(key)

    streaks = calculate_streaks(dates, today=today)
    heatmap = build_heatmap_series(counts, today=today, days=days)
    total_recent = sum(cell["count"] for cell in heatmap)

    return {
        "total": total_recent,
        "currentStreak": streaks["currentStreak"],
        "longestStreak": streaks["longestStreak"],
        "heatmap": heatmap,
    }