from ultron.venom.presence import EventBus, PeekPriority, PeekShelf
from ultron.venom.presence.contract import EventType


def test_show_emits_event_and_lists_card():
    bus = EventBus()
    seen = []
    bus.subscribe(lambda env: seen.append(env))
    shelf = PeekShelf(bus)
    card = shelf.show(title="CVE", body="novo CVE", priority=PeekPriority.WARNING)
    assert card in shelf.alive()
    assert seen and seen[-1].event.type is EventType.PEEK_SHOWN


def test_dismiss_emits_event():
    bus = EventBus()
    seen = []
    bus.subscribe(lambda env: seen.append(env))
    shelf = PeekShelf(bus)
    card = shelf.show(title="x", body="y")
    shelf.dismiss(card.card_id)
    types = [e.event.type for e in seen]
    assert EventType.PEEK_DISMISSED in types


def test_tick_expires_unpinned_cards():
    clock = [1000.0]
    shelf = PeekShelf(EventBus(), now=lambda: clock[0])
    card = shelf.show(title="x", body="y", ttl_s=5.0)
    clock[0] += 10.0
    expired = shelf.tick()
    assert card.card_id in expired
    assert not shelf.alive()


def test_pinned_card_survives_tick():
    clock = [1000.0]
    shelf = PeekShelf(EventBus(), now=lambda: clock[0])
    card = shelf.show(title="x", body="y", ttl_s=1.0)
    shelf.pin(card.card_id)
    clock[0] += 60.0
    shelf.tick()
    assert card in shelf.alive()


def test_shelf_evicts_oldest_when_full():
    shelf = PeekShelf(EventBus(), max_cards=2)
    a = shelf.show(title="a", body="")
    b = shelf.show(title="b", body="")
    c = shelf.show(title="c", body="")  # triggers eviction of `a`
    ids = {card.card_id for card in shelf.alive()}
    assert a.card_id not in ids
    assert {b.card_id, c.card_id} <= ids
