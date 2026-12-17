"""Cognitive reasoning engine.

Loop (12 steps):
  understand -> retrieve context -> objective -> evidence -> missing info
  -> plans -> feasibility/risk -> permission -> execute/approve -> observe
  -> verify -> update memory.

The engine is deterministic and stdlib-only. The LLM step itself is injected
as a Reasoner Protocol so the module tests headless; production wires it to
VCOS/Nemotron.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import (
    Callable,
    Dict,
    Iterable,
    List,
    Optional,
    Protocol,
    Sequence,
    Tuple,
)


class StepKind(str, Enum):
    UNDERSTAND = "understand"
    RETRIEVE = "retrieve_context"
    OBJECTIVE = "identify_objective"
    EVIDENCE = "collect_evidence"
    MISSING = "identify_missing"
    PLAN = "generate_plans"
    EVALUATE = "evaluate_plans"
    PERMISSION = "check_permission"
    EXECUTE = "execute"
    OBSERVE = "observe"
    VERIFY = "verify"
    LEARN = "update_memory"


class ClaimKind(str, Enum):
    FACT = "fact"
    ASSUMPTION = "assumption"
    HYPOTHESIS = "hypothesis"
    VERIFIED = "verified"


class Risk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    DESTRUCTIVE = "destructive"


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    OK = "ok"
    NEEDS_APPROVAL = "needs_approval"
    BLOCKED = "blocked"
    FAILED = "failed"


@dataclass
class Claim:
    kind: ClaimKind
    text: str
    source: Optional[str] = None


@dataclass
class Plan:
    pid: str
    summary: str
    steps: Tuple[str, ...]
    risk: Risk = Risk.LOW
    feasible: bool = True
    requires_permission: bool = False
    rationale: str = ""


@dataclass
class Task:
    tid: str
    goal: str
    created_at: datetime
    checkpoints: Dict[StepKind, StepStatus] = field(default_factory=dict)
    claims: List[Claim] = field(default_factory=list)
    plans: List[Plan] = field(default_factory=list)
    selected_plan: Optional[str] = None
    observations: List[str] = field(default_factory=list)
    failures: List[str] = field(default_factory=list)
    attempts: int = 0


class Reasoner(Protocol):
    def plans_for(self, goal: str, context: Sequence[str]) -> Sequence[Plan]: ...


class PermissionOracle(Protocol):
    def allows(self, plan: Plan) -> bool: ...


class Executor(Protocol):
    def execute(self, plan: Plan) -> Tuple[bool, str]: ...  # (ok, observation)


class Verifier(Protocol):
    def verify(self, plan: Plan, observation: str) -> bool: ...


def _tid(goal: str, created: datetime) -> str:
    return hashlib.sha256(f"{goal}|{created.isoformat()}".encode("utf-8")).hexdigest()[:16]


def _pid(summary: str) -> str:
    return hashlib.sha256(summary.encode("utf-8")).hexdigest()[:12]


@dataclass
class EngineConfig:
    max_retries: int = 2
    permission_required_above: Risk = Risk.MEDIUM


class CognitiveEngine:
    def __init__(
        self,
        reasoner: Reasoner,
        permissions: PermissionOracle,
        executor: Executor,
        verifier: Verifier,
        *,
        config: EngineConfig = EngineConfig(),
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._reasoner = reasoner
        self._permissions = permissions
        self._executor = executor
        self._verifier = verifier
        self._config = config
        self._now = now
        self._tasks: Dict[str, Task] = {}

    # ---- public API ----------------------------------------------------

    def start(self, goal: str, *, evidence: Sequence[Claim] = ()) -> Task:
        created = self._now()
        tid = _tid(goal, created)
        task = Task(tid=tid, goal=goal, created_at=created)
        for claim in evidence:
            task.claims.append(claim)
        self._mark(task, StepKind.UNDERSTAND, StepStatus.OK)
        self._tasks[tid] = task
        return task

    def plan(self, tid: str, context: Sequence[str] = ()) -> List[Plan]:
        task = self._require(tid)
        self._mark(task, StepKind.RETRIEVE, StepStatus.OK)
        self._mark(task, StepKind.OBJECTIVE, StepStatus.OK)
        self._mark(task, StepKind.EVIDENCE, StepStatus.OK)
        self._mark(task, StepKind.MISSING, StepStatus.OK)
        raw = list(self._reasoner.plans_for(task.goal, context))
        task.plans = [
            Plan(
                pid=_pid(p.summary),
                summary=p.summary,
                steps=tuple(p.steps),
                risk=p.risk,
                feasible=p.feasible,
                requires_permission=self._needs_permission(p),
                rationale=p.rationale,
            )
            for p in raw
        ]
        task.plans = [p for p in task.plans if p.feasible]
        task.plans.sort(key=lambda p: (_RISK_ORDER[p.risk], p.summary))
        self._mark(task, StepKind.PLAN, StepStatus.OK)
        self._mark(task, StepKind.EVALUATE, StepStatus.OK)
        return list(task.plans)

    def execute(self, tid: str, pid: str) -> StepStatus:
        task = self._require(tid)
        plan = self._find_plan(task, pid)
        task.selected_plan = plan.pid
        task.attempts += 1
        if plan.requires_permission and not self._permissions.allows(plan):
            self._mark(task, StepKind.PERMISSION, StepStatus.NEEDS_APPROVAL)
            return StepStatus.NEEDS_APPROVAL
        self._mark(task, StepKind.PERMISSION, StepStatus.OK)

        self._mark(task, StepKind.EXECUTE, StepStatus.RUNNING)
        ok, observation = self._executor.execute(plan)
        task.observations.append(observation)
        if not ok:
            task.failures.append(observation)
            self._mark(task, StepKind.EXECUTE, StepStatus.FAILED)
            if task.attempts <= self._config.max_retries:
                return StepStatus.FAILED
            self._mark(task, StepKind.OBSERVE, StepStatus.BLOCKED)
            return StepStatus.BLOCKED
        self._mark(task, StepKind.EXECUTE, StepStatus.OK)
        self._mark(task, StepKind.OBSERVE, StepStatus.OK)

        verified = self._verifier.verify(plan, observation)
        self._mark(task, StepKind.VERIFY, StepStatus.OK if verified else StepStatus.FAILED)
        if verified:
            task.claims.append(Claim(ClaimKind.VERIFIED, observation))
            self._mark(task, StepKind.LEARN, StepStatus.OK)
            return StepStatus.OK
        task.claims.append(Claim(ClaimKind.HYPOTHESIS, observation))
        return StepStatus.FAILED

    def status(self, tid: str) -> Dict[StepKind, StepStatus]:
        task = self._require(tid)
        return dict(task.checkpoints)

    def resume(self, tid: str) -> Task:
        task = self._require(tid)
        # Drop ephemeral RUNNING markers to force retry.
        for step, s in list(task.checkpoints.items()):
            if s is StepStatus.RUNNING:
                task.checkpoints[step] = StepStatus.PENDING
        return task

    def task(self, tid: str) -> Task:
        return self._require(tid)

    # ---- helpers -------------------------------------------------------

    def _needs_permission(self, plan: Plan) -> bool:
        return _RISK_ORDER[plan.risk] > _RISK_ORDER[self._config.permission_required_above]

    def _mark(self, task: Task, step: StepKind, status: StepStatus) -> None:
        task.checkpoints[step] = status

    def _require(self, tid: str) -> Task:
        if tid not in self._tasks:
            raise KeyError(tid)
        return self._tasks[tid]

    def _find_plan(self, task: Task, pid: str) -> Plan:
        for p in task.plans:
            if p.pid == pid:
                return p
        raise KeyError(pid)


_RISK_ORDER = {
    Risk.LOW: 0,
    Risk.MEDIUM: 1,
    Risk.HIGH: 2,
    Risk.DESTRUCTIVE: 3,
}
