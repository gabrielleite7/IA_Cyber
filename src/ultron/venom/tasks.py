"""Persistent task state machine.

Explicit task states per the spec:
  CREATED -> UNDERSTANDING -> PLANNING -> RESEARCHING -> EXECUTING ->
             VALIDATING -> RECOVERING -> COMPLETED
                                      -> FAILED | CANCELLED

Tasks support:
  * Checkpoints (dict payload snapshotted per state transition)
  * Cancellation (sets a cooperative flag; executors must poll)
  * Timeouts (soft deadlines; the runner kicks VALIDATING -> FAILED on breach)
  * Retry policies (max attempts per state)
  * Failure recovery (re-enters RECOVERING then retries EXECUTING)
  * JSON-serialisable: `Task.to_dict()` / `Task.from_dict()` so a crashed
    worker can resume by re-loading the dict.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple


class TaskState(str, Enum):
    CREATED = "created"
    UNDERSTANDING = "understanding"
    PLANNING = "planning"
    RESEARCHING = "researching"
    EXECUTING = "executing"
    VALIDATING = "validating"
    RECOVERING = "recovering"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


_TERMINAL = {TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELLED}


_LEGAL: Dict[TaskState, frozenset] = {
    TaskState.CREATED: frozenset({TaskState.UNDERSTANDING, TaskState.CANCELLED}),
    TaskState.UNDERSTANDING: frozenset({TaskState.PLANNING, TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.PLANNING: frozenset({TaskState.RESEARCHING, TaskState.EXECUTING,
                                   TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.RESEARCHING: frozenset({TaskState.PLANNING, TaskState.EXECUTING,
                                      TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.EXECUTING: frozenset({TaskState.VALIDATING, TaskState.RECOVERING,
                                    TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.VALIDATING: frozenset({TaskState.COMPLETED, TaskState.RECOVERING,
                                     TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.RECOVERING: frozenset({TaskState.EXECUTING, TaskState.PLANNING,
                                     TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.COMPLETED: frozenset(),
    TaskState.FAILED: frozenset(),
    TaskState.CANCELLED: frozenset(),
}


@dataclass
class Checkpoint:
    state: TaskState
    at: float
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RetryPolicy:
    max_attempts_per_state: int = 3
    backoff_s: float = 0.0


@dataclass
class Task:
    tid: str
    objective: str
    state: TaskState = TaskState.CREATED
    checkpoints: List[Checkpoint] = field(default_factory=list)
    attempts: Dict[str, int] = field(default_factory=dict)
    deadline: Optional[float] = None
    cancel_requested: bool = False
    result: Optional[Any] = None
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "tid": self.tid,
            "objective": self.objective,
            "state": self.state.value,
            "checkpoints": [
                {"state": c.state.value, "at": c.at, "payload": c.payload}
                for c in self.checkpoints
            ],
            "attempts": dict(self.attempts),
            "deadline": self.deadline,
            "cancel_requested": self.cancel_requested,
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at,
        }
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Task":
        t = cls(
            tid=str(data["tid"]),
            objective=str(data["objective"]),
            state=TaskState(data["state"]),
            attempts=dict(data.get("attempts") or {}),
            deadline=data.get("deadline"),
            cancel_requested=bool(data.get("cancel_requested", False)),
            result=data.get("result"),
            error=data.get("error"),
            created_at=float(data.get("created_at", time.time())),
        )
        for c in data.get("checkpoints") or []:
            t.checkpoints.append(Checkpoint(
                state=TaskState(c["state"]),
                at=float(c["at"]),
                payload=dict(c.get("payload") or {}),
            ))
        return t

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def from_json(cls, blob: str) -> "Task":
        return cls.from_dict(json.loads(blob))


class CognitiveOrchestrator:
    def __init__(
        self,
        *,
        policy: RetryPolicy = RetryPolicy(),
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._policy = policy
        self._clock = clock
        self._tasks: Dict[str, Task] = {}

    # ---- create / recover -------------------------------------------

    def create(self, objective: str, *, deadline_in_s: Optional[float] = None) -> Task:
        tid = uuid.uuid4().hex[:16]
        deadline = (self._clock() + deadline_in_s) if deadline_in_s else None
        task = Task(tid=tid, objective=objective, deadline=deadline)
        task.checkpoints.append(Checkpoint(TaskState.CREATED, self._clock()))
        self._tasks[tid] = task
        return task

    def restore(self, snapshot: Dict[str, Any]) -> Task:
        task = Task.from_dict(snapshot)
        self._tasks[task.tid] = task
        return task

    # ---- transitions -------------------------------------------------

    def transition(
        self,
        tid: str,
        to_state: TaskState,
        *,
        payload: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
    ) -> Task:
        task = self._require(tid)
        if task.cancel_requested and to_state is not TaskState.CANCELLED:
            raise ValueError("cancellation requested; must transition to CANCELLED")
        if to_state is task.state:
            return task
        if to_state not in _LEGAL[task.state]:
            raise ValueError(f"illegal transition {task.state.value} -> {to_state.value}")

        # retry budget check
        now = self._clock()
        key = to_state.value
        attempts = task.attempts.get(key, 0) + 1
        task.attempts[key] = attempts
        if attempts > self._policy.max_attempts_per_state and to_state not in (
            TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELLED
        ):
            task.state = TaskState.FAILED
            task.error = f"exhausted attempts entering {to_state.value}"
            task.checkpoints.append(Checkpoint(TaskState.FAILED, now, {"reason": task.error}))
            return task

        # deadline check (only at non-terminal transitions)
        if task.deadline is not None and now > task.deadline and to_state not in _TERMINAL:
            task.state = TaskState.FAILED
            task.error = "deadline exceeded"
            task.checkpoints.append(Checkpoint(TaskState.FAILED, now, {"reason": task.error}))
            return task

        task.state = to_state
        if error is not None:
            task.error = error
        task.checkpoints.append(Checkpoint(to_state, now, dict(payload or {})))
        return task

    def cancel(self, tid: str, *, reason: str = "user") -> Task:
        task = self._require(tid)
        if task.state in _TERMINAL:
            return task
        task.cancel_requested = True
        return self.transition(tid, TaskState.CANCELLED, payload={"reason": reason})

    def complete(self, tid: str, result: Any) -> Task:
        task = self._require(tid)
        task.result = result
        return self.transition(tid, TaskState.COMPLETED, payload={"ok": True})

    # ---- queries ----------------------------------------------------

    def task(self, tid: str) -> Task:
        return self._require(tid)

    def is_terminal(self, tid: str) -> bool:
        return self._require(tid).state in _TERMINAL

    def tasks(self) -> List[Task]:
        return list(self._tasks.values())

    def _require(self, tid: str) -> Task:
        if tid not in self._tasks:
            raise KeyError(tid)
        return self._tasks[tid]
