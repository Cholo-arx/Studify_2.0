"""
Studify Backend – Academic Grade Engine

Pure-Python module for computing component averages, transmuted grades
(1.00–5.00 Philippine collegiate scale or percentage), target-grade planner
math, and unit-weighted GWA across completed courses.
"""

from typing import Any, Dict, List, Optional, Tuple


# Standard 1.00–5.00 transmutation table: (minimum percentage, grade string)
GRADE_SCALE: List[Tuple[float, str]] = [
    (97.0, "1.00"),
    (94.0, "1.25"),
    (91.0, "1.50"),
    (88.0, "1.75"),
    (85.0, "2.00"),
    (82.0, "2.25"),
    (79.0, "2.50"),
    (76.0, "2.75"),
    (75.0, "3.00"),
]


def pct_to_grade(pct: float) -> str:
    """Convert a percentage score (0–100) to the 1.00–5.00 grade scale."""
    for threshold, grade in GRADE_SCALE:
        if pct >= threshold:
            return grade
    return "5.00"


def target_to_pct(target_grade: float) -> float:
    """Return the minimum percentage required to achieve a target 1.00–3.00 grade."""
    v = float(target_grade)
    for threshold, grade in GRADE_SCALE:
        if v <= float(grade):
            return threshold
    return 75.0


def parse_units(units_val: Any) -> float:
    """Extract numeric unit count from values like '3 units', '3', or 3.0."""
    if isinstance(units_val, (int, float)):
        return max(0.0, float(units_val))
    parts = str(units_val or "").strip().split()
    if not parts:
        return 0.0
    try:
        return max(0.0, float(parts[0]))
    except ValueError:
        return 0.0


def compute_course_grade(
    comps: List[Dict[str, Any]],
    logs: List[Dict[str, Any]],
    scale: str = "1.0-5.0",
    pass_mark: float = 75.0,
    at_risk_margin: float = 5.0,
    target_grade: float = 2.0,
) -> Dict[str, Any]:
    """
    Compute weighted course performance and grade-planner projections.

    Each component supports:
      - n: name (str)
      - w: weight percentage (0–100)
      - m: mode ('avg' = average of item percentages, 'total' = sum(score)/sum(items))
    """
    earned = 0.0
    graded_weight = 0.0
    total_weight = 0.0
    component_results = []

    for comp in comps:
        name = str(comp.get("n") or "").strip()
        weight = max(0.0, min(100.0, float(comp.get("w") or 0.0)))
        mode = comp.get("m") or "avg"
        total_weight += weight

        items = [x for x in logs if x.get("b") == name and float(x.get("o") or 0) > 0]
        if not items:
            component_results.append(
                {
                    "name": name,
                    "weight": weight,
                    "mode": mode,
                    "average": None,
                    "earned": 0.0,
                }
            )
            continue

        if mode == "total":
            total_s = sum(float(x.get("s") or 0.0) for x in items)
            total_o = sum(float(x.get("o") or 0.0) for x in items)
            avg = (total_s / total_o) * 100.0 if total_o > 0 else 0.0
        else:
            avg = sum(
                (float(x.get("s") or 0.0) / float(x.get("o") or 1.0)) * 100.0
                for x in items
            ) / len(items)

        comp_earned = (avg * weight) / 100.0
        earned += comp_earned
        graded_weight += weight
        component_results.append(
            {
                "name": name,
                "weight": weight,
                "mode": mode,
                "average": round(avg, 2),
                "earned": round(comp_earned, 2),
            }
        )

    current_pct: Optional[float] = (
        round((earned / graded_weight) * 100.0, 2) if graded_weight > 0 else None
    )
    remaining_weight = max(0.0, 100.0 - graded_weight)
    best_possible = round(earned + remaining_weight, 2)

    target_pct = pass_mark if scale == "pct" else target_to_pct(target_grade)
    needed_for_target: Optional[float] = (
        round(((target_pct - earned) / remaining_weight) * 100.0, 2)
        if remaining_weight > 0
        else None
    )
    needed_for_pass: Optional[float] = (
        round(((pass_mark - earned) / remaining_weight) * 100.0, 2)
        if remaining_weight > 0
        else None
    )

    if current_pct is None:
        status = "Not taken"
        grade = ""
    else:
        grade = pct_to_grade(current_pct)
        if current_pct >= pass_mark + at_risk_margin:
            status = "Passing"
        elif current_pct >= pass_mark:
            status = "Passing"
        else:
            status = "Failing"

    return {
        "components": component_results,
        "earned": round(earned, 2),
        "gradedWeight": round(graded_weight, 2),
        "totalWeight": round(total_weight, 2),
        "weightWarning": round(total_weight, 2) != 100.0,
        "remainingWeight": round(remaining_weight, 2),
        "currentPct": current_pct,
        "grade": grade,
        "status": status,
        "bestPossiblePct": best_possible,
        "bestPossibleGrade": pct_to_grade(best_possible),
        "neededForTarget": needed_for_target,
        "neededForPass": needed_for_pass,
    }


def compute_gwa(courses: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Calculate the unit-weighted General Weighted Average (GWA) across courses
    that have a valid numeric transmuted grade (1.00–5.00).
    """
    weighted_sum = 0.0
    total_units = 0.0
    counted = 0

    for course in courses:
        grade_str = str(course.get("grade") or "").strip()
        if not grade_str:
            continue
        try:
            grade_val = float(grade_str)
        except ValueError:
            continue

        units = parse_units(course.get("units"))
        if units <= 0:
            continue

        weighted_sum += grade_val * units
        total_units += units
        counted += 1

    gwa = round(weighted_sum / total_units, 2) if total_units > 0 else None
    return {
        "gwa": f"{gwa:.2f}" if gwa is not None else None,
        "totalUnits": total_units,
        "countedCourses": counted,
    }