"""In-process typed event bus.

Backed by an asyncio-free design so tests run synchronously. The real
frontend delivery adapter (FastAPI WebSocket, SSE) wraps this bus and pumps
envelopes to clients. Subscribers are plain callables.

Also provides a bounded replay buffer so a client that reconnects can ask
for events since the last sequence it saw.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, List, Optional

from .contract import EventEnvelope, VenomEvent, build_envelope


Subscriber = Callable[[EventEnvelope], None]


class EventBus:
    def __init__(self, *, replay_size: int = 256) -> None:
        self._subs: List[Subscriber] = []
        self._replay: Deque[EventEnvelope] = deque(maxlen=replay_size)
        self._sequence = 0

    # ---- subscribe ----------------------------------------------------

    def subscribe(self, sub: Subscriber) -> Callable[[], None]:
        self._subs.append(sub)

        def _unsub() -> None:
            try:
                self._subs.remove(sub)
            except ValueError:
                pass

        return _unsub

    # ---- publish ------------------------------------------------------

    def publish(self, event: VenomEvent) -> EventEnvelope:
        self._sequence += 1
        envelope = build_envelope(self._sequence, event)
        self._replay.append(envelope)
        for sub in list(self._subs):
            try:
                sub(envelope)
            except Exception:  # pragma: no cover - defensive; a bad client must not stop others
                continue
        return envelope

    # ---- replay -------------------------------------------------------

    def since(self, sequence: int) -> List[EventEnvelope]:
        return [e for e in self._replay if e.sequence > sequence]

    @property
    def sequence(self) -> int:
        return self._sequence
