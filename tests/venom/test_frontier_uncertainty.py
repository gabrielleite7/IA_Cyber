import pytest

from ultron.venom.frontier import EvidenceItem, EvidenceKind, UncertaintyLedger


def test_fact_requires_source():
    ledger = UncertaintyLedger()
    with pytest.raises(ValueError):
        ledger.record(EvidenceItem(key="x", kind=EvidenceKind.FACT, statement="y"))


def test_fact_with_source_recorded():
    ledger = UncertaintyLedger()
    item = ledger.record(EvidenceItem(key="x", kind=EvidenceKind.FACT, statement="y", source="cmd"))
    assert item.kind is EvidenceKind.FACT


def test_hypothesis_triggers_disclosure():
    ledger = UncertaintyLedger()
    ledger.record(EvidenceItem(key="x", kind=EvidenceKind.HYPOTHESIS, statement="talvez afete AD"))
    assert ledger.has_uncertain() is True
    disclosure = ledger.disclose()
    assert "Hipótese" in disclosure


def test_no_disclosure_when_all_facts():
    ledger = UncertaintyLedger()
    ledger.record(EvidenceItem(key="a", kind=EvidenceKind.FACT, statement="v", source="pytest"))
    assert ledger.disclose() == ""


def test_promote_replaces_hypothesis_with_fact():
    ledger = UncertaintyLedger()
    ledger.record(EvidenceItem(key="x", kind=EvidenceKind.HYPOTHESIS, statement="s"))
    promoted = ledger.promote("x", source="nmap output")
    assert promoted is not None
    assert promoted.kind is EvidenceKind.FACT
    assert ledger.has_uncertain() is False


def test_summary_counts_by_kind():
    ledger = UncertaintyLedger()
    ledger.record(EvidenceItem("a", EvidenceKind.FACT, "x", source="s"))
    ledger.record(EvidenceItem("b", EvidenceKind.ASSUMPTION, "y"))
    ledger.record(EvidenceItem("c", EvidenceKind.HYPOTHESIS, "z"))
    s = ledger.summary()
    assert s["fact"] == 1
    assert s["assumption"] == 1
    assert s["hypothesis"] == 1
    assert s["unknown"] == 0
