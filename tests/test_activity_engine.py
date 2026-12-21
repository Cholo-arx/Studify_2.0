"""
Unit tests for Studify's activity log, heatmap, and streak engine.

Run with:
    pytest
"""

from datetime import date
from backend.activity_engine import (
    build_heatmap_series,
    calculate_streaks,
    summarize_activity,
)


def test_calculate_streaks_empty():
    assert calculate_streaks([], today=date(2026, 12, 21)) == {
        "currentStreak": 0,
        "longestStreak": 0,
    }


def test_calculate_streaks_active_today_and_longest():
    today = date(2026, 12, 21)
    dates = [
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
        "2026-12-04",
        "2026-12-05",
        # gap
        "2026-12-19",
        "2026-12-20",
        "2026-12-21",
        "2026-12-21",  # duplicate same-day entry should not inflate streak
    ]
    res = calculate_streaks(dates, today=today)
    assert res["currentStreak"] == 3
    assert res["longestStreak"] == 5


def test_calculate_streaks_broken_if_missed_yesterday_and_today():
    today = date(2026, 12, 21)
    res = calculate_streaks(["2026-12-18", "2026-12-19"], today=today)
    assert res["currentStreak"] == 0
    assert res["longestStreak"] == 2


def test_build_heatmap_series_length_and_levels():
    today = date(2026, 12, 21)
    counts = {
        "2026-12-21": 6,  # level 4
        "2026-12-20": 4,  # level 3
        "2026-12-19": 2,  # level 2
        "2026-12-18": 1,  # level 1
    }
    series = build_heatmap_series(counts, today=today, days=301)
    assert len(series) == 301
    assert series[-1] == {"date": "2026-12-21", "count": 6, "level": 4}
    assert series[-2] == {"date": "2026-12-20", "count": 4, "level": 3}
    assert series[-3] == {"date": "2026-12-19", "count": 2, "level": 2}
    assert series[-4] == {"date": "2026-12-18", "count": 1, "level": 1}
    assert series[-5]["level"] == 0


def test_summarize_activity():
    today = date(2026, 12, 21)
    rows = [
        {"activity_date": "2026-12-20"},
        {"activity_date": "2026-12-21"},
        {"activity_date": "2026-12-21"},
    ]
    res = summarize_activity(rows, today=today, days=301)
    assert res["total"] == 3
    assert res["currentStreak"] == 2
    assert res["longestStreak"] == 2
    assert len(res["heatmap"]) == 301