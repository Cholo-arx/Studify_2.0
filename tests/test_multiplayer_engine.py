"""
Unit tests for Studify's in-memory multiplayer room manager.

Run with:
    pytest
"""

import pytest
from backend.multiplayer_engine import MultiplayerRoomManager


def test_room_lifecycle_and_live_strip():
    mgr = MultiplayerRoomManager()
    room = mgr.create_room(
        host_id=1,
        host_name="Matthew",
        title="ODE Midterm Review",
        course_name="Differential Equation",
        total_questions=2,
    )
    assert len(room.code) == 6
    assert room.status == "waiting"
    assert len(mgr.list_live_rooms()) == 1

    mgr.join_room(room.code, user_id=2, name="Ashly")
    assert len(room.players) == 2

    mgr.start_room(room.code, requester_id=1)
    assert room.status == "active"

    mgr.submit_answer(room.code, user_id=2, is_correct=True, points=120)
    mgr.submit_answer(room.code, user_id=1, is_correct=False, points=100)
    # Duplicate submission on same question should be ignored
    mgr.submit_answer(room.code, user_id=2, is_correct=True, points=120)

    board = room.leaderboard()
    assert board[0]["userId"] == 2
    assert board[0]["score"] == 120
    assert board[1]["userId"] == 1
    assert board[1]["score"] == 0

    mgr.advance_question(room.code, requester_id=1)
    mgr.advance_question(room.code, requester_id=1)
    assert room.status == "finished"
    assert mgr.list_live_rooms() == []


def test_host_handoff_and_room_cleanup():
    mgr = MultiplayerRoomManager()
    room = mgr.create_room(host_id=10, host_name="Host", title="DSA Blitz")
    mgr.join_room(room.code, user_id=20, name="Guest")

    updated = mgr.leave_room(room.code, user_id=10)
    assert updated is not None
    assert updated.host_id == 20

    assert mgr.leave_room(room.code, user_id=20) is None
    assert mgr.get_room(room.code) is None


def test_non_host_cannot_start_room():
    mgr = MultiplayerRoomManager()
    room = mgr.create_room(host_id=1, host_name="Host", title="Quiz")
    mgr.join_room(room.code, user_id=2, name="Guest")

    with pytest.raises(PermissionError):
        mgr.start_room(room.code, requester_id=2)