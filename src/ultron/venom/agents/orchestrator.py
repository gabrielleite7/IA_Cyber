"""Orchestrator: routes a message to a specialist and builds its prompt.

The actual text generation is delegated to a ``CompletionFn`` injected at
construction time. In production this wraps the base framework's engine (NVIDIA
Nemotron via the ``nim`` engine); in tests it is a stub. This keeps the
orchestration logic independent of the heavy model stack and fully testable.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .roles import AGENTS, AgentRole, AgentSpec, get_agent, route

# (system_prompt, user_message) -> assistant_text
CompletionFn = Callable[[str, str], str]


@dataclass
class AgentReply:
    role: AgentRole
    agent_name: str
    text: str
    routed_by: str = "keyword"


@dataclass
class Orchestrator:
    complete: CompletionFn
    persona_prefix: str = ""          # injected pt-BR VENOM persona
    history: list[tuple[str, str]] = field(default_factory=list)

    def _system_for(self, spec: AgentSpec) -> str:
        parts = [self.persona_prefix.strip(), spec.system_prompt.strip()]
        return "\n\n".join(p for p in parts if p)

    def handle(self, message: str, *, force: AgentRole | None = None) -> AgentReply:
        role = force or route(message)
        spec = get_agent(role)
        system = self._system_for(spec)
        text = self.complete(system, message)
        self.history.append((message, text))
        return AgentReply(role=role, agent_name=spec.name, text=text)

    def available_agents(self) -> list[AgentSpec]:
        return [s for r, s in AGENTS.items() if r is not AgentRole.ORCHESTRATOR]
