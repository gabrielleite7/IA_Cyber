from ultron.venom.kali.investigation import Investigation, Phase
from ultron.venom.mentor import (
    AuthorisedScope,
    Confidence,
    MentorAgent,
    ScopeKind,
)


def _scope():
    return AuthorisedScope(
        labs_cidrs=("10.0.0.0/24", "192.168.56.0/24"),
        labs_domains=("lab.local",),
        own_hostnames=("kali",),
    )


def test_classify_authorised_ip():
    agent = MentorAgent(_scope())
    assert agent.classify("10.0.0.5") is ScopeKind.AUTHORISED_LAB


def test_classify_external_ip():
    agent = MentorAgent(_scope())
    assert agent.classify("8.8.8.8") is ScopeKind.EXTERNAL


def test_classify_authorised_domain():
    agent = MentorAgent(_scope())
    assert agent.classify("host.lab.local") is ScopeKind.AUTHORISED_LAB


def test_classify_own_hostname():
    agent = MentorAgent(_scope())
    assert agent.classify("kali") is ScopeKind.OWN_RESOURCE


def test_recommend_refuses_external_target():
    agent = MentorAgent(_scope())
    inv = Investigation(phase=Phase.RECON)
    rec = agent.recommend(inv, target="8.8.8.8")
    assert rec.allowed is False
    assert rec.scope is ScopeKind.EXTERNAL


def test_recommend_observed_when_finding_exists():
    agent = MentorAgent(_scope())
    inv = Investigation(phase=Phase.ENUMERATION)
    inv.targets.add("10.0.0.5")
    from ultron.venom.kali.investigation import Finding
    inv.findings.append(Finding(title="porta 445 aberta no 10.0.0.5"))
    rec = agent.recommend(inv, target="10.0.0.5")
    assert rec.allowed is True
    assert rec.confidence is Confidence.OBSERVED


def test_recommend_inferred_when_only_kb_hints():
    agent = MentorAgent(_scope())
    inv = Investigation(phase=Phase.RECON)
    inv.targets.add("10.0.0.5")
    rec = agent.recommend(inv, target="10.0.0.5", kb_next_steps=("rodar nmap -sV",))
    assert rec.confidence is Confidence.INFERRED
    assert "nmap" in rec.text
