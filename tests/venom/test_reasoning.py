from typing import List, Sequence, Tuple

from ultron.venom.reasoning import (
    Claim,
    ClaimKind,
    CognitiveEngine,
    EngineConfig,
    Plan,
    Risk,
    StepKind,
    StepStatus,
)


class _Reasoner:
    def __init__(self, plans: Sequence[Plan]) -> None:
        self._plans = list(plans)

    def plans_for(self, goal: str, context: Sequence[str]) -> Sequence[Plan]:
        return list(self._plans)


class _Permissions:
    def __init__(self, allow: bool) -> None:
        self.allow = allow

    def allows(self, plan: Plan) -> bool:
        return self.allow


class _Executor:
    def __init__(self, ok: bool, out: str) -> None:
        self.ok = ok
        self.out = out
        self.calls = 0

    def execute(self, plan: Plan) -> Tuple[bool, str]:
        self.calls += 1
        return self.ok, self.out


class _Verifier:
    def __init__(self, ok: bool) -> None:
        self.ok = ok

    def verify(self, plan: Plan, observation: str) -> bool:
        return self.ok


def _plan(summary: str, risk: Risk = Risk.LOW) -> Plan:
    return Plan(pid="", summary=summary, steps=("step",), risk=risk)


def test_engine_executes_low_risk_plan_without_permission():
    engine = CognitiveEngine(
        reasoner=_Reasoner([_plan("safe plan")]),
        permissions=_Permissions(False),  # should not be consulted
        executor=_Executor(True, "ok"),
        verifier=_Verifier(True),
    )
    task = engine.start("goal")
    plans = engine.plan(task.tid)
    assert len(plans) == 1
    status = engine.execute(task.tid, plans[0].pid)
    assert status is StepStatus.OK
    assert engine.status(task.tid)[StepKind.VERIFY] is StepStatus.OK


def test_engine_blocks_when_permission_denied_on_high_risk():
    engine = CognitiveEngine(
        reasoner=_Reasoner([_plan("risky", Risk.HIGH)]),
        permissions=_Permissions(False),
        executor=_Executor(True, "ok"),
        verifier=_Verifier(True),
    )
    task = engine.start("goal")
    plans = engine.plan(task.tid)
    status = engine.execute(task.tid, plans[0].pid)
    assert status is StepStatus.NEEDS_APPROVAL


def test_engine_tracks_claims_as_facts_vs_hypotheses():
    engine = CognitiveEngine(
        reasoner=_Reasoner([_plan("plan")]),
        permissions=_Permissions(True),
        executor=_Executor(True, "the service answered on port 22"),
        verifier=_Verifier(False),  # unverified
    )
    task = engine.start("goal", evidence=[Claim(ClaimKind.FACT, "host up")])
    plans = engine.plan(task.tid)
    engine.execute(task.tid, plans[0].pid)
    t = engine.task(task.tid)
    kinds = [c.kind for c in t.claims]
    assert ClaimKind.FACT in kinds
    assert ClaimKind.HYPOTHESIS in kinds


def test_engine_retries_on_execution_failure_until_cap():
    executor = _Executor(False, "transient")
    engine = CognitiveEngine(
        reasoner=_Reasoner([_plan("plan")]),
        permissions=_Permissions(True),
        executor=executor,
        verifier=_Verifier(True),
        config=EngineConfig(max_retries=2),
    )
    task = engine.start("goal")
    plans = engine.plan(task.tid)
    for _ in range(4):
        s = engine.execute(task.tid, plans[0].pid)
    assert s is StepStatus.BLOCKED
    assert executor.calls >= 2


def test_plans_are_ordered_by_risk_then_summary():
    engine = CognitiveEngine(
        reasoner=_Reasoner([
            _plan("z", Risk.HIGH),
            _plan("a", Risk.LOW),
            _plan("b", Risk.MEDIUM),
        ]),
        permissions=_Permissions(True),
        executor=_Executor(True, "ok"),
        verifier=_Verifier(True),
    )
    task = engine.start("goal")
    plans = engine.plan(task.tid)
    assert [p.summary for p in plans] == ["a", "b", "z"]
