"""Mission lifecycle — longer-running objectives built on top of tasks.py.

A Mission is a user-level goal composed of one or more Tasks. Missions
carry:
  * success criteria
  * constraints (scope, quiet hours)
  * schedule (priority, deadline, next_run_at)
  * budget (max tokens / max duration / max cost)
  * resumability (persist checkpoint and resume on restart)
  * aggregate progress (completed / running / failed children)

Missions reuse CognitiveOrchestrator for each child task. They do not
reinvent its state machine.
"""
from __future__ import annotations

import heapq
import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .tasks import CognitiveOrchestrator, Task, TaskState


class Priority(int, Enum):
    URGENT = 0
    HIGH = 1
    NORMAL = 2
    LOW = 3


class MissionState(str, Enum):
    PLANNED = "planned"
    SCHEDULED = "scheduled"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


_TERMINAL = {MissionState.COMPLETED, MissionState.FAILED, MissionState.CANCELLED}


@dataclass
class MissionBudget:
    max_tokens: Optional[int] = None
    max_duration_s: Optional[float] = None
    max_tasks: Optional[int] = None


@dataclass
class MissionProgress:
    tasks_total: int = 0
    tasks_completed: int = 0
    tasks_failed: int = 0
    tasks_cancelled: int = 0
    tokens_used: int = 0
    seconds_used: float = 0.0

    def ratio(self) -> float:
        if self.tasks_total == 0:
            return 0.0
        done = self.tasks_completed + self.tasks_failed + self.tasks_cancelled
        return done / self.tasks_total


@dataclass
class Mission:
    mid: str
    objective: str
    success_criteria: Tuple[str, ...]
    constraints: Tuple[str, ...] = ()
    priority: Priority = Priority.NORMAL
    deadline: Optional[float] = None
    next_run_at: Optional[float] = None
    budget: MissionBudget = field(default_factory=MissionBudget)
    state: MissionState = MissionState.PLANNED
    task_ids: List[str] = field(default_factory=list)
    progress: MissionProgress = field(default_factory=MissionProgress)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["state"] = self.state.value
        d["priority"] = self.priority.value
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Mission":
        budget_raw = data.get("budget") or {}
        progress_raw = data.get("progress") or {}
        m = cls(
            mid=str(data["mid"]),
            objective=str(data["objective"]),
            success_criteria=tuple(data.get("success_criteria") or ()),
            constraints=tuple(data.get("constraints") or ()),
            priority=Priority(int(data.get("priority", Priority.NORMAL.value))),
            deadline=data.get("deadline"),
            next_run_at=data.get("next_run_at"),
            budget=MissionBudget(**budget_raw),
            state=MissionState(data.get("state", MissionState.PLANNED.value)),
            task_ids=list(data.get("task_ids") or []),
            progress=MissionProgress(**progress_raw),
            created_at=float(data.get("created_at", time.time())),
            updated_at=float(data.get("updated_at", time.time())),
            error=data.get("error"),
        )
        return m

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def from_json(cls, blob: str) -> "Mission":
        return cls.from_dict(json.loads(blob))


class MissionControl:
    def __init__(
        self,
        orchestrator: CognitiveOrchestrator,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._orch = orchestrator
        self._clock = clock
        self._missions: Dict[str, Mission] = {}

    # ---- create / restore ------------------------------------------

    def plan(
        self,
        objective: str,
        *,
        success_criteria: Sequence[str] = (),
        constraints: Sequence[str] = (),
        priority: Priority = Priority.NORMAL,
        deadline_in_s: Optional[float] = None,
        budget: MissionBudget = MissionBudget(),
    ) -> Mission:
        mid = uuid.uuid4().hex[:16]
        now = self._clock()
        mission = Mission(
            mid=mid,
            objective=objective,
            success_criteria=tuple(success_criteria),
            constraints=tuple(constraints),
            priority=priority,
            deadline=(now + deadline_in_s) if deadline_in_s else None,
            budget=budget,
        )
        self._missions[mid] = mission
        return mission

    def restore(self, snapshot: Dict[str, Any]) -> Mission:
        mission = Mission.from_dict(snapshot)
        self._missions[mission.mid] = mission
        return mission

    # ---- scheduling ------------------------------------------------

    def schedule(self, mid: str, *, run_in_s: float = 0.0) -> Mission:
        mission = self._require(mid)
        mission.next_run_at = self._clock() + run_in_s
        mission.state = MissionState.SCHEDULED
        mission.updated_at = self._clock()
        return mission

    def due(self) -> List[Mission]:
        now = self._clock()
        ready: List[Mission] = []
        for m in self._missions.values():
            if m.state is MissionState.SCHEDULED and m.next_run_at is not None and m.next_run_at <= now:
                ready.append(m)
        ready.sort(key=lambda m: (m.priority.value, m.created_at))
        return ready

    # ---- execution ------------------------------------------------

    def start(self, mid: str) -> Mission:
        mission = self._require(mid)
        if mission.state in _TERMINAL:
            raise ValueError(f"mission already {mission.state.value}")
        mission.state = MissionState.RUNNING
        mission.updated_at = self._clock()
        return mission

    def attach_task(self, mid: str, task: Task) -> Mission:
        mission = self._require(mid)
        if mission.budget.max_tasks is not None and len(mission.task_ids) >= mission.budget.max_tasks:
            raise ValueError("mission task budget exhausted")
        mission.task_ids.append(task.tid)
        mission.progress.tasks_total = len(mission.task_ids)
        mission.updated_at = self._clock()
        return mission

    def pause(self, mid: str) -> Mission:
        mission = self._require(mid)
        if mission.state not in (MissionState.RUNNING, MissionState.SCHEDULED):
            raise ValueError(f"cannot pause from {mission.state.value}")
        mission.state = MissionState.PAUSED
        mission.updated_at = self._clock()
        return mission

    def resume(self, mid: str) -> Mission:
        mission = self._require(mid)
        if mission.state is not MissionState.PAUSED:
            raise ValueError(f"cannot resume from {mission.state.value}")
        mission.state = MissionState.RUNNING
        mission.updated_at = self._clock()
        return mission

    def cancel(self, mid: str) -> Mission:
        mission = self._require(mid)
        if mission.state in _TERMINAL:
            return mission
        mission.state = MissionState.CANCELLED
        mission.updated_at = self._clock()
        return mission

    def sync_progress(self, mid: str) -> Mission:
        mission = self._require(mid)
        completed = failed = cancelled = 0
        for tid in mission.task_ids:
            try:
                state = self._orch.task(tid).state
            except KeyError:
                continue
            if state is TaskState.COMPLETED:
                completed += 1
            elif state is TaskState.FAILED:
                failed += 1
            elif state is TaskState.CANCELLED:
                cancelled += 1
        mission.progress.tasks_total = len(mission.task_ids)
        mission.progress.tasks_completed = completed
        mission.progress.tasks_failed = failed
        mission.progress.tasks_cancelled = cancelled
        mission.updated_at = self._clock()

        # Auto-transition terminal state
        done = completed + failed + cancelled
        if mission.state is MissionState.RUNNING and done == mission.progress.tasks_total and done > 0:
            if failed > 0:
                mission.state = MissionState.FAILED
                mission.error = f"{failed}/{mission.progress.tasks_total} tasks failed"
            elif cancelled > 0 and completed == 0:
                mission.state = MissionState.CANCELLED
            else:
                mission.state = MissionState.COMPLETED
        return mission

    def enforce_deadline(self, mid: str) -> Mission:
        mission = self._require(mid)
        if mission.state in _TERMINAL or mission.deadline is None:
            return mission
        if self._clock() > mission.deadline:
            mission.state = MissionState.FAILED
            mission.error = "deadline exceeded"
            mission.updated_at = self._clock()
        return mission

    # ---- queries ---------------------------------------------------

    def mission(self, mid: str) -> Mission:
        return self._require(mid)

    def missions(self) -> List[Mission]:
        return list(self._missions.values())

    def _require(self, mid: str) -> Mission:
        if mid not in self._missions:
            raise KeyError(mid)
        return self._missions[mid]
