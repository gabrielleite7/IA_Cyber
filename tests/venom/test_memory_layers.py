from datetime import datetime, timedelta, timezone

from ultron.venom.memory import Layer, MemoryManager


def _at(delta_hours=0):
    base = datetime(2026, 12, 17, 15, 0, tzinfo=timezone.utc)
    return base + timedelta(hours=delta_hours)


def test_remember_and_recall_single_layer():
    clock = iter([_at(h) for h in range(100)])
    mgr = MemoryManager(now=lambda: next(clock))
    mgr.remember(Layer.SEMANTIC, "SQL injection exploits unsanitized input")
    mgr.remember(Layer.SEMANTIC, "XSS runs attacker script in victim browser")
    hits = mgr.recall("sql injection", layers=[Layer.SEMANTIC])
    assert hits and "sql" in hits[0][0].text.lower()


def test_dedup_merges_near_duplicate_within_layer():
    clock = iter([_at(h) for h in range(100)])
    mgr = MemoryManager(now=lambda: next(clock))
    mgr.remember(Layer.SEMANTIC, "Kerberos ticket forging technique is called Golden Ticket")
    mgr.remember(Layer.SEMANTIC, "Kerberos ticket forging technique is called Golden Ticket")
    assert mgr.stats()[Layer.SEMANTIC.value] == 1


def test_scrub_removes_secret_from_text():
    mgr = MemoryManager()
    rec = mgr.remember(Layer.EPISODIC, "logged in with password=hunter2!!")
    assert "hunter2" not in rec.text


def test_expiry_drops_record_on_recall():
    clock = iter([_at(0), _at(1), _at(9999)])
    mgr = MemoryManager(now=lambda: next(clock))
    mgr.remember(Layer.WORKING, "transient note about today")
    hits1 = mgr.recall("transient", layers=[Layer.WORKING])
    assert hits1
    hits2 = mgr.recall("transient", layers=[Layer.WORKING])
    assert not hits2


def test_recall_ranks_by_relevance_and_recency():
    clock = iter([_at(h) for h in range(100)])
    mgr = MemoryManager(now=lambda: next(clock))
    mgr.remember(Layer.SEMANTIC, "nmap is a network scanner used for port discovery")
    mgr.remember(Layer.SEMANTIC, "burp suite inspects web traffic", confidence=0.9)
    hits = mgr.recall("nmap port scanner")
    assert hits[0][0].text.lower().startswith("nmap")


def test_consolidate_promotes_high_confidence_episodic():
    clock = iter([_at(h) for h in range(200)])
    mgr = MemoryManager(now=lambda: next(clock))
    rec = mgr.remember(Layer.EPISODIC, "o alvo 10.0.0.5 roda smb antigo", confidence=0.9)
    for _ in range(3):
        mgr.mark_used(rec.rid)
    stats = mgr.consolidate()
    assert stats["promoted"] == 1
    assert mgr.stats()[Layer.SEMANTIC.value] >= 1


def test_forget_matching_drops_records():
    mgr = MemoryManager()
    mgr.remember(Layer.PROFILE, "usuário prefere português do Brasil")
    mgr.remember(Layer.PROFILE, "usuário usa Kali Linux")
    dropped = mgr.forget_matching("kali")
    assert dropped == 1


def test_correct_updates_text_and_confidence():
    mgr = MemoryManager()
    rec = mgr.remember(Layer.PROFILE, "usa Ubuntu", confidence=0.5)
    updated = mgr.correct(rec.rid, "usa Kali Linux", confidence=0.9)
    assert updated is not None
    assert "kali" in updated.text.lower()
    assert updated.confidence == 0.9
