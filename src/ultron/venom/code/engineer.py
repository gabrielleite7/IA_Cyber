"""Code Engineer — executes one PlanStep using the ToolRegistry.

The engineer does not decide *what* to do; it decides *how* to run a
given PlanStep. Model-driven content (the actual code text to write)
is supplied either in ``step.params["content"]`` or produced by an
injected ``writer`` callable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from .planner import PlanStep, StepKind
from .tools import ToolRegistry, ToolResult


ContentWriter = Callable[[PlanStep], str]


@dataclass
class EngineerResult:
    step_id: str
    ok: bool
    outputs: List[ToolResult] = field(default_factory=list)
    error: Optional[str] = None

    @property
    def summary(self) -> str:
        if self.ok:
            return f"step {self.step_id}: {len(self.outputs)} tool call(s), ok"
        return f"step {self.step_id}: failed — {self.error}"


class CodeEngineer:
    def __init__(
        self,
        tools: ToolRegistry,
        *,
        content_writer: Optional[ContentWriter] = None,
    ) -> None:
        self._tools = tools
        self._writer = content_writer

    def execute(self, step: PlanStep) -> EngineerResult:
        outputs: List[ToolResult] = []

        try:
            tool = self._tools.get(step.tool)
        except KeyError as exc:
            return EngineerResult(step_id=step.step_id, ok=False, error=str(exc))

        params = dict(step.params)

        # If the step involves writing a file but has no content yet,
        # obtain it from the writer. Writer is optional — tests inject
        # explicit content to keep things deterministic.
        if step.kind in (StepKind.SCAFFOLD, StepKind.EDIT) and "content" not in params and self._writer:
            try:
                params["content"] = self._writer(step)
            except Exception as exc:  # noqa: BLE001
                return EngineerResult(step_id=step.step_id, ok=False,
                                      error=f"writer failed: {exc!r}")

        result = self._tools.call(step.tool, **params)
        outputs.append(result)
        return EngineerResult(
            step_id=step.step_id,
            ok=result.ok,
            outputs=outputs,
            error=result.error,
        )
