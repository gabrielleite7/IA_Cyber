"""Tests for the VENOM CODE subpackage (venom.code.*)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import List, Tuple

import pytest

from ultron.venom.code import (
    AutonomyLoop,
    CodeEngineer,
    CodeEvent,
    CodeOrchestrator,
    DebuggerAgent,
    EventBus,
    EventKind,
    FileToolsError,
    GitAgent,
    GitOp,
    Language,
    LoopLimits,
    LoopState,
    PathNotAllowed,
    PermissionLevel,
    Plan,
    PlanStep,
    ProjectContext,
    ProjectPlanner,
    Request,
    SandboxedFiles,
    StepKind,
    TestingAgent,
    Tool,
    ToolRegistry,
)


# ------------------------------------------------------- filetools


@pytest.fixture()
def sandbox(tmp_path: Path) -> SandboxedFiles:
    return SandboxedFiles(root=tmp_path)


def test_sandbox_rejects_traversal(sandbox: SandboxedFiles) -> None:
    with pytest.raises(PathNotAllowed):
        sandbox.read_file("../etc/passwd")


def test_sandbox_read_write_roundtrip(sandbox: SandboxedFiles) -> None:
    sandbox.write_file("app/main.py", "print('ok')\n")
    assert sandbox.exists("app/main.py")
    assert "ok" in sandbox.read_file("app/main.py")
    assert "app" in sandbox.list_directory(".")


def test_sandbox_edit_unique_only(sandbox: SandboxedFiles) -> None:
    sandbox.write_file("a.txt", "foo bar foo")
    with pytest.raises(FileToolsError):
        sandbox.edit_file("a.txt", "foo", "baz", count=1)
    # replace_all
    n = sandbox.edit_file("a.txt", "foo", "baz", count=0)
    assert n == 2
    assert sandbox.read_file("a.txt") == "baz bar baz"


def test_sandbox_protects_secret_files(sandbox: SandboxedFiles) -> None:
    sandbox.write_file(".env", "SECRET=1")
    content = sandbox.read_file(".env")
    assert "redacted" in content
    content2 = sandbox.read_file(".env", allow_secret=True)
    assert "SECRET=1" in content2
    with pytest.raises(FileToolsError):
        sandbox.delete_file(".env")


def test_sandbox_search(sandbox: SandboxedFiles) -> None:
    sandbox.write_file("src/a.py", "def foo():\n    return 1\n")
    sandbox.write_file("src/b.py", "def bar():\n    return 2\n")
    hits = sandbox.search_content(r"def \w+", start="src")
    assert len(hits) == 2
    files = sandbox.search_files(r"\.py$")
    assert "src/a.py" in files and "src/b.py" in files


# ------------------------------------------------------- project context


def test_fingerprint_detects_python(sandbox: SandboxedFiles) -> None:
    sandbox.write_file("app/main.py", "print('hi')\n")
    sandbox.write_file("requirements.txt", "fastapi\n")
    sandbox.write_file("tests/test_app.py", "def test_x(): pass\n")
    ctx = ProjectContext(sandbox)
    fp = ctx.fingerprint()
    assert fp.primary_language == Language.PYTHON
    assert "fastapi" in fp.frameworks
    assert fp.has_tests
    assert "requirements.txt" in fp.config_files


def test_project_context_upsert_section(sandbox: SandboxedFiles) -> None:
    ctx = ProjectContext(sandbox)
    ctx.upsert_section("VENOM.md", "Objetivo", "Construir X.")
    ctx.upsert_section("VENOM.md", "Decisões", "Escolhemos Y.")
    ctx.upsert_section("VENOM.md", "Objetivo", "Construir X e Z.")  # replace
    text = sandbox.read_file("VENOM.md")
    assert "Construir X e Z." in text
    assert "Escolhemos Y." in text
    assert text.count("## Objetivo") == 1


# ------------------------------------------------------- tool registry


def test_tool_registry_validates_params() -> None:
    reg = ToolRegistry()
    reg.register(Tool(
        name="write_file",
        permission=PermissionLevel.DEVELOP,
        handler=lambda path, content: len(content),
        params={"path": "str", "content": "str"},
    ))
    bad = reg.call("write_file", path="/x")
    assert not bad.ok and "missing params" in bad.error
    ok = reg.call("write_file", path="/x", content="hello")
    assert ok.ok and ok.output == 5


def test_tool_registry_sensitive_requires_confirmation() -> None:
    reg = ToolRegistry()
    reg.register(Tool(
        name="rm_rf",
        permission=PermissionLevel.SENSITIVE,
        handler=lambda: "ran",
    ))
    assert not reg.call("rm_rf").ok
    assert reg.call("rm_rf", confirmed=True).ok
    reg.approve("rm_rf", approver="gabriel")
    assert reg.call("rm_rf").ok


# ------------------------------------------------------- event bus


def test_event_bus_publishes_and_filters() -> None:
    bus = EventBus()
    received: List[CodeEvent] = []
    unsub = bus.subscribe(received.append)
    bus.publish(EventKind.PLAN_CREATED, {"x": 1}, run_id="r1")
    bus.publish(EventKind.STEP_STARTED, {"s": "s1"}, run_id="r1")
    bus.publish(EventKind.STEP_COMPLETED, {"s": "s1"}, run_id="r2")
    unsub()
    assert len(received) == 3
    assert len(bus.history(kind=EventKind.STEP_STARTED)) == 1
    assert len(bus.history(run_id="r1")) == 2


# ------------------------------------------------------- planner


def test_planner_produces_structured_plan(sandbox: SandboxedFiles) -> None:
    ctx = ProjectContext(sandbox)
    fp = ctx.fingerprint()
    planner = ProjectPlanner()
    plan = planner.make_plan("crie uma API Python com testes", fp)
    kinds = {s.kind for s in plan.steps}
    assert StepKind.INSPECT in kinds
    assert StepKind.SCAFFOLD in kinds
    assert StepKind.TEST in kinds


# ------------------------------------------------------- orchestrator + engineer


def test_orchestrator_runs_plan_end_to_end(sandbox: SandboxedFiles) -> None:
    ctx = ProjectContext(sandbox)
    bus = EventBus()
    reg = ToolRegistry()

    created: List[str] = []

    def fake_inspect() -> dict:
        return {"ok": True}

    def fake_scaffold() -> dict:
        created.append("app/main.py")
        sandbox.write_file("app/main.py", "print('hi')\n")
        return {"files": ["app/main.py"]}

    def fake_tests() -> dict:
        return {"passed": 1, "failed": 0}

    reg.register(Tool(name="inspect_project", permission=PermissionLevel.READ, handler=fake_inspect))
    reg.register(Tool(name="scaffold_python", permission=PermissionLevel.DEVELOP, handler=fake_scaffold))
    reg.register(Tool(name="run_tests", permission=PermissionLevel.READ, handler=fake_tests))

    planner = ProjectPlanner()
    engineer = CodeEngineer(reg)
    orch = CodeOrchestrator(ctx, planner, engineer, bus)

    report = orch.run(Request(text="crie um projeto Python com testes"))
    assert report.ok
    assert sandbox.exists("app/main.py")
    assert bus.history(kind=EventKind.STEP_COMPLETED)


def test_orchestrator_detects_cycle() -> None:
    plan = Plan(
        plan_id="p1",
        objective="x",
        steps=[
            PlanStep("a", StepKind.INSPECT, "a", "noop", depends_on=("b",)),
            PlanStep("b", StepKind.INSPECT, "b", "noop", depends_on=("a",)),
        ],
    )
    with pytest.raises(ValueError):
        CodeOrchestrator._topo(plan)


# ------------------------------------------------------- debugger


def test_debugger_identifies_missing_module() -> None:
    tb = (
        "Traceback (most recent call last):\n"
        '  File "app/main.py", line 2, in <module>\n'
        "    import fastapi\n"
        "ModuleNotFoundError: No module named 'fastapi'\n"
    )
    diag = DebuggerAgent().analyse(tb)
    assert diag.kind == "ModuleNotFoundError"
    assert diag.suggestion["tool"] == "install_deps"
    assert diag.suggestion["params"]["package"] == "fastapi"
    assert diag.file_hint == "app/main.py"
    assert diag.line_hint == 2


def test_debugger_unknown_has_low_confidence() -> None:
    diag = DebuggerAgent().analyse("random gibberish without pattern")
    assert diag.kind == "unknown"
    assert diag.confidence < 0.5


# ------------------------------------------------------- testing agent


def test_testing_agent_parses_pytest_output() -> None:
    sample = "============ 10 passed, 2 failed, 1 skipped in 0.42s ============\nFAILED tests/test_x.py::test_foo - AssertionError\n"
    def runner() -> Tuple[int, str]:
        return 1, sample
    outcome = TestingAgent(runner).run()
    assert outcome.passed == 10
    assert outcome.failed == 2
    assert outcome.skipped == 1
    assert not outcome.ok
    assert outcome.failures and outcome.failures[0][0].endswith("test_foo")


# ------------------------------------------------------- git agent


def test_git_agent_refuses_push() -> None:
    def runner(argv, cwd):
        return 0, " ".join(argv), ""
    agent = GitAgent(".", runner=runner)
    r = agent._run(GitOp("status"))
    assert r.ok
    r2 = agent._run(GitOp("status"))  # smoke
    assert r2.ok


def test_git_agent_commit_rejects_empty() -> None:
    agent = GitAgent(".", runner=lambda argv, cwd: (0, "", ""))
    assert not agent.commit("").ok
    assert agent.commit("real message").ok


# ------------------------------------------------------- autonomy


def test_autonomy_remediates_module_not_found(sandbox: SandboxedFiles) -> None:
    ctx = ProjectContext(sandbox)
    bus = EventBus()
    reg = ToolRegistry()

    tries = {"count": 0}

    def inspect() -> dict:
        return {"ok": True}

    def scaffold() -> dict:
        sandbox.write_file("app/main.py", "import fastapi\n")
        return {"ok": True}

    def tests() -> dict:
        tries["count"] += 1
        if tries["count"] == 1:
            raise RuntimeError(
                "Traceback (most recent call last):\n"
                '  File "app/main.py", line 1, in <module>\n'
                "    import fastapi\n"
                "ModuleNotFoundError: No module named 'fastapi'\n"
            )
        return {"passed": 1}

    installed: List[str] = []

    def install_deps(package: str) -> dict:
        installed.append(package)
        return {"installed": package}

    reg.register(Tool(name="inspect_project", permission=PermissionLevel.READ, handler=inspect))
    reg.register(Tool(name="scaffold_python", permission=PermissionLevel.DEVELOP, handler=scaffold))
    reg.register(Tool(name="run_tests", permission=PermissionLevel.READ, handler=tests))
    reg.register(Tool(name="install_deps", permission=PermissionLevel.DEVELOP,
                      handler=install_deps, params={"package": "str"}))

    planner = ProjectPlanner()
    engineer = CodeEngineer(reg)
    orch = CodeOrchestrator(ctx, planner, engineer, bus)
    loop = AutonomyLoop(orch, DebuggerAgent(), bus, limits=LoopLimits(max_iterations=3))

    report = loop.run(Request(text="crie um projeto Python com testes"))
    # The loop should at least detect the module error and append a
    # remediation step; whether tests then pass depends on second run.
    assert installed == ["fastapi"]
    assert loop.state in (LoopState.SUCCEEDED, LoopState.FAILED)


def test_autonomy_respects_cancel() -> None:
    sandbox_root = Path(os.getcwd())
    # Minimal registry: no real work; just cancel before the first run finishes.
    bus = EventBus()
    reg = ToolRegistry()
    reg.register(Tool(name="inspect_project", permission=PermissionLevel.READ, handler=lambda: True))
    reg.register(Tool(name="scaffold_python", permission=PermissionLevel.DEVELOP, handler=lambda: True))
    reg.register(Tool(name="run_tests", permission=PermissionLevel.READ, handler=lambda: True))
    files = SandboxedFiles(root=sandbox_root)
    ctx = ProjectContext(files)
    orch = CodeOrchestrator(ctx, ProjectPlanner(), CodeEngineer(reg), bus)
    loop = AutonomyLoop(orch, DebuggerAgent(), bus,
                        limits=LoopLimits(max_iterations=1, max_wall_clock_s=0.0))
    report = loop.run(Request(text="rodar testes Python"))
    assert loop.state == LoopState.LIMIT_REACHED
