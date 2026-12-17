from datetime import datetime, timezone, timedelta

from ultron.venom.awareness import AwarenessEngine, Event, EventSource
from ultron.venom.initiative import InitiativeEngine, OpportunityKind
from ultron.venom.proactive import ProactiveEngine, Opportunity as ProactiveOpportunity


def _awareness(objective=None, targets=()):
    eng = AwarenessEngine(now=lambda: datetime(2026, 12, 17, tzinfo=timezone.utc))
    if objective:
        eng.set_objective(objective)
    for t in targets:
        eng.push(Event(
            source=EventSource.INVESTIGATION,
            at=datetime(2026, 12, 17, tzinfo=timezone.utc),
            kind="target",
            payload={"target": t},
        ))
    return eng


def test_recurring_error_yields_opportunity():
    initiative = InitiativeEngine(ProactiveEngine())
    snap = _awareness().snapshot()
    errors = ["connection refused"] * 3
    opps = initiative.scan(snapshot=snap, terminal_errors=errors)
    kinds = [o.kind for o in opps]
    assert OpportunityKind.RECURRING_ERROR in kinds


def test_new_intel_only_when_topic_matches_objective():
    initiative = InitiativeEngine(ProactiveEngine())
    snap = _awareness(objective="pentest em active directory").snapshot()
    opps = initiative.scan(
        snapshot=snap,
        newly_ingested_topics=["active directory kerberos abuse", "unrelated topic"],
    )
    kinds = [(o.kind, o.topic) for o in opps]
    assert any(k is OpportunityKind.NEW_INTEL and "active" in t for k, t in kinds)
    assert not any(k is OpportunityKind.NEW_INTEL and "unrelated" in t for k, t in kinds)


def test_propose_runs_proactive_gates():
    pe = ProactiveEngine()
    initiative = InitiativeEngine(pe)
    snap = _awareness().snapshot()
    opps = initiative.scan(snapshot=snap, terminal_errors=["x"] * 5)
    assert opps
    result = initiative.propose(opps[0])
    # If score passes threshold, we get an Opportunity; if below, a Verdict.
    from ultron.venom.proactive import Verdict
    assert isinstance(result, (ProactiveOpportunity, Verdict))
