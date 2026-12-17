"""VENOM CODE — autonomous software-engineering agent.

Composes existing primitives:

  * ``venom.tasks.CognitiveOrchestrator`` — task state machine
  * ``venom.kali.broker.ExecutionBroker`` — permission-gated shell
  * ``venom.software_eng`` — repo inspection + navigation
  * ``venom.skills`` — tool registry pattern
  * ``venom.digital_twin`` — blast-radius analysis before destructive ops

Everything here is stdlib-only and deterministic. The pieces that must
reach the model (natural-language intent parsing, planning) accept an
injected callable so tests can run without network.
"""

from .filetools import (
    FileToolsError,
    PathNotAllowed,
    SandboxedFiles,
)
from .project_context import (
    FrameworkSignature,
    Language,
    ProjectContext,
    ProjectFingerprint,
)
from .tools import (
    PermissionLevel,
    Tool,
    ToolRegistry,
    ToolResult,
)
from .events import (
    EventBus,
    CodeEvent,
    EventKind,
)
from .planner import (
    Plan,
    PlanStep,
    StepKind,
    ProjectPlanner,
)
from .engineer import (
    CodeEngineer,
    EngineerResult,
)
from .debugger import (
    Diagnosis,
    DebuggerAgent,
)
from .testing import (
    TestingAgent,
    TestOutcome,
)
from .git_agent import (
    GitAgent,
    GitOp,
)
from .orchestrator import (
    CodeOrchestrator,
    Request,
    RunReport,
)
from .autonomy import (
    AutonomyLoop,
    LoopLimits,
    LoopState,
)

__all__ = [
    "FileToolsError",
    "PathNotAllowed",
    "SandboxedFiles",
    "FrameworkSignature",
    "Language",
    "ProjectContext",
    "ProjectFingerprint",
    "PermissionLevel",
    "Tool",
    "ToolRegistry",
    "ToolResult",
    "EventBus",
    "CodeEvent",
    "EventKind",
    "Plan",
    "PlanStep",
    "StepKind",
    "ProjectPlanner",
    "CodeEngineer",
    "EngineerResult",
    "Diagnosis",
    "DebuggerAgent",
    "TestingAgent",
    "TestOutcome",
    "GitAgent",
    "GitOp",
    "CodeOrchestrator",
    "Request",
    "RunReport",
    "AutonomyLoop",
    "LoopLimits",
    "LoopState",
]
