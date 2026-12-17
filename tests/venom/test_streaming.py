"""Streaming orchestration + integration factory wiring (no ML deps required)."""
import asyncio
import importlib

import pytest

from ultron.venom.agents import Orchestrator, RoutedAgent
from ultron.venom.persona import load_persona


async def _collect(agen):
    out = []
    async for x in agen:
        out.append(x)
    return out


def test_route_only_builds_system_without_generating():
    calls = {"n": 0}

    def complete(_s, _u):
        calls["n"] += 1
        return "unused"

    orch = Orchestrator(complete=complete, persona_prefix=load_persona())
    routed = orch.route_only("como uso nmap para enumerar servicos?")
    assert isinstance(routed, RoutedAgent)
    assert "VENOM" in routed.system
    assert calls["n"] == 0  # routing must not call the model


def test_stream_handle_yields_deltas_and_records_history():
    async def stream_fn(system, _user):
        assert "VENOM" in system  # persona injected into the system prompt
        for tok in ["Pri", "meiro", ". ", "Segundo."]:
            yield tok

    orch = Orchestrator(
        complete=lambda s, u: "x",
        stream_complete=stream_fn,
        persona_prefix=load_persona(),
    )
    out = asyncio.run(_collect(orch.stream_handle("explique varredura de portas")))
    assert out == ["Pri", "meiro", ". ", "Segundo."]
    assert orch.history and orch.history[-1][1] == "Primeiro. Segundo."


def test_stream_handle_without_source_raises():
    orch = Orchestrator(complete=lambda s, u: "x")

    async def run():
        async for _ in orch.stream_handle("oi"):
            pass

    with pytest.raises(RuntimeError):
        asyncio.run(run())


def test_integration_exposes_stream_factory():
    mod = importlib.import_module("ultron.venom.integration")
    assert hasattr(mod, "build_nemotron_stream")
