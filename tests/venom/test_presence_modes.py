import pytest

from ultron.venom.presence import EventBus, PresenceEngine, PresenceMode
from ultron.venom.presence.contract import EventType


def test_initial_mode_is_floating_orb():
    eng = PresenceEngine(EventBus())
    assert eng.state.mode is PresenceMode.FLOATING_ORB


def test_legal_transition_emits_event():
    bus = EventBus()
    seen = []
    bus.subscribe(lambda env: seen.append(env))
    eng = PresenceEngine(bus)
    eng.set_mode(PresenceMode.SYMBIOTIC_ISLAND)
    assert seen and seen[-1].event.type is EventType.PRESENCE_MODE_CHANGED
    assert seen[-1].event.payload["to"] == "symbiotic_island"


def test_illegal_transition_raises():
    eng = PresenceEngine(EventBus())
    eng.set_mode(PresenceMode.HIDDEN)
    with pytest.raises(ValueError):
        eng.set_mode(PresenceMode.TAKEOVER)


def test_resize_rejects_non_positive():
    eng = PresenceEngine(EventBus())
    with pytest.raises(ValueError):
        eng.resize(0, 10)


def test_opacity_is_clamped():
    eng = PresenceEngine(EventBus())
    eng.set_opacity(-1)
    assert eng.state.opacity == 0.1
    eng.set_opacity(10)
    assert eng.state.opacity == 1.0
