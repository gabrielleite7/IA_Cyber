"""Context Awareness — Confidence-tagged situational model.

Wraps a plain mutable context dict with **confidence tagging**. Every
fact VENOM holds about the user's current situation is one of:

  * OBSERVED_FACT   — directly read from a tool, pollable
  * MEMORY          — recalled from persistent store
  * INFERENCE       — derived from other facts
  * HYPOTHESIS      — tentative; needs confirmation

Downstream reasoning MUST check confidence before acting; the dedicated
helpers here make that explicit.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Iterable, List, Optional, Tuple


class Confidence(str, Enum):
    OBSERVED_FACT = "observed_fact"
    MEMORY = "memory"
    INFERENCE = "inference"
    HYPOTHESIS = "hypothesis"


_CONFIDENCE_WEIGHT = {
    Confidence.OBSERVED_FACT: 1.0,
    Confidence.MEMORY: 0.75,
    Confidence.INFERENCE: 0.55,
    Confidence.HYPOTHESIS: 0.30,
}


@dataclass
class ContextFact:
    key: str
    value: Any
    confidence: Confidence
    source: str              # "poller:nmap" | "memory:supabase" | ...
    ts: float = 0.0
    supersedes: Optional[str] = None  # previous fact key


@dataclass
class AppContext:
    """A per-application context slice (Burp, Ghidra, Nmap, …)."""
    app: str
    facts: Dict[str, ContextFact] = field(default_factory=dict)

    def set(self, fact: ContextFact) -> None:
        self.facts[fact.key] = fact


class ContextAwareness:
    """Confidence-aware context store.

    Facts override previous facts only when the new confidence is at
    least equal to the previous one. The method ``promote`` is used
    when a hypothesis is confirmed (e.g., a scan verifies an assumed
    open port).
    """

    def __init__(self) -> None:
        self._global: Dict[str, ContextFact] = {}
        self._apps: Dict[str, AppContext] = {}

    def app(self, name: str) -> AppContext:
        if name not in self._apps:
            self._apps[name] = AppContext(app=name)
        return self._apps[name]

    def set(self, fact: ContextFact, app: Optional[str] = None) -> bool:
        """Insert or replace a fact. Returns True if accepted."""
        store = self._apps.setdefault(app, AppContext(app=app)).facts if app else self._global
        prev = store.get(fact.key)
        if prev is not None:
            if _CONFIDENCE_WEIGHT[fact.confidence] < _CONFIDENCE_WEIGHT[prev.confidence] \
                    and fact.ts <= prev.ts:
                return False
            fact.supersedes = fact.supersedes or prev.key
        store[fact.key] = fact
        return True

    def get(self, key: str, app: Optional[str] = None) -> Optional[ContextFact]:
        if app:
            return self._apps.get(app, AppContext(app=app)).facts.get(key)
        return self._global.get(key)

    def promote(
        self,
        key: str,
        new_confidence: Confidence,
        source: str,
        ts: float,
        app: Optional[str] = None,
    ) -> Optional[ContextFact]:
        """Increase the confidence of an existing fact; returns the new fact or None."""
        prev = self.get(key, app=app)
        if prev is None:
            return None
        if _CONFIDENCE_WEIGHT[new_confidence] < _CONFIDENCE_WEIGHT[prev.confidence]:
            return prev
        updated = ContextFact(
            key=key,
            value=prev.value,
            confidence=new_confidence,
            source=source,
            ts=ts,
            supersedes=prev.key,
        )
        self.set(updated, app=app)
        return updated

    def snapshot(self, app: Optional[str] = None) -> List[ContextFact]:
        if app:
            return list(self._apps.get(app, AppContext(app=app)).facts.values())
        return list(self._global.values())

    def weighted_confidence(self, keys: Iterable[str], app: Optional[str] = None) -> float:
        """Average confidence weight across the given keys (0.0 if none)."""
        weights: List[float] = []
        for k in keys:
            f = self.get(k, app=app)
            if f is not None:
                weights.append(_CONFIDENCE_WEIGHT[f.confidence])
        return sum(weights) / len(weights) if weights else 0.0
