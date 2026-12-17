"""Project Planner — natural-language intent → ordered PlanSteps.

The actual intent parsing goes through an injected ``interpreter``
callable (which calls the model). For tests, a deterministic
interpreter is provided so the planner can be exercised without a
network dependency.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .project_context import ProjectFingerprint, Language


class StepKind(str, Enum):
    INSPECT = "inspect"            # read repo
    SCAFFOLD = "scaffold"          # mkdir / write boilerplate
    EDIT = "edit"                  # modify existing files
    INSTALL = "install"            # install dependencies
    RUN = "run"                    # start or exercise application
    TEST = "test"                  # run tests
    DEBUG = "debug"                # analyse failures
    GIT = "git"                    # status/diff/log/branch/commit
    REFACTOR = "refactor"
    DOCUMENT = "document"


@dataclass
class PlanStep:
    step_id: str
    kind: StepKind
    title: str
    tool: str                      # name of the ToolRegistry entry
    params: Dict[str, object] = field(default_factory=dict)
    depends_on: Tuple[str, ...] = ()
    optional: bool = False
    rationale: str = ""


@dataclass
class Plan:
    plan_id: str
    objective: str
    steps: List[PlanStep]
    created_at: float = 0.0
    revision: int = 1

    def step(self, step_id: str) -> Optional[PlanStep]:
        for s in self.steps:
            if s.step_id == step_id:
                return s
        return None

    def to_dict(self) -> Dict[str, object]:
        return {
            "plan_id": self.plan_id,
            "objective": self.objective,
            "created_at": self.created_at,
            "revision": self.revision,
            "steps": [
                {
                    "step_id": s.step_id,
                    "kind": s.kind.value,
                    "title": s.title,
                    "tool": s.tool,
                    "params": s.params,
                    "depends_on": list(s.depends_on),
                    "optional": s.optional,
                    "rationale": s.rationale,
                }
                for s in self.steps
            ],
        }


Interpreter = Callable[[str, ProjectFingerprint], List[PlanStep]]


def _step_id(title: str, idx: int) -> str:
    return "s" + hashlib.sha256(f"{idx}|{title}".encode()).hexdigest()[:8]


def default_interpreter(request: str, fp: ProjectFingerprint) -> List[PlanStep]:
    """Deterministic heuristic planner used when no model is wired.

    Produces a minimal but real plan from keywords in the request. It
    is intentionally conservative — scaffolding + tests + run.
    """
    text = request.lower()
    steps: List[PlanStep] = []
    idx = 0

    def push(kind: StepKind, title: str, tool: str, params: Optional[Dict[str, object]] = None,
             depends_on: Tuple[str, ...] = (), rationale: str = "", optional: bool = False) -> str:
        nonlocal idx
        idx += 1
        sid = _step_id(title, idx)
        steps.append(PlanStep(
            step_id=sid, kind=kind, title=title, tool=tool,
            params=params or {}, depends_on=depends_on,
            rationale=rationale, optional=optional,
        ))
        return sid

    inspect_id = push(StepKind.INSPECT, "Inspecionar repositório", "inspect_project",
                      rationale="estado atual guia todas as decisões")

    if "python" in text or fp.primary_language is Language.PYTHON:
        scaffold = push(StepKind.SCAFFOLD, "Criar estrutura Python",
                        "scaffold_python", depends_on=(inspect_id,),
                        rationale="projeto Python precisa de módulo + testes")
    elif "react" in text or "next" in text:
        scaffold = push(StepKind.SCAFFOLD, "Criar app TypeScript",
                        "scaffold_ts", depends_on=(inspect_id,),
                        rationale="frontend em React/Next requer tsconfig")
    else:
        scaffold = push(StepKind.SCAFFOLD, "Criar estrutura básica",
                        "scaffold_generic", depends_on=(inspect_id,),
                        rationale="placeholder estrutural")

    if "api" in text or "fastapi" in text:
        push(StepKind.EDIT, "Implementar rotas",
             "write_module", params={"module": "app/api.py"},
             depends_on=(scaffold,),
             rationale="objetivo pede API")

    if any(w in text for w in ("teste", "test", "testa", "testar")) or fp.has_tests:
        push(StepKind.TEST, "Executar testes",
             "run_tests", depends_on=(scaffold,),
             rationale="validação antes de declarar pronto")

    if "install" in text or "dependenc" in text or "requisit" in text:
        push(StepKind.INSTALL, "Instalar dependências",
             "install_deps", depends_on=(scaffold,),
             rationale="dependências antes de executar")

    if "run" in text or "executar" in text or "rodar" in text:
        push(StepKind.RUN, "Executar aplicação",
             "run_app", depends_on=(scaffold,),
             optional=True,
             rationale="execução final solicitada")

    return steps


class ProjectPlanner:
    def __init__(self, interpreter: Optional[Interpreter] = None,
                 *, clock: Callable[[], float] = __import__("time").time) -> None:
        self._interpret = interpreter or default_interpreter
        self._clock = clock

    def make_plan(self, request: str, fp: ProjectFingerprint) -> Plan:
        steps = self._interpret(request, fp)
        if not steps:
            raise ValueError("planner produced no steps")
        pid = "p" + hashlib.sha256(request.encode()).hexdigest()[:10]
        return Plan(plan_id=pid, objective=request, steps=steps, created_at=self._clock())

    def update_plan(self, plan: Plan, extra_steps: Sequence[PlanStep]) -> Plan:
        plan.revision += 1
        plan.steps.extend(extra_steps)
        return plan
