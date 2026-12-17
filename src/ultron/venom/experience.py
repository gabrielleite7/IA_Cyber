"""Experience Engine — turns completed tasks into reusable lessons.

Pattern inspired by Mem0's selective memory formation: not every task
yields a lesson. A lesson is a (context, strategy, outcome, evidence,
confidence) tuple that was explicitly validated. Lessons can be
superseded when newer evidence contradicts them.

The engine is stdlib-only and composes with:
  * ultron.venom.tasks.Task
  * ultron.venom.memory.MemoryManager (lessons land in PROCEDURAL)
  * ultron.venom.identity.Identity (digest lands in history)
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple


class LessonKind(str, Enum):
    WORKED = "worked"
    FAILED = "failed"
    MIXED = "mixed"
    OUTDATED = "outdated"


class ApplicabilityScope(str, Enum):
    THIS_ONLY = "this_only"       # one-off
    SIMILAR_CONTEXT = "similar"   # reusable when context matches
    GENERAL = "general"           # broadly applicable (rare)


@dataclass(frozen=True)
class Experience:
    """Raw material a task produced."""
    task_id: str
    objective: str
    context: Dict[str, str]        # key/value tags (tool, target, phase, …)
    strategy: str                  # short summary of what was attempted
    actions: Tuple[str, ...]       # ordered sequence
    results: Tuple[str, ...]
    errors: Tuple[str, ...]
    outcome: str                   # "ok" | "failed" | "cancelled"
    user_feedback: Optional[str] = None
    at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class Lesson:
    lid: str
    kind: LessonKind
    text: str
    context_pattern: Dict[str, str]    # for similarity matching
    confidence: float                  # [0,1]
    evidence: Tuple[str, ...]
    scope: ApplicabilityScope
    source_task_id: str
    superseded_by: Optional[str] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    revised_at: Optional[datetime] = None
    uses: int = 0


def _lid(context: Dict[str, str], strategy: str) -> str:
    key = "|".join(f"{k}={context[k]}" for k in sorted(context)) + "|" + strategy
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:14]


def _context_similarity(a: Dict[str, str], b: Dict[str, str]) -> float:
    if not a or not b:
        return 0.0
    keys = set(a) & set(b)
    if not keys:
        return 0.0
    matches = sum(1 for k in keys if a[k] == b[k])
    return matches / len(set(a) | set(b))


class ExperienceEngine:
    def __init__(
        self,
        *,
        lesson_threshold: float = 0.5,  # context similarity for retrieval
        min_evidence: int = 1,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._threshold = lesson_threshold
        self._min_evidence = min_evidence
        self._now = now
        self._lessons: Dict[str, Lesson] = {}

    # ---- intake ----------------------------------------------------

    def ingest(self, exp: Experience) -> Optional[Lesson]:
        """Evaluate an experience; emit a Lesson only when it's worth keeping.

        Rules:
          * A failed action does NOT automatically become a rule.
          * A successful action does NOT automatically become a universal.
          * Only emit when evidence meets the floor and strategy is non-trivial.
        """
        # Discard noise
        strategy = exp.strategy.strip()
        if len(strategy) < 8:
            return None
        if not exp.results and not exp.errors:
            return None

        kind = self._classify(exp)
        evidence = tuple(exp.results + exp.errors)
        if len(evidence) < self._min_evidence:
            return None

        scope = self._scope(exp)
        confidence = self._confidence(exp)

        lid = _lid(exp.context, strategy)
        text = self._render(exp, kind)
        lesson = Lesson(
            lid=lid,
            kind=kind,
            text=text,
            context_pattern=dict(exp.context),
            confidence=confidence,
            evidence=evidence,
            scope=scope,
            source_task_id=exp.task_id,
            created_at=self._now(),
        )
        existing = self._lessons.get(lid)
        if existing is not None and existing.kind != kind:
            # Supersede when newer evidence flips the verdict.
            existing.superseded_by = lid
            existing.revised_at = self._now()
        self._lessons[lid] = lesson
        return lesson

    # ---- retrieval -------------------------------------------------

    def recall(self, context: Dict[str, str], *, limit: int = 5) -> List[Lesson]:
        scored: List[Tuple[float, Lesson]] = []
        for lesson in self._lessons.values():
            if lesson.superseded_by:
                continue
            similarity = _context_similarity(context, lesson.context_pattern)
            if similarity < self._threshold:
                continue
            scored.append((similarity * lesson.confidence, lesson))
        scored.sort(key=lambda x: x[0], reverse=True)
        picked = [l for _, l in scored[:limit]]
        for l in picked:
            l.uses += 1
        return picked

    def mark_outdated(self, lid: str, *, reason: str = "") -> Optional[Lesson]:
        lesson = self._lessons.get(lid)
        if lesson is None:
            return None
        lesson.kind = LessonKind.OUTDATED
        lesson.revised_at = self._now()
        if reason:
            lesson.evidence = lesson.evidence + (f"outdated: {reason}",)
        return lesson

    # ---- introspection --------------------------------------------

    def lessons(self) -> List[Lesson]:
        return list(self._lessons.values())

    def stats(self) -> Dict[str, int]:
        counts = {k.value: 0 for k in LessonKind}
        counts["active"] = 0
        counts["superseded"] = 0
        for lesson in self._lessons.values():
            counts[lesson.kind.value] += 1
            if lesson.superseded_by:
                counts["superseded"] += 1
            else:
                counts["active"] += 1
        return counts

    # ---- helpers ---------------------------------------------------

    def _classify(self, exp: Experience) -> LessonKind:
        if exp.outcome == "ok" and not exp.errors:
            return LessonKind.WORKED
        if exp.outcome == "failed":
            return LessonKind.FAILED
        return LessonKind.MIXED

    def _scope(self, exp: Experience) -> ApplicabilityScope:
        if len(exp.context) == 0:
            return ApplicabilityScope.THIS_ONLY
        if len(exp.context) <= 2 and exp.outcome == "ok":
            return ApplicabilityScope.SIMILAR_CONTEXT
        if len(exp.context) >= 4 and exp.outcome == "ok" and not exp.errors:
            return ApplicabilityScope.SIMILAR_CONTEXT
        return ApplicabilityScope.THIS_ONLY

    def _confidence(self, exp: Experience) -> float:
        base = 0.55 if exp.outcome == "ok" else 0.35
        if exp.user_feedback and "good" in exp.user_feedback.lower():
            base += 0.15
        if exp.user_feedback and ("bad" in exp.user_feedback.lower()
                                  or "not useful" in exp.user_feedback.lower()):
            base -= 0.15
        if exp.errors:
            base -= 0.1
        return max(0.1, min(0.95, base))

    def _render(self, exp: Experience, kind: LessonKind) -> str:
        tags = ", ".join(f"{k}={v}" for k, v in exp.context.items()) or "sem contexto"
        prefix = {
            LessonKind.WORKED: "FUNCIONOU",
            LessonKind.FAILED: "FALHOU",
            LessonKind.MIXED: "MISTO",
            LessonKind.OUTDATED: "DESATUALIZADO",
        }[kind]
        return f"[{prefix}] em contexto ({tags}): {exp.strategy}"
