"""Real-time routing — Fast Intelligence vs Deep Reasoning.

Classifies each incoming request into one of two lanes:

  FAST  — commands, known-answer technical Q&A, low-risk tooling (~<300 ms)
  DEEP  — investigations, multi-step research, risky operations

Includes:
  - priority queue per lane
  - cancellation tokens
  - backpressure signalling
  - latency instrumentation per stage
  - context-aware routing hooks

No LLM is called here. The handler Protocols are injected; this module only
schedules and measures.
"""
from __future__ import annotations

import hashlib
import heapq
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Dict, List, Optional, Protocol, Tuple


class Lane(str, Enum):
    FAST = "fast"
    DEEP = "deep"


class Priority(int, Enum):
    URGENT = 0
    HIGH = 1
    NORMAL = 2
    LOW = 3


class Stage(str, Enum):
    QUEUED = "queued"
    STARTED = "started"
    FIRST_BYTE = "first_byte"
    FINISHED = "finished"
    CANCELLED = "cancelled"


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    FIRST_BYTE = "first_byte"
    DONE = "done"
    CANCELLED = "cancelled"
    DROPPED = "dropped"


@dataclass
class Job:
    jid: str
    lane: Lane
    priority: Priority
    text: str
    submitted_at: float
    stages: Dict[Stage, float] = field(default_factory=dict)
    status: JobStatus = JobStatus.PENDING
    cancelled: bool = False
    first_byte_ms: Optional[int] = None
    finish_ms: Optional[int] = None
    result: Optional[str] = None


@dataclass
class RouterConfig:
    fast_queue_limit: int = 64
    deep_queue_limit: int = 16
    fast_first_byte_target_ms: int = 300


class Classifier(Protocol):
    def classify(self, text: str) -> Lane: ...


class Handler(Protocol):
    def run(self, job: Job) -> str: ...


def _jid(text: str, submitted: float) -> str:
    return hashlib.sha256(f"{text}|{submitted}".encode("utf-8")).hexdigest()[:16]


class KeywordClassifier:
    """Deterministic lane heuristic — pt-BR + en keywords for FAST."""

    _FAST_MARKERS: Tuple[str, ...] = (
        "status", "listar", "list", "qual é", "what is",
        "help", "ajuda", "versão", "version", "whoami", "pwd",
        "ping", "ls ", "nmap -sn", "show me", "mostra",
    )
    _DEEP_MARKERS: Tuple[str, ...] = (
        "investigate", "investigar", "plan", "planejar",
        "exploit", "explorar", "report", "relatório",
        "research", "pesquis", "analise profunda", "deep analysis",
    )

    def classify(self, text: str) -> Lane:
        lowered = text.lower()
        deep_hits = sum(1 for m in self._DEEP_MARKERS if m in lowered)
        fast_hits = sum(1 for m in self._FAST_MARKERS if m in lowered)
        if deep_hits > fast_hits:
            return Lane.DEEP
        if fast_hits > 0 and len(lowered) <= 180:
            return Lane.FAST
        return Lane.DEEP if len(lowered) > 200 else Lane.FAST


class Router:
    def __init__(
        self,
        classifier: Classifier,
        fast_handler: Handler,
        deep_handler: Handler,
        *,
        config: RouterConfig = RouterConfig(),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._classifier = classifier
        self._fast_handler = fast_handler
        self._deep_handler = deep_handler
        self._config = config
        self._clock = clock
        self._queues: Dict[Lane, List[Tuple[int, int, Job]]] = {
            Lane.FAST: [],
            Lane.DEEP: [],
        }
        self._counter = 0
        self._jobs: Dict[str, Job] = {}

    # ---- submission ---------------------------------------------------

    def submit(
        self,
        text: str,
        *,
        priority: Priority = Priority.NORMAL,
        lane: Optional[Lane] = None,
    ) -> Job:
        lane_ = lane if lane is not None else self._classifier.classify(text)
        now = self._clock()
        jid = _jid(text, now)
        job = Job(
            jid=jid,
            lane=lane_,
            priority=priority,
            text=text,
            submitted_at=now,
        )
        job.stages[Stage.QUEUED] = now
        if not self._accept(lane_):
            job.status = JobStatus.DROPPED
            return job
        self._counter += 1
        heapq.heappush(self._queues[lane_], (priority.value, self._counter, job))
        self._jobs[jid] = job
        return job

    def _accept(self, lane: Lane) -> bool:
        limit = (
            self._config.fast_queue_limit
            if lane is Lane.FAST
            else self._config.deep_queue_limit
        )
        return len(self._queues[lane]) < limit

    # ---- execution ----------------------------------------------------

    def step(self) -> Optional[Job]:
        """Run the next-highest-priority job across lanes, FAST wins ties."""
        for lane in (Lane.FAST, Lane.DEEP):
            if self._queues[lane]:
                _, _, job = heapq.heappop(self._queues[lane])
                return self._run(job)
        return None

    def _run(self, job: Job) -> Job:
        if job.cancelled:
            job.status = JobStatus.CANCELLED
            job.stages[Stage.CANCELLED] = self._clock()
            return job
        job.status = JobStatus.RUNNING
        started = self._clock()
        job.stages[Stage.STARTED] = started
        handler = self._fast_handler if job.lane is Lane.FAST else self._deep_handler
        try:
            result = handler.run(job)
        except Exception as exc:  # pragma: no cover - defensive
            job.status = JobStatus.DONE
            job.result = f"error: {exc}"
            job.stages[Stage.FINISHED] = self._clock()
            return job
        first_byte_at = job.stages.get(Stage.FIRST_BYTE, self._clock())
        finished = self._clock()
        job.stages.setdefault(Stage.FIRST_BYTE, first_byte_at)
        job.stages[Stage.FINISHED] = finished
        job.first_byte_ms = int((first_byte_at - started) * 1000)
        job.finish_ms = int((finished - started) * 1000)
        job.result = result
        job.status = JobStatus.DONE
        return job

    def mark_first_byte(self, jid: str) -> None:
        if jid in self._jobs:
            self._jobs[jid].stages[Stage.FIRST_BYTE] = self._clock()

    def cancel(self, jid: str) -> bool:
        job = self._jobs.get(jid)
        if job is None:
            return False
        job.cancelled = True
        if job.status is JobStatus.PENDING:
            job.status = JobStatus.CANCELLED
            job.stages[Stage.CANCELLED] = self._clock()
        return True

    # ---- health ------------------------------------------------------

    def pressure(self) -> Dict[str, float]:
        fast = len(self._queues[Lane.FAST]) / max(1, self._config.fast_queue_limit)
        deep = len(self._queues[Lane.DEEP]) / max(1, self._config.deep_queue_limit)
        return {"fast": fast, "deep": deep}

    def pending(self, lane: Lane) -> int:
        return len(self._queues[lane])

    def jobs(self) -> List[Job]:
        return list(self._jobs.values())
