"""Registry of authoritative cybersecurity sources with reliability tiers."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse


class SourceTier(int, Enum):
    """Lower is higher trust. 1 = authoritative, 5 = unverified."""
    AUTHORITATIVE = 1  # MITRE, NIST, CISA, OWASP official
    VENDOR_OFFICIAL = 2  # vendor security pages, GitHub Security Advisories
    RESEARCH = 3  # academic, CERT, ENISA reports
    REPUTABLE_COMMUNITY = 4  # PortSwigger Academy, HackTricks, Kali docs
    UNVERIFIED = 5  # blog posts, forums; never trusted blindly


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    tier: SourceTier
    base_url: str
    allowed_hosts: Tuple[str, ...] = field(default_factory=tuple)
    language: str = "en"
    note: str = ""


class SourceRegistry:
    def __init__(self) -> None:
        self._sources: Dict[str, Source] = {}

    def register(self, source: Source) -> None:
        if source.key in self._sources:
            raise ValueError(f"source {source.key!r} already registered")
        self._sources[source.key] = source

    def get(self, key: str) -> Optional[Source]:
        return self._sources.get(key)

    def all(self) -> List[Source]:
        return list(self._sources.values())

    def by_tier(self, tier: SourceTier) -> List[Source]:
        return [s for s in self._sources.values() if s.tier is tier]

    def tier_of(self, url: str) -> Optional[SourceTier]:
        host = (urlparse(url).hostname or "").lower()
        if not host:
            return None
        best: Optional[SourceTier] = None
        for source in self._sources.values():
            for allowed in source.allowed_hosts:
                allowed = allowed.lower()
                if host == allowed or host.endswith("." + allowed):
                    if best is None or source.tier.value < best.value:
                        best = source.tier
        return best

    def is_allowed(self, url: str) -> bool:
        return self.tier_of(url) is not None


def build_default_registry() -> SourceRegistry:
    reg = SourceRegistry()
    for src in (
        Source("mitre-attack", "MITRE ATT&CK", SourceTier.AUTHORITATIVE,
               "https://attack.mitre.org/", ("attack.mitre.org",)),
        Source("mitre-cwe", "MITRE CWE", SourceTier.AUTHORITATIVE,
               "https://cwe.mitre.org/", ("cwe.mitre.org",)),
        Source("nvd", "NIST NVD", SourceTier.AUTHORITATIVE,
               "https://nvd.nist.gov/", ("nvd.nist.gov", "services.nvd.nist.gov")),
        Source("nist-csrc", "NIST CSRC", SourceTier.AUTHORITATIVE,
               "https://csrc.nist.gov/", ("csrc.nist.gov", "nvlpubs.nist.gov")),
        Source("cisa", "CISA", SourceTier.AUTHORITATIVE,
               "https://www.cisa.gov/", ("cisa.gov", "www.cisa.gov")),
        Source("cve-org", "CVE.org", SourceTier.AUTHORITATIVE,
               "https://www.cve.org/", ("cve.org", "www.cve.org")),
        Source("owasp", "OWASP Foundation", SourceTier.AUTHORITATIVE,
               "https://owasp.org/", ("owasp.org",)),
        Source("ghsa", "GitHub Security Advisories", SourceTier.VENDOR_OFFICIAL,
               "https://github.com/advisories",
               ("github.com", "api.github.com")),
        Source("exploit-db", "Exploit-DB", SourceTier.VENDOR_OFFICIAL,
               "https://www.exploit-db.com/", ("exploit-db.com", "www.exploit-db.com")),
        Source("kali-docs", "Kali Linux Documentation", SourceTier.REPUTABLE_COMMUNITY,
               "https://www.kali.org/docs/",
               ("kali.org", "www.kali.org", "docs.kali.org")),
        Source("portswigger-academy", "PortSwigger Web Security Academy",
               SourceTier.REPUTABLE_COMMUNITY,
               "https://portswigger.net/web-security",
               ("portswigger.net",)),
        Source("usenix", "USENIX Security", SourceTier.RESEARCH,
               "https://www.usenix.org/conferences", ("usenix.org", "www.usenix.org")),
        Source("ieee-sp", "IEEE S&P", SourceTier.RESEARCH,
               "https://www.ieee-security.org/", ("ieee-security.org", "www.ieee-security.org")),
        Source("ccs", "ACM CCS", SourceTier.RESEARCH,
               "https://dl.acm.org/", ("dl.acm.org", "ccs.sigsac.org")),
    ):
        reg.register(src)
    return reg
