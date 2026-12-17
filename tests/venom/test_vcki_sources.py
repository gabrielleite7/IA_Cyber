from ultron.venom.vcki import SourceTier, build_default_registry


def test_default_registry_has_authoritative_sources():
    reg = build_default_registry()
    tier1 = reg.by_tier(SourceTier.AUTHORITATIVE)
    keys = {s.key for s in tier1}
    for required in ("mitre-attack", "mitre-cwe", "nvd", "cisa", "owasp", "cve-org"):
        assert required in keys


def test_tier_of_known_host():
    reg = build_default_registry()
    assert reg.tier_of("https://attack.mitre.org/techniques/T1059/") is SourceTier.AUTHORITATIVE
    assert reg.tier_of("https://www.kali.org/docs/tools/nmap/") is SourceTier.REPUTABLE_COMMUNITY


def test_tier_of_unknown_host_is_none():
    reg = build_default_registry()
    assert reg.tier_of("https://random-blog.example/post") is None


def test_is_allowed_matches_registered_hosts_only():
    reg = build_default_registry()
    assert reg.is_allowed("https://nvd.nist.gov/vuln/detail/CVE-2024-0001") is True
    assert reg.is_allowed("https://evil.example/exploit") is False


def test_subdomain_matches_allowed_host():
    reg = build_default_registry()
    # services.nvd.nist.gov is an explicit allowed host; subdomain match still works
    assert reg.tier_of("https://services.nvd.nist.gov/rest/json/cves/2.0") is SourceTier.AUTHORITATIVE
