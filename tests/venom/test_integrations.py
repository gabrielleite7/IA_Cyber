"""Integration tests: ModelRouter bridge, terminal tools, organic voice,
and (when FastAPI is available) the /venom/code/* routes."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest

from ultron.venom.code import (
    CodeEngineer,
    CodeOrchestrator,
    EventBus,
    PermissionLevel,
    PlanStep,
    ProjectContext,
    ProjectPlanner,
    Request,
    SandboxedFiles,
    StepKind,
    Tool,
    ToolRegistry,
)
from ultron.venom.code.model_bridge import (
    build_model_interpreter,
    build_content_writer,
    _extract_json,
)
from ultron.venom.code.terminal import register_file_tools, register_terminal_tools
from ultron.venom.models.provider import (
    ModelInfo,
    ModelRequest,
    ModelResponse,
    ModelTier,
)
from ultron.venom.models.router import ModelRouter
from ultron.venom.organic import Proposal
from ultron.venom.organic_voice import OrganicVoiceBridge, VoicePolicy
from ultron.venom.kali.broker import ExecutionBroker


# ---- fake model provider ------------------------------------------------


class _FakeProvider:
    def __init__(self, text: str, tier: ModelTier = ModelTier.SUPER) -> None:
        self._text = text
        self._tier = tier

    def available_tiers(self):
        return (self._tier,)

    def info(self, tier):
        return ModelInfo(tier=tier, name="fake", context_window=8192, supports_tools=False,
                         supports_json_mode=True)

    def complete(self, tier, request: ModelRequest) -> ModelResponse:
        return ModelResponse(tier=tier, model="fake", text=self._text,
                             input_tokens=10, output_tokens=20, latency_ms=5)


# ---- model bridge: interpreter -----------------------------------------


def test_extract_json_handles_fenced() -> None:
    payload = _extract_json('```json\n{"a": 1}\n```')
    assert payload == {"a": 1}


def test_model_interpreter_falls_back_on_bad_json(tmp_path: Path) -> None:
    router = ModelRouter(_FakeProvider("not a plan"))
    interpret = build_model_interpreter(router)
    sandbox = SandboxedFiles(root=tmp_path)
    fp = ProjectContext(sandbox).fingerprint()
    steps = interpret("crie um projeto Python", fp)
    # falls back to default_interpreter which always emits at least INSPECT
    assert steps
    assert any(s.kind == StepKind.INSPECT for s in steps)


def test_model_interpreter_parses_valid_plan(tmp_path: Path) -> None:
    plan_json = (
        '{"steps":[{"title":"Inspecionar","kind":"inspect","tool":"inspect_project","rationale":"ok"},'
        '{"title":"Scaffold","kind":"scaffold","tool":"scaffold_python","depends_on":["Inspecionar"]}]}'
    )
    router = ModelRouter(_FakeProvider(plan_json))
    interpret = build_model_interpreter(router)
    sandbox = SandboxedFiles(root=tmp_path)
    fp = ProjectContext(sandbox).fingerprint()
    steps = interpret("qualquer coisa", fp)
    assert len(steps) == 2
    assert steps[0].tool == "inspect_project"
    assert steps[1].depends_on == (steps[0].step_id,)


def test_content_writer_strips_fences(tmp_path: Path) -> None:
    fenced = "```python\nprint('ok')\n```"
    router = ModelRouter(_FakeProvider(fenced))
    writer = build_content_writer(router)
    step = PlanStep(step_id="s1", kind=StepKind.SCAFFOLD, title="t",
                    tool="write_file", params={"path": "app.py"})
    body = writer(step)
    assert "```" not in body
    assert "print('ok')" in body


# ---- terminal tools via broker ----------------------------------------


def test_terminal_tools_route_through_broker(tmp_path: Path) -> None:
    broker = ExecutionBroker(audit_path=tmp_path / "audit.jsonl", require_confirmation=True)
    reg = ToolRegistry()
    register_terminal_tools(reg, broker)

    # execute_command is SENSITIVE → requires confirmation at registry level
    unconfirmed = reg.call("execute_command", command="echo hi")
    assert not unconfirmed.ok
    # confirmed path hits the broker
    confirmed = reg.call("execute_command", command="echo hi", confirmed=True)
    assert confirmed.ok
    # broker executed and returned ok=True
    assert confirmed.output["ok"]

    # install_dependency rejects unknown managers
    reg2 = ToolRegistry()
    register_terminal_tools(reg2, broker)
    bad = reg2.call("install_dependency", manager="curl", package="x")
    assert bad.output["status"] == "rejected"


def test_file_tools_registered(tmp_path: Path) -> None:
    sandbox = SandboxedFiles(root=tmp_path)
    reg = ToolRegistry()
    register_file_tools(reg, sandbox)
    assert reg.call("write_file", path="a.txt", content="x").ok
    assert reg.call("read_file", path="a.txt").output == "x"
    assert "a.txt" in reg.call("list_directory").output


# ---- organic voice bridge --------------------------------------------


class _SpySpeaker:
    def __init__(self) -> None:
        self.said: List[str] = []

    def speak(self, text: str) -> None:
        self.said.append(text)


def test_voice_bridge_respects_max_per_tick() -> None:
    sp = _SpySpeaker()
    bridge = OrganicVoiceBridge(sp, policy=VoicePolicy(max_per_tick=1, cooldown_s=0.0))
    props = [
        Proposal(kind="learn", summary="a", rationale="", confidence=0.9, at=1.0,
                 payload={"topic": "ebpf"}),
        Proposal(kind="recall", summary="b", rationale="", confidence=0.8, at=1.0,
                 payload={"keys": ["k1", "k2"]}),
    ]
    bridge.announce(props)
    assert len(sp.said) == 1


def test_voice_bridge_quiet_mode() -> None:
    sp = _SpySpeaker()
    bridge = OrganicVoiceBridge(sp, policy=VoicePolicy(quiet=True))
    bridge.announce([Proposal(kind="learn", summary="x", rationale="", confidence=0.9, at=1.0)])
    assert sp.said == []


def test_voice_bridge_cooldown_per_kind() -> None:
    sp = _SpySpeaker()
    now = {"t": 10.0}
    bridge = OrganicVoiceBridge(sp, policy=VoicePolicy(cooldown_s=60.0, max_per_tick=5),
                                clock=lambda: now["t"])
    p = Proposal(kind="learn", summary="s", rationale="", confidence=0.9, at=1.0,
                 payload={"topic": "x"})
    bridge.announce([p])
    bridge.announce([p])
    assert len(sp.said) == 1
    now["t"] = 90.0  # past cooldown
    bridge.announce([p])
    assert len(sp.said) == 2


# ---- FastAPI routes --------------------------------------------------


@pytest.fixture()
def api_client(tmp_path: Path):
    fastapi = pytest.importorskip("fastapi")
    starlette = pytest.importorskip("starlette.testclient")
    from fastapi import FastAPI
    from ultron.server.venom_code_routes import router as code_router

    app = FastAPI()
    app.include_router(code_router)
    return starlette.TestClient(app), tmp_path


def test_code_routes_plan_and_events(api_client) -> None:
    client, tmp = api_client
    r = client.post("/venom/code/plan", json={
        "project_root": str(tmp),
        "text": "crie um projeto Python com testes",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["plan"]["steps"]
    assert any(s["kind"] == "inspect" for s in body["plan"]["steps"])


def test_code_routes_run_and_cancel(api_client) -> None:
    client, tmp = api_client
    r = client.post("/venom/code/run", json={
        "project_root": str(tmp),
        "text": "crie um projeto Python com testes",
        "max_iterations": 1,
        "max_wall_clock_s": 30.0,
    })
    assert r.status_code == 200
    body = r.json()
    assert body["run_id"]
    assert body["state"] in {"succeeded", "failed", "limit_reached", "cancelled"}
    # events endpoint reflects what happened
    ev = client.get("/venom/code/events", params={"project_root": str(tmp)})
    assert ev.status_code == 200
    assert isinstance(ev.json()["events"], list)
    # cancel after the fact → 200 with the final state
    cancel = client.post("/venom/code/cancel", json={"project_root": str(tmp)})
    assert cancel.status_code == 200
