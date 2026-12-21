"""
Unit tests for Studify's OCR / rule-based generation pipeline.

Run with:
    pytest
"""

from backend.materials_pipeline import (
    build_storage_key,
    create_presigned_upload,
    extract_term_definitions,
    generate_flashcards,
    generate_quiz_questions,
)


def test_build_storage_key_sanitizes_filename():
    key = build_storage_key(7, "Lecture 1: Intro (Final).pdf")
    assert key.startswith("users/7/")
    assert key.endswith("Lecture_1_Intro_Final_.pdf")


def test_presign_falls_back_to_local_without_r2_env(monkeypatch):
    monkeypatch.delenv("R2_BUCKET", raising=False)
    res = create_presigned_upload("users/1/test.pdf")
    assert res["mode"] == "local"
    assert res["uploadUrl"] is None


def test_extract_term_definitions_and_generate_cards():
    notes = """
    - Integrating factor: A multiplier that makes a first-order linear ODE exact.
    - Homogeneous equation: A differential equation whose right-hand side is zero.
    - Order of an ODE: Highest derivative present in the equation.
    - Separable equation: Can be written as f(y)dy = g(x)dx.
    """
    pairs = extract_term_definitions(notes)
    assert len(pairs) == 4
    assert pairs[0][0] == "Integrating factor"

    cards = generate_flashcards(notes)
    assert len(cards) == 4
    assert cards[0]["front"] == "Integrating factor"

    quiz = generate_quiz_questions(notes)
    assert len(quiz) == 4
    assert len(quiz[0]["options"]) == 4
    assert quiz[0]["options"][quiz[0]["correctIndex"]] == "Integrating factor"