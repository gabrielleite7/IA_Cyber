import pytest

from ultron.venom.presence import EventBus, TakeoverCoordinator, TakeoverPhase
from ultron.venom.presence.contract import EventType


def test_plan_creates_session_in_planned_phase():
    bus = EventBus()
    coord = TakeoverCoordinator(bus)
    s = coord.plan("enumerar host 10.0.0.5", ["ping", "nmap -sV", "report"])
    assert s.phase is TakeoverPhase.PLANNED
    assert s.current_step == 0


def test_full_happy_path_transitions():
    bus = EventBus()
    coord = TakeoverCoordinator(bus)
    s = coord.plan("obj", ["a", "b"])
    coord.transition(s.session_id, TakeoverPhase.AWAITING_AUTH)
    coord.transition(s.session_id, TakeoverPhase.RUNNING)
    coord.advance_step(s.session_id)
    coord.advance_step(s.session_id)
    coord.transition(s.session_id, TakeoverPhase.VALIDATING)
    coord.transition(s.session_id, TakeoverPhase.COMPLETED)
    assert coord.session(s.session_id).phase is TakeoverPhase.COMPLETED
    assert coord.session(s.session_id).finished_at is not None


def test_illegal_transition_raises():
    coord = TakeoverCoordinator(EventBus())
    s = coord.plan("obj", ["a"])
    coord.transition(s.session_id, TakeoverPhase.RUNNING)
    coord.transition(s.session_id, TakeoverPhase.COMPLETED if False else TakeoverPhase.VALIDATING)
    with pytest.raises(ValueError):
        # cannot go from VALIDATING back to PLANNED
        coord.transition(s.session_id, TakeoverPhase.PLANNED)


def test_advance_step_only_during_running():
    coord = TakeoverCoordinator(EventBus())
    s = coord.plan("obj", ["a"])
    with pytest.raises(ValueError):
        coord.advance_step(s.session_id)


def test_every_transition_emits_takeover_stage():
    bus = EventBus()
    seen = []
    bus.subscribe(lambda env: seen.append(env))
    coord = TakeoverCoordinator(bus)
    s = coord.plan("obj", ["a"])
    coord.transition(s.session_id, TakeoverPhase.RUNNING)
    coord.advance_step(s.session_id)
    stage_events = [e for e in seen if e.event.type is EventType.TAKEOVER_STAGE]
    assert len(stage_events) >= 3
