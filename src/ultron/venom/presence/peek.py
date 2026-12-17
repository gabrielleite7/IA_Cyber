"""VENOM Peek — short-lived informational cards that emerge from the Orb.

Rules:
  * Each card has a TTL; expired cards drop on the next tick.
  * A card can be pinned, which disables TTL.
  * The shelf keeps at most N cards; the oldest unpinned is evicted.
  * Shown and dismissed events are published through the bus.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional

from .bus import EventBus
from .contract import EventType, VenomEvent


class PeekPriority(str, Enum):
    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ALERT = "alert"


@dataclass
class PeekCard:
    card_id: str
    title: str
    body: str
    priority: PeekPriority
    issued_at: float
    ttl_s: float
    pinned: bool = False

    def is_alive(self, now: float) -> bool:
        if self.pinned:
            return True
        return (now - self.issued_at) < self.ttl_s


class PeekShelf:
    def __init__(
        self,
        bus: EventBus,
        *,
        max_cards: int = 5,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._bus = bus
        self._cards: Dict[str, PeekCard] = {}
        self._max = max_cards
        self._now = now

    def show(
        self,
        *,
        title: str,
        body: str,
        priority: PeekPriority = PeekPriority.INFO,
        ttl_s: float = 8.0,
    ) -> PeekCard:
        card = PeekCard(
            card_id=uuid.uuid4().hex[:12],
            title=title,
            body=body,
            priority=priority,
            issued_at=self._now(),
            ttl_s=ttl_s,
        )
        self._cards[card.card_id] = card
        self._evict_if_full()
        self._bus.publish(VenomEvent(
            type=EventType.PEEK_SHOWN,
            payload={
                "card_id": card.card_id,
                "title": title,
                "body": body,
                "priority": priority.value,
                "ttl_s": ttl_s,
            },
        ))
        return card

    def pin(self, card_id: str) -> Optional[PeekCard]:
        card = self._cards.get(card_id)
        if card is None:
            return None
        card.pinned = True
        return card

    def dismiss(self, card_id: str, *, reason: str = "user") -> bool:
        card = self._cards.pop(card_id, None)
        if card is None:
            return False
        self._bus.publish(VenomEvent(
            type=EventType.PEEK_DISMISSED,
            payload={"card_id": card_id, "reason": reason},
        ))
        return True

    def tick(self) -> List[str]:
        now = self._now()
        dismissed: List[str] = []
        for card_id, card in list(self._cards.items()):
            if not card.is_alive(now):
                self.dismiss(card_id, reason="expired")
                dismissed.append(card_id)
        return dismissed

    def alive(self) -> List[PeekCard]:
        now = self._now()
        return [c for c in self._cards.values() if c.is_alive(now)]

    def _evict_if_full(self) -> None:
        if len(self._cards) <= self._max:
            return
        # Evict oldest unpinned
        oldest = min(
            (c for c in self._cards.values() if not c.pinned),
            key=lambda c: c.issued_at,
            default=None,
        )
        if oldest is not None:
            self.dismiss(oldest.card_id, reason="evicted")
