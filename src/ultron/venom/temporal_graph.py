"""Temporal knowledge graph.

Pattern inspired by Graphiti: every fact is bitemporal — it has a valid-time
window (when the fact is true in the world) and a transaction-time stamp
(when VENOM learned it). A later observation does not erase older facts;
it supersedes them by closing the valid-time of the previous one.

Entities and relationships both carry provenance (source URL, retrieval
time) so the agent can always answer "where did I learn this".

Implemented with stdlib — no networkx dependency — because the agent only
ever needs 1-hop and 2-hop retrieval.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple


class EntityKind(str, Enum):
    PERSON = "person"
    TOOL = "tool"
    CVE = "cve"
    ATTACK_TECHNIQUE = "attack_technique"
    HOST = "host"
    DOMAIN = "domain"
    CONCEPT = "concept"
    FILE = "file"
    COMMAND = "command"


@dataclass(frozen=True)
class Provenance:
    source: str
    observed_at: datetime
    confidence: float = 0.75


@dataclass(frozen=True)
class Entity:
    entity_id: str
    kind: EntityKind
    label: str
    provenance: Provenance


@dataclass
class Fact:
    fact_id: str
    subject_id: str
    predicate: str
    object_id: str
    valid_from: datetime
    valid_until: Optional[datetime]       # None = still valid
    recorded_at: datetime
    provenance: Provenance
    superseded_by: Optional[str] = None


def _entity_id(kind: EntityKind, label: str) -> str:
    return hashlib.sha256(f"{kind.value}|{label.lower()}".encode()).hexdigest()[:14]


def _fact_id(subj: str, pred: str, obj: str, valid_from: datetime) -> str:
    key = f"{subj}|{pred}|{obj}|{valid_from.isoformat()}"
    return hashlib.sha256(key.encode()).hexdigest()[:16]


class TemporalKnowledgeGraph:
    def __init__(
        self,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._now = now
        self._entities: Dict[str, Entity] = {}
        self._facts: Dict[str, Fact] = {}
        # Indexes
        self._by_subj: Dict[str, Set[str]] = defaultdict(set)
        self._by_obj: Dict[str, Set[str]] = defaultdict(set)
        self._by_pred: Dict[str, Set[str]] = defaultdict(set)

    # ---- entities --------------------------------------------------

    def upsert_entity(self, kind: EntityKind, label: str, provenance: Provenance) -> Entity:
        eid = _entity_id(kind, label)
        existing = self._entities.get(eid)
        if existing is not None:
            # Keep older provenance if higher confidence.
            if provenance.confidence > existing.provenance.confidence:
                self._entities[eid] = Entity(eid, kind, label, provenance)
            return self._entities[eid]
        entity = Entity(entity_id=eid, kind=kind, label=label, provenance=provenance)
        self._entities[eid] = entity
        return entity

    def entity(self, entity_id: str) -> Optional[Entity]:
        return self._entities.get(entity_id)

    def find_entity(self, kind: EntityKind, label: str) -> Optional[Entity]:
        return self._entities.get(_entity_id(kind, label))

    # ---- facts -----------------------------------------------------

    def record_fact(
        self,
        subject: Entity,
        predicate: str,
        object_: Entity,
        *,
        provenance: Provenance,
        valid_from: Optional[datetime] = None,
    ) -> Fact:
        if subject.entity_id not in self._entities:
            raise KeyError("subject not registered")
        if object_.entity_id not in self._entities:
            raise KeyError("object not registered")
        now = self._now()
        vf = valid_from or now
        fid = _fact_id(subject.entity_id, predicate, object_.entity_id, vf)
        # Supersede the most recent active fact for the same (s, p, o) triple.
        for existing_id in list(self._by_subj[subject.entity_id]):
            prev = self._facts[existing_id]
            if (
                prev.predicate == predicate
                and prev.object_id == object_.entity_id
                and prev.valid_until is None
                and prev.fact_id != fid
            ):
                prev.valid_until = vf
                prev.superseded_by = fid
        fact = Fact(
            fact_id=fid,
            subject_id=subject.entity_id,
            predicate=predicate,
            object_id=object_.entity_id,
            valid_from=vf,
            valid_until=None,
            recorded_at=now,
            provenance=provenance,
        )
        self._facts[fid] = fact
        self._by_subj[subject.entity_id].add(fid)
        self._by_obj[object_.entity_id].add(fid)
        self._by_pred[predicate].add(fid)
        return fact

    def retract_fact(self, fact_id: str, *, at: Optional[datetime] = None) -> Optional[Fact]:
        fact = self._facts.get(fact_id)
        if fact is None or fact.valid_until is not None:
            return fact
        fact.valid_until = at or self._now()
        return fact

    # ---- retrieval -------------------------------------------------

    def facts_about(
        self,
        entity_id: str,
        *,
        predicate: Optional[str] = None,
        active_at: Optional[datetime] = None,
    ) -> List[Fact]:
        active_at = active_at or self._now()
        hits: List[Fact] = []
        for fid in self._by_subj.get(entity_id, set()) | self._by_obj.get(entity_id, set()):
            fact = self._facts[fid]
            if predicate is not None and fact.predicate != predicate:
                continue
            if fact.valid_from > active_at:
                continue
            if fact.valid_until is not None and fact.valid_until <= active_at:
                continue
            hits.append(fact)
        hits.sort(key=lambda f: f.recorded_at, reverse=True)
        return hits

    def neighbours(
        self,
        entity_id: str,
        *,
        depth: int = 1,
        active_at: Optional[datetime] = None,
    ) -> List[Entity]:
        if depth < 1:
            return []
        active_at = active_at or self._now()
        seen: Set[str] = {entity_id}
        frontier: Set[str] = {entity_id}
        for _ in range(depth):
            next_frontier: Set[str] = set()
            for eid in frontier:
                for fid in self._by_subj.get(eid, set()) | self._by_obj.get(eid, set()):
                    fact = self._facts[fid]
                    if fact.valid_from > active_at:
                        continue
                    if fact.valid_until is not None and fact.valid_until <= active_at:
                        continue
                    other = fact.object_id if fact.subject_id == eid else fact.subject_id
                    if other not in seen:
                        seen.add(other)
                        next_frontier.add(other)
            frontier = next_frontier
        return [self._entities[e] for e in seen if e != entity_id]

    def fact(self, fact_id: str) -> Optional[Fact]:
        return self._facts.get(fact_id)

    # ---- introspection --------------------------------------------

    def stats(self) -> Dict[str, int]:
        active = sum(1 for f in self._facts.values() if f.valid_until is None)
        return {
            "entities": len(self._entities),
            "facts_total": len(self._facts),
            "facts_active": active,
            "facts_superseded": sum(1 for f in self._facts.values() if f.superseded_by),
        }
