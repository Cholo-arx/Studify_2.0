"""
Unit tests for Studify's Python grade engine.

Run with:
    pytest
"""

from backend.grade_engine import (
    compute_course_grade,
    compute_gwa,
    parse_units,
    pct_to_grade,
    target_to_pct,
)


def test_pct_to_grade_boundaries():
    assert pct_to_grade(98) == "1.00"
    assert pct_to_grade(94) == "1.25"
    assert pct_to_grade(85) == "2.00"
    assert pct_to_grade(75) == "3.00"
    assert pct_to_grade(74.9) == "5.00"


def test_target_to_pct():
    assert target_to_pct(1.0) == 97.0
    assert target_to_pct(2.0) == 85.0
    assert target_to_pct(3.0) == 75.0


def test_parse_units():
    assert parse_units("3 units") == 3.0
    assert parse_units("1 unit") == 1.0
    assert parse_units(4) == 4.0
    assert parse_units("") == 0.0


def test_compute_course_grade_avg_and_total():
    comps = [
        {"n": "Quizzes", "w": 40, "m": "avg"},
        {"n": "Exams", "w": 60, "m": "total"},
    ]
    logs = [
        {"b": "Quizzes", "s": 18, "o": 20},  # 90%
        {"b": "Quizzes", "s": 8, "o": 10},   # 80% -> avg 85%
        {"b": "Exams", "s": 45, "o": 50},
        {"b": "Exams", "s": 45, "o": 50},    # total 90/100 = 90%
    ]
    res = compute_course_grade(comps, logs)
    assert res["totalWeight"] == 100.0
    assert res["weightWarning"] is False
    # 85 * 0.4 + 90 * 0.6 = 34 + 54 = 88
    assert res["currentPct"] == 88.0
    assert res["grade"] == "1.75"
    assert res["status"] == "Passing"


def test_compute_course_grade_empty_logs_and_weight_warning():
    comps = [{"n": "Quizzes", "w": 50, "m": "avg"}]
    res = compute_course_grade(comps, [])
    assert res["currentPct"] is None
    assert res["grade"] == ""
    assert res["status"] == "Not taken"
    assert res["weightWarning"] is True


def test_compute_course_grade_planner_needed():
    comps = [
        {"n": "Quizzes", "w": 50, "m": "avg"},
        {"n": "Finals", "w": 50, "m": "total"},
    ]
    logs = [{"b": "Quizzes", "s": 40, "o": 50}]  # 80% -> 40 pts earned
    res = compute_course_grade(comps, logs, target_grade=2.0)  # needs 85 total
    assert res["earned"] == 40.0
    assert res["remainingWeight"] == 50.0
    assert res["neededForTarget"] == 90.0
    assert res["neededForPass"] == 70.0


def test_compute_gwa():
    courses = [
        {"name": "DE", "units": "3 units", "grade": "1.50"},
        {"name": "DSA", "units": "4 units", "grade": "2.00"},
        {"name": "PE", "units": "2 units", "grade": ""},  # excluded
    ]
    # (1.50*3 + 2.00*4) / 7 = 12.5 / 7 = 1.7857 -> 1.79
    res = compute_gwa(courses)
    assert res["gwa"] == "1.79"
    assert res["totalUnits"] == 7.0
    assert res["countedCourses"] == 2


def test_compute_gwa_empty():
    res = compute_gwa([])
    assert res["gwa"] is None
    assert res["countedCourses"] == 0