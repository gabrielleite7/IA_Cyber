from ultron.venom.vcki import (
    Domain,
    Relation,
    Topic,
    Taxonomy,
    build_default_taxonomy,
)


def test_default_taxonomy_populated():
    tax = build_default_taxonomy()
    assert len(tax) >= 30
    assert "pentest" in tax
    assert "owasp" in tax


def test_resolve_by_alias_is_case_insensitive():
    tax = build_default_taxonomy()
    t = tax.resolve("Active Directory")
    assert t is not None and t.slug == "active-directory"
    t2 = tax.resolve("ntlm")
    assert t2 is not None and t2.slug == "active-directory"


def test_classify_returns_relevant_topics():
    tax = build_default_taxonomy()
    results = tax.classify("Scan the AD domain controller for Kerberos abuse")
    slugs = [t.slug for t in results]
    assert "active-directory" in slugs


def test_neighbours_respect_relation_filter():
    tax = build_default_taxonomy()
    parents = tax.neighbours("dns", Relation.PARENT)
    assert any(t.slug == "networking" for t in parents)


def test_add_topic_rejects_duplicate():
    tax = Taxonomy()
    tax.add_topic(Topic("x", "X", Domain.SYSTEM))
    try:
        tax.add_topic(Topic("x", "X again", Domain.SYSTEM))
    except ValueError:
        return
    assert False, "expected ValueError"


def test_add_edge_requires_both_endpoints():
    tax = Taxonomy()
    tax.add_topic(Topic("a", "A", Domain.SYSTEM))
    try:
        tax.add_edge("a", Relation.RELATED, "b")
    except KeyError:
        return
    assert False, "expected KeyError"
