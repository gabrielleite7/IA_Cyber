"""VCOS — VENOM Cognitive Operating System (coordination layer).

Thin, stdlib-only coordination layer that stitches together the existing
VENOM pieces into a single fa\u00e7ade a caller can talk to:

* persona (``venom.persona.load_persona``)
* multi-agent routing + completion (``venom.agents.Orchestrator``)
* persistent memory (``venom.memory.SupabaseMemory``)

What it adds on top of the plain :class:`Orchestrator`:

1. **Contextual recall.** Before calling the model, VCOS loads the last N
   turns of the current session from Supabase (when enabled) and injects
   them into the system prompt as prior context, so the conversation keeps
   continuity across HTTP requests and process restarts.
2. **Persistence.** It writes the user and assistant turns to Supabase in
   the same call, so no caller needs to remember to log them.
3. **Emotional state.** It derives a simple, agent-driven emotional state
   (curious / focused / analytical / concerned / satisfied) that the
   frontend orb can mirror. This is *simulation* — the module makes no
   claim about actual affect.
4. **Deterministic defaults.** No globals, no lazy singletons: callers
   build one :class:`VenomCore` and reuse it. Tests inject stub orchestrator
   and memory.

All memory operations are best-effort: when memory is disabled or fails,
the chat still returns a reply and emotional state is still derived.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol

from .agents import AgentReply, AgentRole, Orchestrator
from .agents.roles import AGENTS


class EmotionalState(str, Enum):
    """Simulated conversational states. Not a claim about feelings."""

    IDLE = "idle"
    CURIOUS = "curious"
    FOCUSED = "focused"
    ANALYTICAL = "analytical"
    CONCERNED = "concerned"
    SATISFIED = "satisfied"
    SERIOUS = "serious"


# Agent -> state mapping. Kept here (not in roles.py) because it is a
# presentation concern, not a routing concern.
_AGENT_STATE: dict[AgentRole, EmotionalState] = {
    AgentRole.ORCHESTRATOR: EmotionalState.FOCUSED,
    AgentRole.PENTEST_MENTOR: EmotionalState.FOCUSED,
    AgentRole.RED_TEAM: EmotionalState.SERIOUS,
    AgentRole.BLUE_TEAM: EmotionalState.CONCERNED,
    AgentRole.LINUX: EmotionalState.ANALYTICAL,
    AgentRole.NETWORK: EmotionalState.ANALYTICAL,
    AgentRole.REPORT: EmotionalState.SATISFIED,
    AgentRole.COACH: EmotionalState.CURIOUS,
}


class _MemoryLike(Protocol):
    """Subset of :class:`SupabaseMemory` VCOS depends on.

    Declared as a Protocol so tests can pass a plain stub. The real memory
    object is stdlib-only and already matches this shape.
    """

    enabled: bool

    def start_session(
        self, *, title: str = ..., operator: str = ..., scope: str = ...
    ) -> str | None: ...

    def log_message(
        self, *, session_id: str | None, role: str, agent: str, content: str
    ) -> dict[str, Any] | None: ...

    def session_messages(
        self, session_id: str, limit: int = ...
    ) -> list[dict[str, Any]]: ...


@dataclass
class ChatTurn:
    """One response from :meth:`VenomCore.chat`."""

    reply: AgentReply
    state: EmotionalState
    session_id: str | None
    recalled_turns: int = 0
    memory_used: bool = False


@dataclass
class VenomCore:
    """VCOS coordinator wired to an :class:`Orchestrator` and memory.

    Parameters
    ----------
    orchestrator
        Pre-built orchestrator (persona already injected). Build it with
        :func:`ultron.venom.integration.build_orchestrator` in production,
        or hand-build with a stub ``complete`` function in tests.
    memory
        A ``SupabaseMemory``-shaped object. Can be a disabled instance; VCOS
        then skips every memory call.
    recall_turns
        How many previous turns of the session to inject as context on each
        call. Keeps the prompt bounded; set to 0 to disable recall.
    """

    orchestrator: Orchestrator
    memory: _MemoryLike
    recall_turns: int = 6
    # Last known state, kept for callers that want to read it between turns.
    last_state: EmotionalState = EmotionalState.IDLE
    # Fallback session created lazily when memory is enabled and the caller
    # doesn't pass a session_id. Not meant for multi-user deployments.
    _default_session: str | None = field(default=None, init=False, repr=False)

    # -- public API --------------------------------------------------------
    def chat(
        self,
        message: str,
        *,
        session_id: str | None = None,
        force: AgentRole | None = None,
    ) -> ChatTurn:
        """Answer ``message``, recalling prior turns and persisting the new ones."""
        resolved_session = self._resolve_session(session_id)
        prior = self._recall(resolved_session)
        # Temporarily extend the persona prefix with recalled context, then
        # restore it. The orchestrator is reusable across turns so we must
        # not leak context from one call into the next.
        original_prefix = self.orchestrator.persona_prefix
        try:
            self.orchestrator.persona_prefix = self._compose_system(
                original_prefix, prior
            )
            reply = self.orchestrator.handle(message, force=force)
        finally:
            self.orchestrator.persona_prefix = original_prefix

        state = _AGENT_STATE.get(reply.role, EmotionalState.FOCUSED)
        self.last_state = state

        self._persist(resolved_session, message, reply)
        return ChatTurn(
            reply=reply,
            state=state,
            session_id=resolved_session,
            recalled_turns=len(prior),
            memory_used=self.memory.enabled,
        )

    def available_agents(self) -> list[dict[str, str]]:
        """Describe the specialists this core can route to."""
        return [
            {
                "role": role.value,
                "name": spec.name,
                "responsibility": spec.responsibility,
            }
            for role, spec in AGENTS.items()
            if role is not AgentRole.ORCHESTRATOR
        ]

    # -- memory helpers ----------------------------------------------------
    def _resolve_session(self, explicit: str | None) -> str | None:
        if explicit:
            return explicit
        if not self.memory.enabled:
            return None
        if self._default_session is None:
            self._default_session = self.memory.start_session(
                title="Sessao VENOM (VCOS)", scope="default"
            )
        return self._default_session

    def _recall(self, session_id: str | None) -> list[tuple[str, str]]:
        """Return (role, content) tuples for the last ``recall_turns`` messages."""
        if not session_id or self.recall_turns <= 0 or not self.memory.enabled:
            return []
        rows = self.memory.session_messages(session_id, limit=max(self.recall_turns * 2, 2))
        out: list[tuple[str, str]] = []
        for row in rows[-self.recall_turns * 2 :]:
            role = str(row.get("role", "")).strip() or "user"
            content = str(row.get("content", "")).strip()
            if content:
                out.append((role, content))
        return out

    def _persist(
        self, session_id: str | None, user_message: str, reply: AgentReply
    ) -> None:
        if not self.memory.enabled:
            return
        self.memory.log_message(
            session_id=session_id, role="user", agent="", content=user_message
        )
        self.memory.log_message(
            session_id=session_id,
            role="assistant",
            agent=reply.role.value,
            content=reply.text,
        )

    # -- prompt composition -----------------------------------------------
    @staticmethod
    def _compose_system(base_prefix: str, prior: list[tuple[str, str]]) -> str:
        if not prior:
            return base_prefix
        lines = ["Historico recente desta sessao (contexto, nao repita literalmente):"]
        for role, content in prior:
            tag = "Usuario" if role == "user" else "VENOM"
            # Cap each line so a long past turn cannot dominate the prompt.
            snippet = content if len(content) <= 500 else content[:497] + "..."
            lines.append(f"- {tag}: {snippet}")
        recall_block = "\n".join(lines)
        return f"{base_prefix}\n\n{recall_block}" if base_prefix else recall_block


__all__ = ["ChatTurn", "EmotionalState", "VenomCore"]
