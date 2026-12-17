"""Internal Curiosity Engine — bounded knowledge-gap exploration.

Scores candidate curiosities on six axes and spawns bounded explorations
within a resource budget. Always respects quiet hours and cooldown.

A Curiosity is NOT a user-visible proactive notification — that's the
Initiative Engine's job. Curiosities feed future research the agent does
on its own time (e.g., reading an NVD advisory it hasn't ingested yet).
"""
from __future__ import annotations

import hashlib
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, time as dtime, timezone, timedelta
from enum import Enum
from typing import Callable, Deque, Dict, Iterable, List, Optional, Sequence, Tuple


class GapKind(str, Enum):
    UNFAMILIAR_TECH = "unfamiliar_tech"
    RECURRING_PROBLEM = "recurring_problem"
    OUTDATED_TOOL = "outdated_tool"
    MISSING_EVIDENCE = "missing_evidence"
    CONTRADICTION = "contradiction"
    SECURITY_UPDATE = "security_update"
    WORKFLOW_IMPROVEMENT = "workflow_improvement"
    PRACTICE = "practice_exercise"


@dataclass(frozen=True)
class KnowledgeGap:
    gap_id: str
    kind: GapKind
    topic: str
    evidence: str
    detected_at: datetime


@dataclass
class CuriosityScore:
    relevance: float        # to current objectives
    usefulness: float       # expected payoff
    gap_size: float         # how little we currently know
    urgency: float          # time sensitivity
    confidence: float       # certainty about the gap itself
    resource_cost: float    # higher = worse
    total: float = 0.0

    def compute(self) -> float:
        # Weighted sum; resource_cost subtracts.
        raw = (
            0.25 * self.relevance
            + 0.20 * self.usefulness
            + 0.15 * self.gap_size
            + 0.15 * self.urgency
            + 0.10 * self.confidence
            - 0.15 * self.resource_cost
        )
        self.total = max(0.0, min(1.0, raw))
        return self.total


@dataclass
class ExplorationBudget:
    max_concurrent: int = 2
    max_duration_s: float = 180.0
    max_per_day: int = 20


@dataclass
class QuietWindow:
    start: dtime                     # local time
    end: dtime

    def contains(self, moment: datetime) -> bool:
        t = moment.timetz()
        if self.start <= self.end:
            return self.start <= t.replace(tzinfo=None) < self.end
        return t.replace(tzinfo=None) >= self.start or t.replace(tzinfo=None) < self.end


class Verdict(str, Enum):
    PURSUE = "pursue"
    SKIP_LOW_SCORE = "skip_low_score"
    SKIP_QUIET = "skip_quiet"
    SKIP_COOLDOWN = "skip_cooldown"
    SKIP_BUDGET = "skip_budget"
    SKIP_DUPLICATE = "skip_duplicate"


@dataclass
class Exploration:
    exp_id: str
    gap: KnowledgeGap
    score: CuriosityScore
    started_at: datetime
    deadline: datetime
    status: str = "running"   # "running" | "done" | "cancelled" | "timeout"


def _gap_id(kind: GapKind, topic: str) -> str:
    return hashlib.sha256(f"{kind.value}|{topic}".encode("utf-8")).hexdigest()[:12]


class CuriosityEngine:
    def __init__(
        self,
        *,
        threshold: float = 0.45,
        cooldown_s: float = 600.0,        # 10 min per topic
        quiet_window: Optional[QuietWindow] = None,
        budget: ExplorationBudget = ExplorationBudget(),
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._threshold = threshold
        self._cooldown_s = cooldown_s
        self._quiet = quiet_window
        self._budget = budget
        self._now = now
        self._last_pursued: Dict[str, datetime] = {}
        self._running: Dict[str, Exploration] = {}
        self._history: Deque[Exploration] = deque(maxlen=1024)
        self._today_key: Optional[str] = None
        self._today_count = 0

    # ---- intake ----------------------------------------------------

    def detect(self, kind: GapKind, topic: str, evidence: str) -> KnowledgeGap:
        return KnowledgeGap(
            gap_id=_gap_id(kind, topic),
            kind=kind,
            topic=topic,
            evidence=evidence,
            detected_at=self._now(),
        )

    def consider(self, gap: KnowledgeGap, score: CuriosityScore) -> Verdict:
        """Decide whether to spawn an exploration. Deterministic gates."""
        total = score.compute()
        now = self._now()

        if total < self._threshold:
            return Verdict.SKIP_LOW_SCORE

        if self._quiet is not None and self._quiet.contains(now):
            return Verdict.SKIP_QUIET

        last = self._last_pursued.get(gap.topic)
        if last is not None and (now - last).total_seconds() < self._cooldown_s:
            return Verdict.SKIP_COOLDOWN

        if gap.gap_id in self._running:
            return Verdict.SKIP_DUPLICATE

        self._roll_day(now)
        if self._today_count >= self._budget.max_per_day:
            return Verdict.SKIP_BUDGET
        if len(self._running) >= self._budget.max_concurrent:
            return Verdict.SKIP_BUDGET

        return Verdict.PURSUE

    def spawn(self, gap: KnowledgeGap, score: CuriosityScore) -> Optional[Exploration]:
        verdict = self.consider(gap, score)
        if verdict is not Verdict.PURSUE:
            return None
        now = self._now()
        exploration = Exploration(
            exp_id=hashlib.sha256(f"{gap.gap_id}|{now.isoformat()}".encode()).hexdigest()[:14],
            gap=gap,
            score=score,
            started_at=now,
            deadline=now + timedelta(seconds=self._budget.max_duration_s),
        )
        self._running[gap.gap_id] = exploration
        self._last_pursued[gap.topic] = now
        self._roll_day(now)
        self._today_count += 1
        return exploration

    def finish(self, gap_id: str, *, status: str = "done") -> Optional[Exploration]:
        exploration = self._running.pop(gap_id, None)
        if exploration is None:
            return None
        exploration.status = status
        self._history.append(exploration)
        return exploration

    def tick(self) -> List[Exploration]:
        """Timeout any exploration whose deadline passed."""
        now = self._now()
        timed_out: List[Exploration] = []
        for gap_id, exploration in list(self._running.items()):
            if now >= exploration.deadline:
                done = self.finish(gap_id, status="timeout")
                if done is not None:
                    timed_out.append(done)
        return timed_out

    # ---- introspection --------------------------------------------

    def running(self) -> List[Exploration]:
        return list(self._running.values())

    def history(self) -> List[Exploration]:
        return list(self._history)

    def stats(self) -> Dict[str, int]:
        return {
            "running": len(self._running),
            "today": self._today_count,
            "history": len(self._history),
        }

    # ---- helpers ---------------------------------------------------

    def _roll_day(self, now: datetime) -> None:
        key = now.strftime("%Y-%m-%d")
        if key != self._today_key:
            self._today_key = key
            self._today_count = 0
