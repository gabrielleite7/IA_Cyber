"""Presence mode state machine.

Modes:
  FLOATING_ORB    — default; small transparent window
  SYMBIOTIC_ISLAND — expanded panel
  TAKEOVER         — full-screen symbiotic takeover (rare, event-driven)
  HIDDEN           — the user explicitly hid Venom

Transitions emit a PRESENCE_MODE_CHANGED event via the injected bus.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Dict, Optional

from .bus import EventBus
from .contract import EventType, VenomEvent


class PresenceMode(str, Enum):
    FLOATING_ORB = "floating_orb"
    SYMBIOTIC_ISLAND = "symbiotic_island"
    TAKEOVER = "takeover"
    HIDDEN = "hidden"


_LEGAL: Dict[PresenceMode, frozenset] = {
    PresenceMode.FLOATING_ORB: frozenset({
        PresenceMode.SYMBIOTIC_ISLAND, PresenceMode.TAKEOVER, PresenceMode.HIDDEN,
    }),
    PresenceMode.SYMBIOTIC_ISLAND: frozenset({
        PresenceMode.FLOATING_ORB, PresenceMode.TAKEOVER, PresenceMode.HIDDEN,
    }),
    PresenceMode.TAKEOVER: frozenset({
        PresenceMode.FLOATING_ORB, PresenceMode.SYMBIOTIC_ISLAND,
    }),
    PresenceMode.HIDDEN: frozenset({PresenceMode.FLOATING_ORB}),
}


@dataclass
class PresenceState:
    mode: PresenceMode = PresenceMode.FLOATING_ORB
    position: tuple = (120, 120)        # px from top-left, UI persisted
    size: tuple = (160, 160)
    pinned: bool = False
    opacity: float = 0.95
    click_through: bool = False

    def as_dict(self) -> Dict[str, object]:
        d = asdict(self)
        d["mode"] = self.mode.value
        d["position"] = list(self.position)
        d["size"] = list(self.size)
        return d


class PresenceEngine:
    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._state = PresenceState()

    @property
    def state(self) -> PresenceState:
        return self._state

    def set_mode(self, mode: PresenceMode, *, reason: str = "user") -> PresenceState:
        if mode is self._state.mode:
            return self._state
        if mode not in _LEGAL[self._state.mode]:
            raise ValueError(
                f"illegal transition {self._state.mode.value} -> {mode.value}"
            )
        previous = self._state.mode
        self._state.mode = mode
        self._bus.publish(VenomEvent(
            type=EventType.PRESENCE_MODE_CHANGED,
            payload={
                "from": previous.value,
                "to": mode.value,
                "reason": reason,
            },
        ))
        return self._state

    def move(self, x: int, y: int) -> PresenceState:
        self._state.position = (int(x), int(y))
        return self._state

    def resize(self, w: int, h: int) -> PresenceState:
        if w <= 0 or h <= 0:
            raise ValueError("size must be positive")
        self._state.size = (int(w), int(h))
        return self._state

    def set_opacity(self, v: float) -> PresenceState:
        self._state.opacity = max(0.1, min(1.0, v))
        return self._state

    def toggle_click_through(self, on: bool) -> PresenceState:
        self._state.click_through = bool(on)
        return self._state

    def pin(self, on: bool) -> PresenceState:
        self._state.pinned = bool(on)
        return self._state
