"""
Studify Backend – In-Memory Multiplayer Room Manager

Pure-Python engine managing live multiplayer quiz rooms, player rosters,
real-time question progression, answer locking, live leaderboards, and the
"Live Now" strip without requiring an external message broker.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import threading
from typing import Any, Dict, List, Optional

from backend.exp_engine import generate_invite_code


@dataclass
class RoomPlayer:
    user_id: int
    name: str
    score: int = 0
    answered_current: bool = False
    last_correct: Optional[bool] = None


@dataclass
class MultiplayerRoom:
    code: str
    host_id: int
    deck_id: Optional[int]
    title: str
    course_name: str = ""
    difficulty: int = 1
    max_players: int = 8
    status: str = "waiting"  # waiting | active | finished
    current_question: int = 0
    total_questions: int = 0
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    players: Dict[int, RoomPlayer] = field(default_factory=dict)

    def to_summary(self) -> Dict[str, Any]:
        """Lightweight payload for the 'Live Now' strip."""
        return {
            "code": self.code,
            "hostId": self.host_id,
            "deckId": self.deck_id,
            "title": self.title,
            "courseName": self.course_name,
            "difficulty": self.difficulty,
            "status": self.status,
            "playerCount": len(self.players),
            "maxPlayers": self.max_players,
            "currentQuestion": self.current_question,
            "totalQuestions": self.total_questions,
            "createdAt": self.created_at,
        }

    def leaderboard(self) -> List[Dict[str, Any]]:
        """Return players sorted by score descending, then name ascending."""
        ranked = sorted(
            self.players.values(),
            key=lambda p: (-p.score, p.name.lower()),
        )
        return [
            {
                "rank": idx + 1,
                "userId": p.user_id,
                "name": p.name,
                "score": p.score,
                "answeredCurrent": p.answered_current,
                "lastCorrect": p.last_correct,
            }
            for idx, p in enumerate(ranked)
        ]

    def to_detail(self) -> Dict[str, Any]:
        return {**self.to_summary(), "players": self.leaderboard()}


class MultiplayerRoomManager:
    """Thread-safe in-memory registry for active multiplayer quiz rooms."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rooms: Dict[str, MultiplayerRoom] = {}

    def _new_code(self) -> str:
        code = generate_invite_code(6)
        while code in self._rooms:
            code = generate_invite_code(6)
        return code

    def create_room(
        self,
        host_id: int,
        host_name: str,
        title: str,
        deck_id: Optional[int] = None,
        course_name: str = "",
        difficulty: int = 1,
        max_players: int = 8,
        total_questions: int = 0,
    ) -> MultiplayerRoom:
        with self._lock:
            code = self._new_code()
            room = MultiplayerRoom(
                code=code,
                host_id=host_id,
                deck_id=deck_id,
                title=title.strip() or "Live Quiz",
                course_name=course_name.strip(),
                difficulty=max(0, min(2, int(difficulty))),
                max_players=max(2, min(32, int(max_players))),
                total_questions=max(0, int(total_questions)),
            )
            room.players[host_id] = RoomPlayer(user_id=host_id, name=host_name)
            self._rooms[code] = room
            return room

    def get_room(self, code: str) -> Optional[MultiplayerRoom]:
        with self._lock:
            return self._rooms.get(str(code or "").strip().upper())

    def list_live_rooms(self) -> List[Dict[str, Any]]:
        """Return all waiting/active rooms for the Live Now strip."""
        with self._lock:
            live = [
                r.to_summary()
                for r in self._rooms.values()
                if r.status in ("waiting", "active")
            ]
            return sorted(live, key=lambda r: r["createdAt"], reverse=True)

    def join_room(self, code: str, user_id: int, name: str) -> MultiplayerRoom:
        key = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(key)
            if room is None:
                raise KeyError("Room not found.")
            if room.status == "finished":
                raise ValueError("This room has already finished.")
            if user_id not in room.players and len(room.players) >= room.max_players:
                raise ValueError("Room is full.")
            if user_id not in room.players:
                room.players[user_id] = RoomPlayer(user_id=user_id, name=name)
            return room

    def leave_room(self, code: str, user_id: int) -> Optional[MultiplayerRoom]:
        key = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(key)
            if room is None:
                return None
            room.players.pop(user_id, None)
            if not room.players:
                del self._rooms[key]
                return None
            if room.host_id == user_id:
                room.host_id = next(iter(room.players.keys()))
            return room

    def start_room(self, code: str, requester_id: int) -> MultiplayerRoom:
        key = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(key)
            if room is None:
                raise KeyError("Room not found.")
            if room.host_id != requester_id:
                raise PermissionError("Only the host can start the game.")
            room.status = "active"
            room.current_question = 0
            for p in room.players.values():
                p.score = 0
                p.answered_current = False
                p.last_correct = None
            return room

    def submit_answer(
        self,
        code: str,
        user_id: int,
        is_correct: bool,
        points: int = 100,
    ) -> MultiplayerRoom:
        key = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(key)
            if room is None:
                raise KeyError("Room not found.")
            if room.status != "active":
                raise ValueError("Room is not currently active.")
            player = room.players.get(user_id)
            if player is None:
                raise PermissionError("Join the room before answering.")
            if not player.answered_current:
                player.answered_current = True
                player.last_correct = bool(is_correct)
                if is_correct:
                    player.score += max(0, int(points))
            return room

    def advance_question(self, code: str, requester_id: int) -> MultiplayerRoom:
        key = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(key)
            if room is None:
                raise KeyError("Room not found.")
            if room.host_id != requester_id:
                raise PermissionError("Only the host can advance the room.")
            room.current_question += 1
            for p in room.players.values():
                p.answered_current = False
                p.last_correct = None
            if room.total_questions > 0 and room.current_question >= room.total_questions:
                room.status = "finished"
            return room


# Shared singleton instance used by routes and Socket.IO handlers
room_manager = MultiplayerRoomManager()