"""Knowledge acquisition primitives (Phase 6, stdlib-only).

This module is the minimum viable spine of the autonomous learning layer
the master prompt asks for: a typed, provenance-aware record for each
external piece of knowledge VENOM ingests, plus a small, in-memory store
with deterministic deduplication and tag/source queries.

Explicit non-goals for this slice:

* No HTTP fetching. Feed polling (NVD / MITRE ATT&CK / CISA / GHSA /
  Exploit-DB) happens in a later PR that depends on the heavy engine stack
  and must be validated on the user's Kali box. Here the ingestion boundary
  takes already-fetched bytes/strings and turns them into records the rest
  of the system can reason about.
* No embeddings. Semantic recall belongs on top of this, backed by Supabase
  + pgvector. Keeping the primitive stdlib-only lets the unit suite run
  without the heavy stack, like the rest of ``tests/venom/``.

What callers get today:

* A :class:`KnowledgeItem` dataclass with the fields every stored item
  *must* carry (source, URL, subject, retrieved_at, reliability, and the
  CVE/ATT&CK identifier when applicable).
* A :class:`KnowledgeStore` that deduplicates by content hash, so the same
  advisory re-ingested from two mirrors does not pollute the base. Store
  queries are deterministic (sorted by ``retrieved_at`` desc, then id).
* :func:`sanitize_external_text` to strip zero-width characters and cap
  size *before* the content is persisted, matching the master prompt's
  "treat external content as untrusted data" requirement.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from enum import Enum


class Reliability(str, Enum):
    """How much we should trust a source at face value."""

    OFFICIAL = "official"        # NVD, CISA, MITRE, vendor advisories
    REPUTABLE = "reputable"      # GitHub Advisories, well-known publications
    COMMUNITY = "community"      # blogs, forums, self-published write-ups
    UNKNOWN = "unknown"          # not classified yet; treat with caution


# Reasonable upper bound: enough for full advisories, small enough that a
# runaway ingest cannot blow up memory. Callers can slice before passing in.
MAX_ITEM_BYTES = 128 * 1024  # 128 KiB


# Characters that have no business in stored intelligence content but are a
# common injection carrier (zero-width spaces, BIDI overrides, LTR/RTL marks).
_INVISIBLES = re.compile(
    "["
    "\u200b-\u200f"      # ZWSP, ZWNJ, ZWJ, LTR mark, RTL mark
    "\u202a-\u202e"      # LRE, RLE, PDF, LRO, RLO
    "\u2060-\u206f"      # word joiner and friends
    "\ufeff"             # BOM
    "]"
)
_CVE_RE = re.compile(r"\bCVE-\d{4}-\d{4,}\b", re.I)
_ATTACK_RE = re.compile(r"\bT\d{4}(?:\.\d{3})?\b")


def sanitize_external_text(text: str, *, max_bytes: int = MAX_ITEM_BYTES) -> str:
    """Return ``text`` safe to persist.

    * Strips zero-width / BIDI characters commonly used to smuggle prompt
      injections past a reader.
    * Hard-caps size in *bytes*, not characters, so a multi-byte flood can't
      slip through.
    """
    if not text:
        return ""
    cleaned = _INVISIBLES.sub("", text)
    encoded = cleaned.encode("utf-8")
    if len(encoded) <= max_bytes:
        return cleaned
    return encoded[:max_bytes].decode("utf-8", errors="ignore")


@dataclass(frozen=True)
class KnowledgeItem:
    """A single piece of external knowledge with full provenance.

    Immutable on purpose: once ingested, the store never rewrites records,
    only supersedes them with a new item carrying a later ``retrieved_at``.
    """

    source: str                                     # e.g. "NVD", "MITRE", "CISA"
    subject: str                                    # short pt-BR topic label
    title: str
    content: str
    url: str = ""
    cve_id: str = ""
    attack_id: str = ""                             # ATT&CK technique id if any
    published_at: str = ""                          # ISO 8601 if the feed gave it
    retrieved_at: float = field(default_factory=time.time)
    reliability: Reliability = Reliability.UNKNOWN
    tags: tuple[str, ...] = ()

    @property
    def digest(self) -> str:
        """Content fingerprint used for dedup."""
        h = hashlib.sha256()
        for part in (self.source, self.url, self.title, self.content):
            h.update(part.encode("utf-8", errors="ignore"))
            h.update(b"\x1f")  # unit separator
        return h.hexdigest()

    def with_extracted_identifiers(self) -> "KnowledgeItem":
        """Return a copy with ``cve_id``/``attack_id`` filled in from content when missing."""
        cve = self.cve_id or _match_first(_CVE_RE, f"{self.title}\n{self.content}")
        attack = self.attack_id or _match_first(_ATTACK_RE, f"{self.title}\n{self.content}")
        if cve == self.cve_id and attack == self.attack_id:
            return self
        return KnowledgeItem(
            source=self.source,
            subject=self.subject,
            title=self.title,
            content=self.content,
            url=self.url,
            cve_id=cve,
            attack_id=attack,
            published_at=self.published_at,
            retrieved_at=self.retrieved_at,
            reliability=self.reliability,
            tags=self.tags,
        )


@dataclass
class KnowledgeStore:
    """In-memory, append-mostly store with hash-based dedup."""

    _items: dict[str, KnowledgeItem] = field(default_factory=dict)

    def ingest(self, item: KnowledgeItem) -> tuple[KnowledgeItem, bool]:
        """Add or refresh an item. Returns ``(stored_item, is_new)``.

        Rules:

        * If ``digest`` was never seen, store and return ``(item, True)``.
        * If seen, keep the newest ``retrieved_at`` and return ``(kept, False)``.
          The field returned is the one now in the store, which is important
          when the caller wants to know what the UI should actually display.
        """
        enriched = item.with_extracted_identifiers()
        existing = self._items.get(enriched.digest)
        if existing is None:
            self._items[enriched.digest] = enriched
            return enriched, True
        if enriched.retrieved_at > existing.retrieved_at:
            self._items[enriched.digest] = enriched
            return enriched, False
        return existing, False

    def __len__(self) -> int:
        return len(self._items)

    def all(self) -> list[KnowledgeItem]:
        """Return every item, newest first (stable tiebreak on digest)."""
        return sorted(
            self._items.values(),
            key=lambda it: (-it.retrieved_at, it.digest),
        )

    def by_cve(self, cve: str) -> list[KnowledgeItem]:
        needle = cve.upper()
        return [it for it in self.all() if it.cve_id.upper() == needle]

    def by_source(self, source: str) -> list[KnowledgeItem]:
        needle = source.lower()
        return [it for it in self.all() if it.source.lower() == needle]

    def search(self, query: str, *, limit: int = 20) -> list[KnowledgeItem]:
        """Simple deterministic text search, case-insensitive.

        Matches the query across title, subject, content and tags. Not a
        semantic search — that lives on top of Supabase/pgvector and is a
        follow-up PR. This method is only here so the rest of the system
        has a predictable, testable retrieval baseline.
        """
        if not query:
            return self.all()[:limit]
        q = query.lower()
        hits = []
        for item in self.all():
            if (
                q in item.title.lower()
                or q in item.subject.lower()
                or q in item.content.lower()
                or any(q in t.lower() for t in item.tags)
            ):
                hits.append(item)
            if len(hits) >= limit:
                break
        return hits


def _match_first(pattern: re.Pattern[str], text: str) -> str:
    match = pattern.search(text or "")
    return match.group(0).upper() if match else ""


__all__ = [
    "KnowledgeItem",
    "KnowledgeStore",
    "Reliability",
    "MAX_ITEM_BYTES",
    "sanitize_external_text",
]
