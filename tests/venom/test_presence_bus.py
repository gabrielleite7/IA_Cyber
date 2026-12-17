from ultron.venom.presence import EventBus, EventType, VenomEvent
from ultron.venom.presence.contract import EventEnvelope


def test_envelope_roundtrip_json():
    env = EventEnvelope(
        schema="1.0.0", sequence=1,
        event=VenomEvent(type=EventType.STATE_CHANGED, payload={"tone": "focused"}),
        at=1700000000.0, id="abc",
    )
    rt = EventEnvelope.from_json(env.to_json())
    assert rt.sequence == 1
    assert rt.event.type is EventType.STATE_CHANGED
    assert rt.event.payload["tone"] == "focused"


def test_bus_publishes_and_increments_sequence():
    bus = EventBus()
    seen = []
    bus.subscribe(lambda env: seen.append(env))
    bus.publish(VenomEvent(EventType.VOICE_STARTED))
    bus.publish(VenomEvent(EventType.VOICE_FINISHED))
    assert len(seen) == 2
    assert seen[0].sequence == 1
    assert seen[1].sequence == 2
    assert bus.sequence == 2


def test_bus_unsubscribe_stops_delivery():
    bus = EventBus()
    seen = []
    unsub = bus.subscribe(lambda env: seen.append(env))
    bus.publish(VenomEvent(EventType.STATE_CHANGED))
    unsub()
    bus.publish(VenomEvent(EventType.STATE_CHANGED))
    assert len(seen) == 1


def test_bus_replay_since_returns_missing_envelopes():
    bus = EventBus(replay_size=4)
    for _ in range(3):
        bus.publish(VenomEvent(EventType.TASK_PROGRESS, {"pct": 1}))
    missed = bus.since(sequence=1)
    assert [e.sequence for e in missed] == [2, 3]


def test_bus_bounded_replay():
    bus = EventBus(replay_size=2)
    for _ in range(5):
        bus.publish(VenomEvent(EventType.TASK_PROGRESS))
    assert len(bus.since(0)) == 2
