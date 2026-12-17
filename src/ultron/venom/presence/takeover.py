"""VENOM Takeover — guided execution with explicit per-step state.

Stages of a session:
  PLANNED -> AWAITING_AUTH -> RUNNING -> VALIDATING -> COMPLETED
  may jump to FAILED or CANCELLED at any point.

Every transition fires a TAKEOVER_STAGE event so the UI stays honest:
the frontend never animates a step that hasn't been published.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Dict, List, Optional

from .bus import EventBus
from .contract import EventType, VenomEvent


class TakeoverPhase(str, Enum):
    PLANNED = "planned"
    AWAITING_AUTH = "awaiting_auth"
    RUNNING = "running"
    VALIDATING = "validating"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


_TERMINAL = {TakeoverPhase.COMPLETED, TakeoverPhase.FAILED, TakeoverPhase.CANCELLED}


_LEGAL: Dict[TakeoverPhase, frozenset] = {
    TakeoverPhase.PLANNED: frozenset({
        TakeoverPhase.AWAITING_AUTH, TakeoverPhase.RUNNING,
        TakeoverPhase.CANCELLED, TakeoverPhase.FAILED,
    }),
    TakeoverPhase.AWAITING_AUTH: frozenset({
        TakeoverPhase.RUNNING, TakeoverPhase.CANCELLED, TakeoverPhase.FAILED,
    }),
    TakeoverPhase.RUNNING: frozenset({
        TakeoverPhase.VALIDATING, TakeoverPhase.FAILED, TakeoverPhase.CANCELLED,
    }),
    TakeoverPhase.VALIDATING: frozenset({
        TakeoverPhase.COMPLETED, TakeoverPhase.FAILED, TakeoverPhase.CANCELLED,
    }),
    TakeoverPhase.COMPLETED: frozenset(),
    TakeoverPhase.FAILED: frozenset(),
    TakeoverPhase.CANCELLED: frozenset(),
}


@dataclass
class TakeoverSession:
    session_id: str
    objective: str
    plan_steps: List[str]
    phase: TakeoverPhase = TakeoverPhase.PLANNED
    current_step: int = 0
    notes: List[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: Optional[datetime] = None


class TakeoverCoordinator:
    def __init__(
        self,
        bus: EventBus,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._bus = bus
        self._now = now
        self._sessions: Dict[str, TakeoverSession] = {}

    def plan(self, objective: str, steps: List[str]) -> TakeoverSession:
        sid = uuid.uuid4().hex[:12]
        session = TakeoverSession(
            session_id=sid,
            objective=objective,
            plan_steps=list(steps),
        )
        self._sessions[sid] = session
        self._emit(session, note="planned")
        return session

    def transition(self, session_id: str, phase: TakeoverPhase, *, note: str = "") -> TakeoverSession:
        session = self._require(session_id)
        if phase is session.phase:
            return session
        if phase not in _LEGAL[session.phase]:
            raise ValueError(
                f"illegal takeover transition {session.phase.value} -> {phase.value}"
            )
        session.phase = phase
        if note:
            session.notes.append(note)
        if phase in _TERMINAL:
            session.finished_at = self._now()
        self._emit(session, note=note)
        return session

    def advance_step(self, session_id: str, *, note: str = "") -> TakeoverSession:
        session = self._require(session_id)
        if session.phase is not TakeoverPhase.RUNNING:
            raise ValueError("advance_step only valid while RUNNING")
        session.current_step = min(session.current_step + 1, len(session.plan_steps))
        if note:
            session.notes.append(note)
        self._emit(session, note=f"step:{session.current_step}")
        return session

    def session(self, session_id: str) -> TakeoverSession:
        return self._require(session_id)

    def sessions(self) -> List[TakeoverSession]:
        return list(self._sessions.values())

    def _require(self, sid: str) -> TakeoverSession:
        if sid not in self._sessions:
            raise KeyError(sid)
        return self._sessions[sid]

    def _emit(self, session: TakeoverSession, *, note: str) -> None:
        self._bus.publish(VenomEvent(
            type=EventType.TAKEOVER_STAGE,
            payload={
                "session_id": session.session_id,
                "phase": session.phase.value,
                "current_step": session.current_step,
                "total_steps": len(session.plan_steps),
                "objective": session.objective,
                "note": note,
            },
        ))
