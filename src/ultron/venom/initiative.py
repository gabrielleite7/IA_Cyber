"""Autonomous Initiative Engine.

Observes awareness snapshots, pending tasks, newly ingested knowledge and
recurring errors; proposes useful interrupts, each gated by the same
deterministic rules the ProactiveEngine uses (dedup -> threshold -> quiet
hours -> cooldown).

Reuses ProactiveEngine for the gates; adds opportunity discovery logic.
"""
from __future__ import annotations

import hashlib
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from .awareness import Snapshot
from .proactive import Opportunity as ProactiveOpportunity
from .proactive import ProactiveEngine, Signal


class OpportunityKind(str, Enum):
    NEW_INTEL = "new_intel"
    RECURRING_ERROR = "recurring_error"
    WORKFLOW_IMPROVEMENT = "workflow_improvement"
    LEARNING_EXERCISE = "learning_exercise"
    REPORT_READY = "report_ready"
    TASK_RESUME = "task_resume"
    STALE_INVESTIGATION = "stale_investigation"


@dataclass(frozen=True)
class Opportunity:
    kind: OpportunityKind
    topic: str
    message: str
    importance: float
    evidence: str


class InitiativeEngine:
    def __init__(
        self,
        proactive: ProactiveEngine,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._proactive = proactive
        self._now = now

    # ---- discovery ----------------------------------------------------

    def scan(
        self,
        *,
        snapshot: Snapshot,
        terminal_errors: Sequence[str] = (),
        newly_ingested_topics: Sequence[str] = (),
        pending_tasks: Sequence[str] = (),
        stale_investigation_hours: int = 2,
    ) -> List[Opportunity]:
        opps: List[Opportunity] = []

        # 1. recurring errors
        counts = Counter(terminal_errors)
        for error, count in counts.most_common():
            if count >= 3:
                opps.append(Opportunity(
                    kind=OpportunityKind.RECURRING_ERROR,
                    topic=f"error:{_short(error)}",
                    message=f"Erro recorrente observado {count}x: {error}. Posso pesquisar causas.",
                    importance=min(1.0, 0.4 + 0.1 * count),
                    evidence=f"{count} ocorrências no histórico recente",
                ))

        # 2. new intel on topics the user cares about
        objective_terms = _terms(snapshot.objective or "")
        active_terms = set(_terms(" ".join(snapshot.investigation.targets)))
        for topic in newly_ingested_topics:
            topic_terms = set(_terms(topic))
            if topic_terms & objective_terms or topic_terms & active_terms:
                opps.append(Opportunity(
                    kind=OpportunityKind.NEW_INTEL,
                    topic=f"intel:{topic}",
                    message=f"Nova informação indexada sobre {topic} — quer um resumo?",
                    importance=0.6,
                    evidence="novo item no VCKI relacionado ao objetivo atual",
                ))

        # 3. stale investigation
        if snapshot.investigation.phase and snapshot.investigation.targets:
            age_hours = (self._now() - snapshot.at).total_seconds() / 3600.0
            if age_hours >= stale_investigation_hours:
                opps.append(Opportunity(
                    kind=OpportunityKind.STALE_INVESTIGATION,
                    topic=f"stale:{snapshot.investigation.phase}",
                    message=(
                        f"Investigação em {snapshot.investigation.phase} parada há "
                        f"{int(age_hours)}h. Quer retomar?"
                    ),
                    importance=0.5,
                    evidence=f"snapshot sem evento há {int(age_hours)}h",
                ))

        # 4. pending tasks
        for task in pending_tasks:
            opps.append(Opportunity(
                kind=OpportunityKind.TASK_RESUME,
                topic=f"task:{_short(task)}",
                message=f"Tarefa pendente: {task}. Posso retomar.",
                importance=0.55,
                evidence="tarefa não concluída no snapshot",
            ))

        # 5. report-ready
        if snapshot.investigation.phase and len(snapshot.investigation.targets) >= 1:
            opps.append(Opportunity(
                kind=OpportunityKind.REPORT_READY,
                topic=f"report:{snapshot.investigation.phase}",
                message="Posso preparar um relatório parcial da investigação.",
                importance=0.45,
                evidence="investigação ativa com alvos conhecidos",
            ))

        opps.sort(key=lambda o: o.importance, reverse=True)
        return opps

    # ---- gating -------------------------------------------------------

    def propose(self, opp: Opportunity) -> ProactiveOpportunity:
        signal = Signal(
            source="initiative",
            topic=opp.topic,
            score=opp.importance,
            evidence=opp.evidence,
            at=time.time(),
        )
        return self._proactive.consider(signal)


def _terms(text: str) -> set:
    return {t for t in text.lower().replace(",", " ").split() if len(t) >= 3}


def _short(text: str, maxlen: int = 40) -> str:
    text = text.strip().replace("\n", " ")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]
    return (text[:maxlen] + "…") if len(text) > maxlen else text or digest
