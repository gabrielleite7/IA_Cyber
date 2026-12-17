"""Frontier Orchestrator — stitches depth selector, planner, reflector,
reviewer and uncertainty ledger into a single, auditable flow.

Public API:

  task = orch.start("obj", success_criteria=("a","b"))
  task = orch.solve(task, answer_fn)
  # task.status in {COMPLETED, NEEDS_REVIEW, REJECTED, FAILED}

Where ``answer_fn(plan, depth) -> str`` is the caller's bridge to the LLM
(typically wraps ModelRouter.complete). The orchestrator stays
stdlib-only.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .depth import DepthSelector, ReasoningDepth
from .planner import PlanDocument, PlanObjective, Planner
from .reflection import ReflectionReport, SelfReflector
from .reviewer import IndependentReviewer, ReviewReport, ReviewVerdict
from .uncertainty import EvidenceItem, EvidenceKind, UncertaintyLedger


class FrontierStatus(str, Enum):
    CREATED = "created"
    UNDERSTANDING = "understanding"
    PLANNING = "planning"
    EXECUTING = "executing"
    REFLECTING = "reflecting"
    REVIEWING = "reviewing"
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"
    REJECTED = "rejected"
    FAILED = "failed"


@dataclass
class FrontierTask:
    tid: str
    objective: PlanObjective
    status: FrontierStatus = FrontierStatus.CREATED
    depth: Optional[ReasoningDepth] = None
    plan: Optional[PlanDocument] = None
    solution: Optional[str] = None
    reflection: Optional[ReflectionReport] = None
    review: Optional[ReviewReport] = None
    ledger: UncertaintyLedger = field(default_factory=UncertaintyLedger)
    disclosure: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    history: List[Tuple[FrontierStatus, datetime]] = field(default_factory=list)

    def mark(self, status: FrontierStatus, now: datetime) -> None:
        self.status = status
        self.history.append((status, now))


def _tid(objective: str) -> str:
    return hashlib.sha256(objective.encode("utf-8")).hexdigest()[:16]


class FrontierOrchestrator:
    def __init__(
        self,
        *,
        depth_selector: Optional[DepthSelector] = None,
        planner: Optional[Planner] = None,
        reflector: Optional[SelfReflector] = None,
        reviewer: Optional[IndependentReviewer] = None,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._depth = depth_selector or DepthSelector()
        self._planner = planner or Planner()
        self._reflector = reflector or SelfReflector()
        self._reviewer = reviewer or IndependentReviewer()
        self._now = now
        self._tasks: Dict[str, FrontierTask] = {}

    def start(
        self,
        objective_text: str,
        *,
        success_criteria: Sequence[str] = (),
        system: str = "",
    ) -> FrontierTask:
        objective = PlanObjective(text=objective_text, success_criteria=tuple(success_criteria))
        task = FrontierTask(
            tid=_tid(objective_text),
            objective=objective,
        )
        task.mark(FrontierStatus.UNDERSTANDING, self._now())
        task.depth = self._depth.classify(system, objective_text)
        task.mark(FrontierStatus.PLANNING, self._now())
        task.plan = self._planner.build(objective)
        self._tasks[task.tid] = task
        return task

    def solve(
        self,
        task: FrontierTask,
        answer_fn: Callable[[PlanDocument, ReasoningDepth], str],
    ) -> FrontierTask:
        if task.plan is None or task.depth is None:
            raise RuntimeError("task not planned")
        task.mark(FrontierStatus.EXECUTING, self._now())
        try:
            solution = answer_fn(task.plan, task.depth)
        except Exception as exc:
            task.mark(FrontierStatus.FAILED, self._now())
            task.disclosure = f"execução falhou: {exc}"
            return task
        task.solution = solution

        # Reflection for DEEP and CRITICAL
        if task.depth in (ReasoningDepth.DEEP, ReasoningDepth.CRITICAL):
            task.mark(FrontierStatus.REFLECTING, self._now())
            task.reflection = self._reflector.reflect(task.objective.text, solution)

        # Independent review for CRITICAL
        if task.depth is ReasoningDepth.CRITICAL:
            task.mark(FrontierStatus.REVIEWING, self._now())
            task.review = self._reviewer.review(task.objective.text, solution)
            verdict = task.review.verdict
            if verdict is ReviewVerdict.REJECTED:
                task.mark(FrontierStatus.REJECTED, self._now())
                task.disclosure = self._disclose(task)
                return task
            if verdict is ReviewVerdict.CHANGES_REQUESTED:
                task.mark(FrontierStatus.NEEDS_REVIEW, self._now())
                task.disclosure = self._disclose(task)
                return task

        task.mark(FrontierStatus.COMPLETED, self._now())
        task.disclosure = self._disclose(task)
        return task

    def task(self, tid: str) -> FrontierTask:
        if tid not in self._tasks:
            raise KeyError(tid)
        return self._tasks[tid]

    def _disclose(self, task: FrontierTask) -> str:
        lines: List[str] = []
        if task.reflection and task.reflection.weak_lenses:
            lenses = ", ".join(l.value for l in task.reflection.weak_lenses)
            lines.append(f"Reflexão apontou fraquezas: {lenses}.")
        if task.review:
            blockers = task.review.blockers
            if blockers:
                lines.append(
                    "Reviewer apontou blocker: "
                    + "; ".join(f"[{f.category.value}] {f.concern}" for f in blockers)
                )
        uncertainty_disclosure = task.ledger.disclose()
        if uncertainty_disclosure:
            lines.append(uncertainty_disclosure)
        return "\n".join(lines)
