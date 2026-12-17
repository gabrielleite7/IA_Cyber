"""Desktop Presence backend.

This package hosts the backend logic for the Venom Desktop Presence Engine:
the event bus, presence modes (Floating Orb / Symbiotic Island / Takeover),
VENOM Peek short-lived cards, VENOM Takeover coordination, and Mission
Control aggregation.

The frontend (Three.js/WebGL, Tauri 2 window management, shaders) lives in
`apps/venom-desktop/`. This package produces a strictly-typed event stream
the frontend consumes through the WebSocket surface defined in
`contract.py`.

Everything here is stdlib-only so the whole thing tests headless.
"""
from .contract import (
    EventEnvelope,
    VenomEvent,
    EventType,
    build_envelope,
)
from .modes import (
    PresenceMode,
    PresenceState,
    PresenceEngine,
)
from .peek import (
    PeekCard,
    PeekPriority,
    PeekShelf,
)
from .takeover import (
    TakeoverPhase,
    TakeoverSession,
    TakeoverCoordinator,
)
from .mission_control import (
    MissionControlBoard,
    MissionControlSnapshot,
)
from .bus import EventBus, Subscriber

__all__ = [
    "EventEnvelope",
    "VenomEvent",
    "EventType",
    "build_envelope",
    "PresenceMode",
    "PresenceState",
    "PresenceEngine",
    "PeekCard",
    "PeekPriority",
    "PeekShelf",
    "TakeoverPhase",
    "TakeoverSession",
    "TakeoverCoordinator",
    "MissionControlBoard",
    "MissionControlSnapshot",
    "EventBus",
    "Subscriber",
]
