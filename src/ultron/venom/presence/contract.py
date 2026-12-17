"""WebSocket event contract between VENOM backend and desktop frontend.

Rules:
  * Every event has a versioned envelope.
  * Every event has a typed payload (plain dict here; the TS side mirrors).
  * The backend NEVER includes credentials or sensitive strings in payloads.
  * Clients MUST verify envelope.schema and envelope.sequence to detect drops.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Dict


SCHEMA_VERSION = "1.0.0"


class EventType(str, Enum):
    STATE_CHANGED = "venom.state.changed"
    VOICE_STARTED = "venom.voice.started"
    VOICE_FINISHED = "venom.voice.finished"
    TASK_STARTED = "venom.task.started"
    TASK_PROGRESS = "venom.task.progress"
    TASK_COMPLETED = "venom.task.completed"
    TASK_FAILED = "venom.task.failed"
    INVESTIGATION_UPDATED = "venom.investigation.updated"
    PROACTIVE_NOTIFICATION = "venom.proactive.notification"
    DESKTOP_CONTEXT_CHANGED = "venom.desktop.context.changed"
    PEEK_SHOWN = "venom.peek.shown"
    PEEK_DISMISSED = "venom.peek.dismissed"
    PRESENCE_MODE_CHANGED = "venom.presence.mode.changed"
    TAKEOVER_STAGE = "venom.takeover.stage"


@dataclass(frozen=True)
class VenomEvent:
    type: EventType
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EventEnvelope:
    schema: str
    sequence: int
    event: VenomEvent
    at: float
    id: str

    def to_json(self) -> str:
        return json.dumps({
            "schema": self.schema,
            "sequence": self.sequence,
            "id": self.id,
            "at": self.at,
            "type": self.event.type.value,
            "payload": self.event.payload,
        }, ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def from_json(cls, data: str) -> "EventEnvelope":
        obj = json.loads(data)
        return cls(
            schema=obj["schema"],
            sequence=int(obj["sequence"]),
            id=str(obj["id"]),
            at=float(obj["at"]),
            event=VenomEvent(type=EventType(obj["type"]), payload=dict(obj.get("payload") or {})),
        )


def build_envelope(sequence: int, event: VenomEvent, *, at: float | None = None) -> EventEnvelope:
    return EventEnvelope(
        schema=SCHEMA_VERSION,
        sequence=sequence,
        event=event,
        at=at if at is not None else time.time(),
        id=uuid.uuid4().hex,
    )
