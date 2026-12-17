"""Event bus for the VENOM CODE UI.

A minimal ordered pub/sub that the backend uses to stream what the
agent is doing. Decoupled from ``venom.presence.bus`` so CODE can run
standalone; the integration layer may bridge the two.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional


class EventKind(str, Enum):
    PLAN_CREATED = "plan.created"
    PLAN_UPDATED = "plan.updated"
    STEP_STARTED = "step.started"
    STEP_PROGRESS = "step.progress"
    STEP_COMPLETED = "step.completed"
    STEP_FAILED = "step.failed"
    TOOL_CALL = "tool.call"
    TOOL_RESULT = "tool.result"
    FILE_CHANGED = "file.changed"
    TEST_RUN = "test.run"
    TEST_RESULT = "test.result"
    ERROR = "error"
    DONE = "done"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class CodeEvent:
    kind: EventKind
    at: float
    payload: Dict[str, Any] = field(default_factory=dict)
    run_id: Optional[str] = None


Listener = Callable[[CodeEvent], None]


class EventBus:
    def __init__(self, *, clock: Callable[[], float] = time.time, capacity: int = 2048) -> None:
        self._clock = clock
        self._events: List[CodeEvent] = []
        self._listeners: List[Listener] = []
        self._capacity = capacity

    def publish(self, kind: EventKind, payload: Optional[Dict[str, Any]] = None, *, run_id: Optional[str] = None) -> CodeEvent:
        event = CodeEvent(kind=kind, at=self._clock(), payload=payload or {}, run_id=run_id)
        self._events.append(event)
        if len(self._events) > self._capacity:
            # trim oldest half to amortise cost
            self._events = self._events[-(self._capacity // 2):]
        for listener in list(self._listeners):
            listener(event)
        return event

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        self._listeners.append(listener)

        def unsubscribe() -> None:
            try:
                self._listeners.remove(listener)
            except ValueError:
                pass

        return unsubscribe

    def history(self, *, kind: Optional[EventKind] = None, run_id: Optional[str] = None) -> List[CodeEvent]:
        out = list(self._events)
        if kind is not None:
            out = [e for e in out if e.kind == kind]
        if run_id is not None:
            out = [e for e in out if e.run_id == run_id]
        return out

    def clear(self) -> None:
        self._events.clear()
