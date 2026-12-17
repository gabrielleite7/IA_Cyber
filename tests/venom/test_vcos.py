"""Tests for the VCOS coordination layer.

Stdlib-only, like the rest of ``tests/venom/``. We stub the orchestrator's
completion function and a memory-shaped object so no HTTP or model call
happens; what we assert is the coordination behaviour of :class:`VenomCore`.
"""

from __future__ import annotations

from typing import Any

from ultron.venom.agents import Orchestrator
from ultron.venom.agents.roles import AgentRole
from ultron.venom.vcos import EmotionalState, VenomCore


class FakeMemory:
    """Minimal ``SupabaseMemory``-shaped stub for the coordinator tests."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self.sessions: list[dict[str, Any]] = []
        self.messages: dict[str, list[dict[str, Any]]] = {}
        self._next_id = 0

    def start_session(
        self, *, title: str = "", operator: str = "", scope: str = ""
    ) -> str | None:
        self._next_id += 1
        sid = f"s{self._next_id}"
        self.sessions.append({"id": sid, "title": title, "scope": scope})
        self.messages[sid] = []
        return sid

    def log_message(
        self, *, session_id: str | None, role: str, agent: str, content: str
    ) -> dict[str, Any] | None:
        row = {"session_id": session_id, "role": role, "agent": agent, "content": content}
        if session_id is not None:
            self.messages.setdefault(session_id, []).append(row)
        return row

    def session_messages(
        self, session_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        return list(self.messages.get(session_id, []))[-limit:]


def _echo_orchestrator(captured: list[tuple[str, str]]) -> Orchestrator:
    """Build an Orchestrator whose completion records (system, user) and echoes."""

    def complete(system: str, user: str) -> str:
        captured.append((system, user))
        return f"ACK:{user}"

    return Orchestrator(complete=complete, persona_prefix="PERSONA")


def test_chat_returns_reply_and_state_without_memory() -> None:
    captured: list[tuple[str, str]] = []
    core = VenomCore(orchestrator=_echo_orchestrator(captured), memory=FakeMemory(False))

    turn = core.chat("explique o protocolo tcp e a porta 443")

    assert turn.reply.text == "ACK:explique o protocolo tcp e a porta 443"
    # Keyword routing picks the network specialist; VCOS maps that to analytical.
    assert turn.reply.role is AgentRole.NETWORK
    assert turn.state is EmotionalState.ANALYTICAL
    assert core.last_state is EmotionalState.ANALYTICAL
    assert turn.session_id is None
    assert turn.memory_used is False
    assert turn.recalled_turns == 0


def test_persona_prefix_is_restored_after_each_call() -> None:
    captured: list[tuple[str, str]] = []
    orch = _echo_orchestrator(captured)
    core = VenomCore(orchestrator=orch, memory=FakeMemory(False))

    core.chat("primeiro")
    assert orch.persona_prefix == "PERSONA"
    core.chat("segundo")
    assert orch.persona_prefix == "PERSONA"


def test_memory_persists_both_sides_of_the_turn() -> None:
    mem = FakeMemory(True)
    core = VenomCore(orchestrator=_echo_orchestrator([]), memory=mem)

    turn = core.chat("preciso de ajuda com log do suricata")

    # Blue Team is the matching specialist for suricata/log keywords.
    assert turn.reply.role is AgentRole.BLUE_TEAM
    assert turn.state is EmotionalState.CONCERNED
    assert turn.session_id is not None
    assert turn.memory_used is True
    # One session auto-created, two messages logged on it.
    assert len(mem.sessions) == 1
    assert [m["role"] for m in mem.messages[turn.session_id]] == ["user", "assistant"]
    assert mem.messages[turn.session_id][1]["agent"] == AgentRole.BLUE_TEAM.value


def test_recall_injects_prior_turns_into_system_prompt() -> None:
    mem = FakeMemory(True)
    captured: list[tuple[str, str]] = []
    core = VenomCore(
        orchestrator=_echo_orchestrator(captured), memory=mem, recall_turns=3
    )

    core.chat("preciso aprender pentest web", session_id="S1")
    core.chat("e sobre enumera subdominios?", session_id="S1")

    # First call sees no prior; second call sees the first turn as context.
    system_first, _ = captured[0]
    system_second, _ = captured[1]
    assert "Historico recente" not in system_first
    assert "Historico recente" in system_second
    assert "preciso aprender pentest web" in system_second
    # Base persona is preserved on top of the recall block.
    assert system_second.startswith("PERSONA")


def test_recall_disabled_when_recall_turns_is_zero() -> None:
    mem = FakeMemory(True)
    captured: list[tuple[str, str]] = []
    core = VenomCore(
        orchestrator=_echo_orchestrator(captured), memory=mem, recall_turns=0
    )
    core.chat("ola", session_id="S1")
    core.chat("de novo", session_id="S1")

    for system, _ in captured:
        assert "Historico recente" not in system


def test_force_role_overrides_routing_and_sets_state() -> None:
    captured: list[tuple[str, str]] = []
    core = VenomCore(orchestrator=_echo_orchestrator(captured), memory=FakeMemory(False))

    turn = core.chat("escreva um resumo", force=AgentRole.REPORT)

    assert turn.reply.role is AgentRole.REPORT
    assert turn.state is EmotionalState.SATISFIED


def test_default_session_is_created_once_and_reused() -> None:
    mem = FakeMemory(True)
    core = VenomCore(orchestrator=_echo_orchestrator([]), memory=mem)

    t1 = core.chat("ola")
    t2 = core.chat("mais uma")

    assert t1.session_id == t2.session_id
    assert len(mem.sessions) == 1


def test_available_agents_excludes_the_orchestrator() -> None:
    core = VenomCore(orchestrator=_echo_orchestrator([]), memory=FakeMemory(False))
    roles = {a["role"] for a in core.available_agents()}
    assert AgentRole.ORCHESTRATOR.value not in roles
    # All the specialists are advertised.
    for role in AgentRole:
        if role is AgentRole.ORCHESTRATOR:
            continue
        assert role.value in roles
