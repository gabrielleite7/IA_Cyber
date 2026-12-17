from ultron.venom.frontier import (
    FrontierOrchestrator,
    FrontierTask,
)
from ultron.venom.frontier.orchestrator import FrontierStatus
from ultron.venom.frontier.depth import ReasoningDepth


def _answer(plan, depth):
    return "solução pronta — assert básico cobre o caso"


def _bad_answer(plan, depth):
    return "x = eval(user_input)"


def test_standard_path_completes():
    orch = FrontierOrchestrator()
    t = orch.start("gere uma função python", success_criteria=("função",))
    assert t.depth is ReasoningDepth.STANDARD
    t = orch.solve(t, _answer)
    assert t.status is FrontierStatus.COMPLETED


def test_deep_path_runs_reflection():
    orch = FrontierOrchestrator()
    t = orch.start("investigar a arquitetura do serviço", success_criteria=("plano",))
    assert t.depth is ReasoningDepth.DEEP
    t = orch.solve(t, _answer)
    assert t.status is FrontierStatus.COMPLETED
    assert t.reflection is not None


def test_critical_path_requires_review():
    orch = FrontierOrchestrator()
    t = orch.start("deploy em produção do serviço novo", success_criteria=("ok",))
    assert t.depth is ReasoningDepth.CRITICAL
    t = orch.solve(t, _bad_answer)
    assert t.status is FrontierStatus.REJECTED
    assert t.review is not None
    assert "blocker" in t.disclosure.lower() or "security" in t.disclosure.lower()


def test_solve_exception_marks_failed():
    orch = FrontierOrchestrator()
    t = orch.start("x")
    def boom(plan, depth):
        raise RuntimeError("boom")
    t = orch.solve(t, boom)
    assert t.status is FrontierStatus.FAILED


def test_history_records_every_state():
    orch = FrontierOrchestrator()
    t = orch.start("investigar algo complexo")
    t = orch.solve(t, _answer)
    states = [s for s, _ in t.history]
    assert FrontierStatus.PLANNING in states
    assert FrontierStatus.EXECUTING in states
    assert FrontierStatus.REFLECTING in states
    assert FrontierStatus.COMPLETED in states
