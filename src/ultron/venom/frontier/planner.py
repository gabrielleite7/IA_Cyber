"""Multi-step planner.

Produces a PlanDocument that lists objectives, subtasks, dependencies,
execution order, required tools, expected outputs, validation criteria
and recovery strategies.

The planning *decision* here is deterministic structure — the actual
free-form content comes from the LLM when one is wired in. This module
accepts a minimal ``plan_fn`` callback; tests inject a deterministic
stub.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class PlanObjective:
    text: str
    success_criteria: Tuple[str, ...] = ()


@dataclass
class PlanSubtask:
    sid: str
    title: str
    inputs: Tuple[str, ...] = ()
    outputs: Tuple[str, ...] = ()
    tools: Tuple[str, ...] = ()
    depends_on: Tuple[str, ...] = ()
    validation: Tuple[str, ...] = ()
    recovery: Tuple[str, ...] = ()


@dataclass
class PlanDocument:
    objective: PlanObjective
    subtasks: List[PlanSubtask]
    missing_info: Tuple[str, ...] = ()
    assumptions: Tuple[str, ...] = ()
    risks: Tuple[str, ...] = ()

    def execution_order(self) -> List[PlanSubtask]:
        """Kahn-style topological sort; falls back to input order on cycle."""
        remaining = {s.sid: s for s in self.subtasks}
        incoming: Dict[str, int] = {sid: 0 for sid in remaining}
        for s in self.subtasks:
            for dep in s.depends_on:
                if dep in incoming:
                    incoming[s.sid] += 1
        order: List[PlanSubtask] = []
        ready = [sid for sid, c in incoming.items() if c == 0]
        while ready:
            sid = ready.pop(0)
            s = remaining.pop(sid)
            order.append(s)
            for other in remaining.values():
                if sid in other.depends_on:
                    incoming[other.sid] -= 1
                    if incoming[other.sid] == 0:
                        ready.append(other.sid)
        if remaining:
            # cycle — append the leftovers in declared order (deterministic)
            order.extend(remaining.values())
        return order


PlanFn = Callable[[PlanObjective, Sequence[str]], PlanDocument]


def _sid(title: str, index: int) -> str:
    return hashlib.sha256(f"{index}|{title}".encode("utf-8")).hexdigest()[:10]


class Planner:
    """Builds and validates a PlanDocument.

    When no ``plan_fn`` is given, a *skeleton* planner is used that creates
    one subtask per success criterion. It's good enough for tests and keeps
    the real LLM adapter tight.
    """

    def __init__(self, plan_fn: Optional[PlanFn] = None) -> None:
        self._plan_fn = plan_fn or self._skeleton

    def build(self, objective: PlanObjective, hints: Sequence[str] = ()) -> PlanDocument:
        doc = self._plan_fn(objective, tuple(hints))
        self._assign_missing_sids(doc)
        return doc

    def _assign_missing_sids(self, doc: PlanDocument) -> None:
        for i, s in enumerate(doc.subtasks):
            if not s.sid:
                s.sid = _sid(s.title, i)

    @staticmethod
    def _skeleton(objective: PlanObjective, hints: Sequence[str]) -> PlanDocument:
        subtasks: List[PlanSubtask] = []
        prev: Optional[str] = None
        criteria = objective.success_criteria or (objective.text,)
        for i, criterion in enumerate(criteria):
            sid = _sid(criterion, i)
            s = PlanSubtask(
                sid=sid,
                title=f"atender: {criterion}",
                depends_on=(prev,) if prev else (),
                validation=("verificar que o critério foi atendido",),
                recovery=("relatar bloqueio e tentar abordagem alternativa",),
            )
            subtasks.append(s)
            prev = sid
        return PlanDocument(
            objective=objective,
            subtasks=subtasks,
            assumptions=tuple(f"hint: {h}" for h in hints),
        )
