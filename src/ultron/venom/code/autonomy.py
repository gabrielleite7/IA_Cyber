"""Autonomous loop with checkpoints, retries, and limits.

Wraps ``CodeOrchestrator.run`` to add the feedback cycle:

  1. run → observe failures
  2. feed failures to the Debugger to get a Diagnosis
  3. extend the plan with remediation step(s)
  4. run the new steps
  5. repeat until success, limit reached, or cancellation

Hard limits prevent runaway sessions: max iterations, max wall-clock,
max token budget (opaque counter the caller owns).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional

from .debugger import DebuggerAgent, Diagnosis
from .engineer import EngineerResult
from .events import EventBus, EventKind
from .orchestrator import CodeOrchestrator, Request, RunReport
from .planner import Plan, PlanStep, StepKind
import hashlib


class LoopState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    LIMIT_REACHED = "limit_reached"


@dataclass
class LoopLimits:
    max_iterations: int = 5
    max_wall_clock_s: float = 600.0
    max_tokens: Optional[int] = None


@dataclass
class Checkpoint:
    iteration: int
    at: float
    state: LoopState
    last_error: Optional[str] = None
    completed_steps: List[str] = field(default_factory=list)


class AutonomyLoop:
    def __init__(
        self,
        orchestrator: CodeOrchestrator,
        debugger: DebuggerAgent,
        bus: EventBus,
        *,
        limits: Optional[LoopLimits] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._orch = orchestrator
        self._debug = debugger
        self._bus = bus
        self._limits = limits or LoopLimits()
        self._clock = clock
        self._cancel = False
        self.state: LoopState = LoopState.PENDING
        self.checkpoints: List[Checkpoint] = []
        self.tokens_used: int = 0

    # ---- control -------------------------------------------------

    def cancel(self) -> None:
        self._cancel = True

    def consume_tokens(self, n: int) -> None:
        self.tokens_used += n

    # ---- main loop -----------------------------------------------

    def run(self, request: Request) -> RunReport:
        self.state = LoopState.RUNNING
        plan = self._orch.plan(request)
        report: Optional[RunReport] = None
        start = self._clock()

        for iteration in range(1, self._limits.max_iterations + 1):
            if self._cancel:
                self.state = LoopState.CANCELLED
                self._bus.publish(EventKind.CANCELLED, {"iteration": iteration})
                break

            if (self._clock() - start) > self._limits.max_wall_clock_s:
                self.state = LoopState.LIMIT_REACHED
                self._bus.publish(EventKind.ERROR, {"reason": "wall-clock limit"})
                break

            if self._limits.max_tokens is not None and self.tokens_used >= self._limits.max_tokens:
                self.state = LoopState.LIMIT_REACHED
                self._bus.publish(EventKind.ERROR, {"reason": "token budget"})
                break

            report = self._orch.run(request, plan=plan)
            self.checkpoints.append(Checkpoint(
                iteration=iteration,
                at=self._clock(),
                state=self.state,
                last_error=report.message or None,
                completed_steps=list(report.completed_steps),
            ))

            if report.ok:
                self.state = LoopState.SUCCEEDED
                return report

            # Try to remediate: analyse the last failing step's error.
            last_failure = next((r for r in reversed(report.results) if not r.ok), None)
            if last_failure is None or not last_failure.error:
                self.state = LoopState.FAILED
                break

            diag = self._debug.analyse(last_failure.error)
            if diag.confidence < 0.5:
                self.state = LoopState.FAILED
                self._bus.publish(EventKind.ERROR, {
                    "reason": "no confident diagnosis",
                    "diagnosis": diag.kind,
                })
                break

            # Extend the plan with a remediation step derived from the
            # diagnosis. The suggestion always names a tool and params.
            tool = str(diag.suggestion.get("tool", "noop"))
            params = dict(diag.suggestion.get("params", {}))
            title = f"remediation for {diag.kind}"
            new_sid = "r" + hashlib.sha256(f"{iteration}|{title}".encode()).hexdigest()[:8]
            plan.steps.append(PlanStep(
                step_id=new_sid,
                kind=StepKind.DEBUG,
                title=title,
                tool=tool,
                params=params,
                rationale=f"auto remediation (confidence {diag.confidence:.2f})",
            ))
            plan.revision += 1
            self._bus.publish(EventKind.PLAN_UPDATED, {
                "plan_id": plan.plan_id,
                "revision": plan.revision,
                "new_step": new_sid,
            })

        if report is None:
            # cancelled before first run
            return RunReport(run_id=request.run_id or plan.plan_id, plan=plan, aborted=True,
                             message="cancelled before start")
        return report
