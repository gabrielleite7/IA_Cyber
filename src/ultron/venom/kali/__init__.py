"""Kali terminal intelligence: observation, analysis, and a safe execution broker."""
from .analysis import CommandAnalysis, analyze
from .broker import (
    AuthorizationRequired,
    Classification,
    CommandRejected,
    ExecutionBroker,
    ExecutionResult,
    classify,
)
from .observer import (
    BASH_INTEGRATION,
    CommandState,
    ObservedCommand,
    PtyResult,
    ShellObserver,
    run_in_pty,
)
from .tools import (
    Category,
    RiskClass,
    ToolInfo,
    all_tools,
    get_tool,
    known_binaries,
)

__all__ = [
    "CommandAnalysis", "analyze",
    "AuthorizationRequired", "Classification", "CommandRejected",
    "ExecutionBroker", "ExecutionResult", "classify",
    "BASH_INTEGRATION", "CommandState", "ObservedCommand", "PtyResult",
    "ShellObserver", "run_in_pty",
    "Category", "RiskClass", "ToolInfo", "all_tools", "get_tool", "known_binaries",
]
