"""Mission Control — read-only aggregation board for the Symbiotic Island.

Pulls from existing systems (awareness snapshot, takeover sessions,
investigation findings) and returns a single structured snapshot the
frontend renders. Never mutates those systems.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Sequence

from ..awareness import Snapshot
from .takeover import TakeoverPhase, TakeoverSession


@dataclass
class MissionControlSnapshot:
    at: datetime
    objective: Optional[str]
    pending_tasks: List[str]
    active_agents: List[str]
    current_phase: Optional[str]
    targets: List[str]
    scope_authorised: bool
    running_sessions: List[Dict[str, object]]
    completed_sessions: List[Dict[str, object]]
    failed_sessions: List[Dict[str, object]]
    recent_notes: List[str]

    def as_dict(self) -> Dict[str, object]:
        d = asdict(self)
        d["at"] = self.at.isoformat()
        return d


class MissionControlBoard:
    def __init__(
        self,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._now = now

    def render(
        self,
        snapshot: Snapshot,
        takeover_sessions: Sequence[TakeoverSession],
        *,
        recent_notes: Sequence[str] = (),
    ) -> MissionControlSnapshot:
        running: List[Dict[str, object]] = []
        completed: List[Dict[str, object]] = []
        failed: List[Dict[str, object]] = []
        for session in takeover_sessions:
            summary = {
                "session_id": session.session_id,
                "objective": session.objective,
                "phase": session.phase.value,
                "current_step": session.current_step,
                "total_steps": len(session.plan_steps),
            }
            if session.phase is TakeoverPhase.COMPLETED:
                completed.append(summary)
            elif session.phase is TakeoverPhase.FAILED:
                failed.append(summary)
            else:
                running.append(summary)

        return MissionControlSnapshot(
            at=self._now(),
            objective=snapshot.objective,
            pending_tasks=list(snapshot.pending_tasks),
            active_agents=list(snapshot.agents.active),
            current_phase=snapshot.investigation.phase,
            targets=list(snapshot.investigation.targets),
            scope_authorised=snapshot.investigation.scope_authorised,
            running_sessions=running,
            completed_sessions=completed,
            failed_sessions=failed,
            recent_notes=list(recent_notes)[-16:],
        )
