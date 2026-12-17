"""Tests for the knowledge acquisition primitives (Phase N)."""

from __future__ import annotations

from ultron.venom.kali.knowledge import (
    KnowledgeItem,
    KnowledgeStore,
    Reliability,
    sanitize_external_text,
)


def _item(**over) -> KnowledgeItem:
    base = {
        "source": "NVD",
        "subject": "vulnerabilidade",
        "title": "Apache HTTP Server mod_proxy SSRF",
        "content": "A flaw in mod_proxy allows SSRF under default configuration.",
        "url": "https://nvd.nist.gov/vuln/detail/CVE-2024-0001",
        "cve_id": "",
        "retrieved_at": 1.0,
        "reliability": Reliability.OFFICIAL,
    }
    base.update(over)
    return KnowledgeItem(**base)


def test_ingest_stores_new_item_and_extracts_identifiers() -> None:
    store = KnowledgeStore()
    stored, is_new = store.ingest(
        _item(
            content=(
                "CVE-2024-0001 affects Apache 2.4. See also MITRE technique "
                "T1190 (Exploit Public-Facing Application)."
            )
        )
    )
    assert is_new is True
    assert len(store) == 1
    # CVE and ATT&CK ids are pulled from the content when not set explicitly.
    assert stored.cve_id == "CVE-2024-0001"
    assert stored.attack_id == "T1190"


def test_duplicate_ingest_is_deduped_and_refreshes_timestamp() -> None:
    store = KnowledgeStore()
    stored_first, first_new = store.ingest(_item(retrieved_at=10.0))
    stored_second, second_new = store.ingest(_item(retrieved_at=20.0))

    assert first_new is True
    assert second_new is False
    assert len(store) == 1
    # The newer retrieved_at wins and replaces the old record.
    assert stored_second.retrieved_at == 20.0
    assert store.all()[0].retrieved_at == 20.0


def test_older_duplicate_does_not_overwrite_newer() -> None:
    store = KnowledgeStore()
    store.ingest(_item(retrieved_at=50.0))
    _, is_new = store.ingest(_item(retrieved_at=10.0))
    assert is_new is False
    assert store.all()[0].retrieved_at == 50.0


def test_query_helpers_are_deterministic() -> None:
    store = KnowledgeStore()
    store.ingest(_item(title="CVE-2024-AAAA Apache SSRF", retrieved_at=30.0))
    store.ingest(
        _item(
            title="CVE-2024-BBBB nginx",
            content="nginx memory disclosure",
            url="https://ghsa/CVE-2024-BBBB",
            cve_id="CVE-2024-BBBB",
            source="GHSA",
            retrieved_at=40.0,
        )
    )
    # Newest first.
    titles = [it.title for it in store.all()]
    assert titles[0].startswith("CVE-2024-BBBB")

    assert len(store.by_source("ghsa")) == 1
    assert len(store.by_cve("cve-2024-bbbb")) == 1
    assert store.search("nginx")[0].source == "GHSA"


def test_sanitize_strips_zero_width_and_caps_size() -> None:
    hostile = "normal\u200bmiddle\u202eend"
    assert sanitize_external_text(hostile) == "normalmiddleend"

    huge = "a" * (1024 * 1024)  # 1 MiB
    capped = sanitize_external_text(huge, max_bytes=1024)
    assert len(capped.encode("utf-8")) <= 1024


def test_items_are_frozen_but_updatable_via_new_record() -> None:
    item = _item()
    try:
        item.title = "nope"  # type: ignore[misc]
    except Exception:
        pass
    else:
        raise AssertionError("KnowledgeItem deveria ser imutavel (frozen=True)")
    enriched = item.with_extracted_identifiers()
    # Same digest when no identifiers were extracted, so dedup keeps one row.
    assert enriched.digest == item.digest
