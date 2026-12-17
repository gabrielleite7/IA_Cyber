"""Code Orchestrator — top-level façade.

Takes a natural-language ``Request``, resolves a ``ProjectFingerprint``,
delegates to the planner, then runs the plan one step at a time with
the engineer. It drives the event bus so the UI can follow along.

The autonomous loop (retries, debugger feedback, checkpoints) is in
``autonomy.py`` and composes this orchestrator.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .events import EventBus, EventKind
from .engineer import CodeEngineer, EngineerResult
from .planner import Plan, PlanStep, ProjectPlanner, StepKind
from .project_context import ProjectContext, ProjectFingerprint


@dataclass(frozen=True)
class Request:
    text: str
    run_id: str = ""


@dataclass
class RunReport:
    run_id: str
    plan: Plan
    results: List[EngineerResult] = field(default_factory=list)
    ok: bool = False
    aborted: bool = False
    message: str = ""

    @property
    def completed_steps(self) -> List[str]:
        return [r.step_id for r in self.results if r.ok]

    @property
    def failed_steps(self) -> List[str]:
        return [r.step_id for r in self.results if not r.ok]


class CodeOrchestrator:
    def __init__(
        self,
        context: ProjectContext,
        planner: ProjectPlanner,
        engineer: CodeEngineer,
        bus: EventBus,
    ) -> None:
        self._context = context
        self._planner = planner
        self._engineer = engineer
        self._bus = bus

    # ---- plan + run ----------------------------------------------

    def plan(self, request: Request) -> Plan:
        fp = self._context.fingerprint()
        plan = self._planner.make_plan(request.text, fp)
        self._bus.publish(EventKind.PLAN_CREATED, {
            "plan_id": plan.plan_id,
            "steps": [s.title for s in plan.steps],
        }, run_id=request.run_id or plan.plan_id)
        return plan

    def run(self, request: Request, *, plan: Optional[Plan] = None) -> RunReport:
        plan = plan or self.plan(request)
        run_id = request.run_id or plan.plan_id
        report = RunReport(run_id=run_id, plan=plan)

        done: set[str] = set()
        for step in self._topo(plan):
            # Check dependencies satisfied
            if any(dep not in done for dep in step.depends_on):
                # a missing dep means some predecessor failed; abort
                self._bus.publish(EventKind.STEP_FAILED, {
                    "step_id": step.step_id,
                    "reason": "unsatisfied dependency",
                }, run_id=run_id)
                report.aborted = True
                report.message = f"step {step.step_id} unsatisfied"
                return report

            self._bus.publish(EventKind.STEP_STARTED, {
                "step_id": step.step_id,
                "title": step.title,
                "kind": step.kind.value,
                "tool": step.tool,
            }, run_id=run_id)

            result = self._engineer.execute(step)
            report.results.append(result)

            if result.ok:
                done.add(step.step_id)
                self._bus.publish(EventKind.STEP_COMPLETED, {
                    "step_id": step.step_id,
                    "duration_s": sum(o.duration_s for o in result.outputs),
                }, run_id=run_id)
                continue

            self._bus.publish(EventKind.STEP_FAILED, {
                "step_id": step.step_id,
                "error": result.error,
            }, run_id=run_id)
            if step.optional:
                continue
            report.aborted = True
            report.message = result.error or "step failed"
            return report

        report.ok = True
        self._bus.publish(EventKind.DONE, {
            "ok": True,
            "steps": len(report.results),
        }, run_id=run_id)
        return report

    # ---- helpers -------------------------------------------------

    @staticmethod
    def _topo(plan: Plan) -> List[PlanStep]:
        """Kahn's algorithm. Deterministic by input order."""
        by_id = {s.step_id: s for s in plan.steps}
        indeg: Dict[str, int] = {s.step_id: 0 for s in plan.steps}
        for s in plan.steps:
            for dep in s.depends_on:
                if dep in indeg:
                    indeg[s.step_id] += 1
        queue = [sid for sid in indeg if indeg[sid] == 0]
        out: List[PlanStep] = []
        while queue:
            # stable by original order
            sid = min(queue, key=lambda x: [s.step_id for s in plan.steps].index(x))
            queue.remove(sid)
            out.append(by_id[sid])
            for s in plan.steps:
                if sid in s.depends_on:
                    indeg[s.step_id] -= 1
                    if indeg[s.step_id] == 0:
                        queue.append(s.step_id)
        if len(out) != len(plan.steps):
            raise ValueError("cycle in plan.depends_on")
        return out
