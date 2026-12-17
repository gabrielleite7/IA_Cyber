"""Uncertainty management.

Tracks every piece of evidence underlying a solution as one of:
  FACT        — verified by the system itself (test passed, file read)
  ASSUMPTION  — reasonable but not verified in this session
  HYPOTHESIS  — guessed, needs validation
  UNKNOWN     — explicitly flagged as missing

Rules the orchestrator enforces:
  * A fact must carry a source (command, URL, memory id).
  * A response that relies on >0 HYPOTHESIS / UNKNOWN items MUST say so.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Dict, Iterable, List, Optional


class EvidenceKind(str, Enum):
    FACT = "fact"
    ASSUMPTION = "assumption"
    HYPOTHESIS = "hypothesis"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class EvidenceItem:
    key: str
    kind: EvidenceKind
    statement: str
    source: Optional[str] = None
    at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class UncertaintyLedger:
    def __init__(self) -> None:
        self._items: Dict[str, EvidenceItem] = {}

    def record(self, item: EvidenceItem) -> EvidenceItem:
        if item.kind is EvidenceKind.FACT and not item.source:
            raise ValueError("FACT requires a source")
        self._items[item.key] = item
        return item

    def promote(self, key: str, *, source: str) -> Optional[EvidenceItem]:
        existing = self._items.get(key)
        if existing is None:
            return None
        promoted = EvidenceItem(
            key=key,
            kind=EvidenceKind.FACT,
            statement=existing.statement,
            source=source,
        )
        self._items[key] = promoted
        return promoted

    def get(self, key: str) -> Optional[EvidenceItem]:
        return self._items.get(key)

    def by_kind(self, kind: EvidenceKind) -> List[EvidenceItem]:
        return [i for i in self._items.values() if i.kind is kind]

    def has_uncertain(self) -> bool:
        return any(i.kind in (EvidenceKind.HYPOTHESIS, EvidenceKind.UNKNOWN)
                   for i in self._items.values())

    def summary(self) -> Dict[str, int]:
        counts = {k.value: 0 for k in EvidenceKind}
        for i in self._items.values():
            counts[i.kind.value] += 1
        return counts

    def disclose(self) -> str:
        """Human-readable disclosure the orchestrator appends to responses
        that aren't fully grounded in FACTs."""
        if not self.has_uncertain():
            return ""
        lines = ["Observação sobre incertezas:"]
        for i in self.by_kind(EvidenceKind.HYPOTHESIS):
            lines.append(f"- Hipótese: {i.statement}")
        for i in self.by_kind(EvidenceKind.UNKNOWN):
            lines.append(f"- Desconhecido: {i.statement}")
        return "\n".join(lines)
