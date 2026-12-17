"""Knowledge pollers for external security feeds — transport-agnostic design.

Phase 6 of the master prompt asks VENOM to ingest knowledge from NVD,
MITRE ATT&CK, CISA, GitHub Advisories and Exploit-DB. Doing the actual
HTTP fetch here would:

1. require network access this container deliberately gates, and
2. tie the poller to a specific client library the rest of the stdlib-only
   VENOM layer doesn't ship.

So this module separates *what each feed looks like* from *how its bytes
get there*. A :class:`Poller` is given a ``fetch`` callable (any function
that returns bytes for a URL) and knows how to parse the response into
:class:`KnowledgeItem` records. In production you pass a thin wrapper
around ``urllib.request.urlopen``; in tests we pass a fake that returns
canned bytes. Either way the parsing rules and the dedup path are the
same, and the HTTP layer is swappable without touching the catalogue.

Parsers here are intentionally minimal — they only pull the fields VENOM
actually needs — and treat every string in the response as untrusted
data. They never execute content, never follow redirects on their own
(the caller's ``fetch`` decides), and run every extracted text through
:func:`sanitize_external_text` before handing it to the store.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .knowledge import KnowledgeItem, KnowledgeStore, Reliability, sanitize_external_text

Fetcher = Callable[[str], bytes]


@dataclass
class PollResult:
    """Return envelope so callers can count what each poll actually changed."""

    source: str
    fetched: int = 0           # items parsed from the response
    ingested: int = 0          # items newly stored
    refreshed: int = 0         # duplicates whose retrieved_at was bumped
    errors: list[str] = None   # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.errors is None:
            self.errors = []


class Poller:
    """Shared ingestion skeleton. Subclasses only have to parse the payload."""

    source: str = ""
    reliability: Reliability = Reliability.UNKNOWN
    subject: str = ""

    def __init__(self, fetch: Fetcher) -> None:
        self._fetch = fetch

    def poll(self, url: str, store: KnowledgeStore) -> PollResult:
        """Fetch ``url``, parse into items and ingest into ``store``."""
        result = PollResult(source=self.source)
        try:
            raw = self._fetch(url)
        except Exception as exc:  # noqa: BLE001 - we must never crash the loop
            result.errors.append(f"fetch_failed: {type(exc).__name__}")
            return result
        try:
            items = list(self._parse(raw, url))
        except Exception as exc:  # noqa: BLE001 - parser blows up on malformed feeds
            result.errors.append(f"parse_failed: {type(exc).__name__}")
            return result
        result.fetched = len(items)
        for item in items:
            _, is_new = store.ingest(item)
            if is_new:
                result.ingested += 1
            else:
                result.refreshed += 1
        return result

    # Subclass contract.
    def _parse(self, raw: bytes, url: str) -> Iterable[KnowledgeItem]:  # pragma: no cover
        raise NotImplementedError


class NvdCvePoller(Poller):
    """Parses the NVD 2.0 CVE JSON schema.

    Reference: https://nvd.nist.gov/developers/vulnerabilities. We only pull
    ``id``, English ``description`` and publication/modification dates.
    """

    source = "NVD"
    reliability = Reliability.OFFICIAL
    subject = "vulnerabilidade"

    def _parse(self, raw: bytes, url: str) -> Iterable[KnowledgeItem]:
        data = json.loads(raw.decode("utf-8", errors="ignore"))
        for entry in data.get("vulnerabilities", []):
            cve = entry.get("cve") or {}
            cve_id = str(cve.get("id", "")).strip()
            if not cve_id:
                continue
            description = _nvd_english_description(cve.get("descriptions") or [])
            published = str(cve.get("published", "") or cve.get("publishedDate", ""))
            yield KnowledgeItem(
                source=self.source,
                subject=self.subject,
                title=f"{cve_id}: {sanitize_external_text(description)[:120]}",
                content=sanitize_external_text(description),
                url=f"https://nvd.nist.gov/vuln/detail/{cve_id}",
                cve_id=cve_id,
                published_at=published,
                reliability=self.reliability,
                tags=("cve", "nvd"),
            )


def _nvd_english_description(descriptions: list[dict]) -> str:
    for item in descriptions:
        if str(item.get("lang", "")).lower() == "en":
            return str(item.get("value", ""))
    return str((descriptions[0] or {}).get("value", "")) if descriptions else ""


class GhsaPoller(Poller):
    """Parses the GitHub Advisories REST shape (array of advisory objects)."""

    source = "GHSA"
    reliability = Reliability.REPUTABLE
    subject = "vulnerabilidade"

    def _parse(self, raw: bytes, url: str) -> Iterable[KnowledgeItem]:
        data = json.loads(raw.decode("utf-8", errors="ignore"))
        if isinstance(data, dict):
            data = [data]
        for entry in data or []:
            if not isinstance(entry, dict):
                continue
            ghsa_id = str(entry.get("ghsa_id", "") or entry.get("id", ""))
            cve_id = ""
            for ident in entry.get("identifiers", []) or []:
                if str(ident.get("type", "")).upper() == "CVE":
                    cve_id = str(ident.get("value", ""))
                    break
            summary = str(entry.get("summary", "")).strip()
            description = str(entry.get("description", "") or summary)
            yield KnowledgeItem(
                source=self.source,
                subject=self.subject,
                title=sanitize_external_text(summary)[:160] or ghsa_id,
                content=sanitize_external_text(description),
                url=str(entry.get("html_url", "") or ""),
                cve_id=cve_id,
                published_at=str(entry.get("published_at", "")),
                reliability=self.reliability,
                tags=("ghsa", "advisory"),
            )


class CisaKevPoller(Poller):
    """Parses the CISA Known Exploited Vulnerabilities JSON feed."""

    source = "CISA"
    reliability = Reliability.OFFICIAL
    subject = "exploracao_ativa"

    def _parse(self, raw: bytes, url: str) -> Iterable[KnowledgeItem]:
        data = json.loads(raw.decode("utf-8", errors="ignore"))
        for entry in data.get("vulnerabilities", []):
            cve_id = str(entry.get("cveID", "")).strip()
            if not cve_id:
                continue
            vuln = str(entry.get("vulnerabilityName", "")).strip()
            desc = str(entry.get("shortDescription", "")).strip()
            yield KnowledgeItem(
                source=self.source,
                subject=self.subject,
                title=sanitize_external_text(vuln)[:160] or cve_id,
                content=sanitize_external_text(desc),
                url=f"https://www.cisa.gov/known-exploited-vulnerabilities-catalog#{cve_id}",
                cve_id=cve_id,
                published_at=str(entry.get("dateAdded", "")),
                reliability=self.reliability,
                tags=("kev", "cisa"),
            )


__all__ = [
    "CisaKevPoller",
    "Fetcher",
    "GhsaPoller",
    "NvdCvePoller",
    "PollResult",
    "Poller",
]
