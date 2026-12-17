"""Orchestrator: routes a message to a specialist and builds its prompt.

The actual text generation is delegated to a ``CompletionFn`` injected at
construction time. In production this wraps the base framework's engine (NVIDIA
Nemotron via the ``nim`` engine); in tests it is a stub. This keeps the
orchestration logic independent of the heavy model stack and fully testable.
"""
from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field

from .roles import AGENTS, AgentRole, AgentSpec, get_agent, route

# (system_prompt, user_message) -> assistant_text
CompletionFn = Callable[[str, str], str]
# (system_prompt, user_message) -> async iterator of text deltas
StreamFn = Callable[[str, str], AsyncIterator[str]]


@dataclass
class AgentReply:
    role: AgentRole
    agent_name: str
    text: str
    routed_by: str = "keyword"


@dataclass
class RoutedAgent:
    """Routing result without generated text, for the streaming path."""

    role: AgentRole
    agent_name: str
    system: str


@dataclass
class Orchestrator:
    complete: CompletionFn
    persona_prefix: str = ""          # injected pt-BR VENOM persona
    stream_complete: StreamFn | None = None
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

    def route_only(self, message: str, *, force: AgentRole | None = None) -> RoutedAgent:
        """Pick the specialist and build its system prompt without generating."""
        role = force or route(message)
        spec = get_agent(role)
        return RoutedAgent(role=role, agent_name=spec.name, system=self._system_for(spec))

    async def stream_handle(
        self, message: str, *, force: AgentRole | None = None
    ) -> AsyncIterator[str]:
        """Yield assistant text deltas as they are generated (low latency).

        Routes exactly like :meth:`handle`, records the full reply in history
        on completion, and raises ``RuntimeError`` if no streaming source was
        wired at construction time.
        """
        if self.stream_complete is None:
            raise RuntimeError("Streaming nao configurado neste orquestrador.")
        routed = self.route_only(message, force=force)
        chunks: list[str] = []
        async for delta in self.stream_complete(routed.system, message):
            chunks.append(delta)
            yield delta
        self.history.append((message, "".join(chunks)))

    def available_agents(self) -> list[AgentSpec]:
        return [s for r, s in AGENTS.items() if r is not AgentRole.ORCHESTRATOR]
