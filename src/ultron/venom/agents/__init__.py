"""Multi-agent cybersecurity layer."""
from .orchestrator import (
    AgentReply,
    CompletionFn,
    Orchestrator,
    RoutedAgent,
    StreamFn,
)
from .roles import AGENTS, AgentRole, AgentSpec, get_agent, route

__all__ = [
    "AgentReply", "CompletionFn", "Orchestrator", "RoutedAgent", "StreamFn",
    "AGENTS", "AgentRole", "AgentSpec", "get_agent", "route",
]
