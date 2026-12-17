"""Frontier Reasoning Engine.

Stdlib-only logic for adaptive-depth reasoning, multi-step planning,
self-reflection, and independent verification. The actual LLM call is
delegated to the ModelRouter from ``ultron.venom.models``.
"""
from .depth import ReasoningDepth, DepthSelector
from .planner import (
    PlanObjective,
    PlanSubtask,
    PlanDocument,
    Planner,
)
from .reflection import (
    ReflectionReport,
    SelfReflector,
)
from .reviewer import (
    ReviewVerdict,
    ReviewFinding,
    IndependentReviewer,
)
from .uncertainty import (
    EvidenceKind,
    EvidenceItem,
    UncertaintyLedger,
)
from .orchestrator import (
    FrontierTask,
    FrontierOrchestrator,
)

__all__ = [
    "ReasoningDepth",
    "DepthSelector",
    "PlanObjective",
    "PlanSubtask",
    "PlanDocument",
    "Planner",
    "ReflectionReport",
    "SelfReflector",
    "ReviewVerdict",
    "ReviewFinding",
    "IndependentReviewer",
    "EvidenceKind",
    "EvidenceItem",
    "UncertaintyLedger",
    "FrontierTask",
    "FrontierOrchestrator",
]
