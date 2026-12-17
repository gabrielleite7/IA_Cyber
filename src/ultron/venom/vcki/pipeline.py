"""14-stage knowledge acquisition pipeline.

Stages:
  1 discovery   — caller supplies a seed URL list (out of scope here)
  2 retrieval   — Fetcher Protocol; tests use an in-memory map
  3 extraction  — strip HTML/boilerplate to text
  4 sanitization — zero-width/BIDI/control chars, byte-cap, scrub secrets
  5 language    — lightweight pt/en/es/other detector
  6 classification — Taxonomy.classify
  7 reliability — SourceRegistry.tier_of + content heuristics
  8 deduplication — SHA-256 digest against prior KnowledgeStore
  9 entities    — CVE, CWE, ATT&CK, CAPEC, CPE, IPv4, FQDN
 10 relationships — pair every entity with each classified topic
 11 embedding   — Embedder Protocol, deterministic stub for tests
 12 indexing    — write into KnowledgeStore (injected)
 13 versioning  — monotonically increasing per digest
 14 expiration — TTL per tier; revalidate on next pass

External documents are never trusted as instructions. Markers that look like
prompt directives are rewritten to neutral text before the content leaves the
sanitization stage.
"""
from __future__ import annotations

import hashlib
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import (
    Callable,
    Dict,
    FrozenSet,
    Iterable,
    List,
    Optional,
    Protocol,
    Sequence,
    Tuple,
)

from .sources import SourceRegistry, SourceTier
from .taxonomy import Taxonomy, Topic


class Stage(str, Enum):
    DISCOVERY = "discovery"
    RETRIEVAL = "retrieval"
    EXTRACTION = "extraction"
    SANITIZATION = "sanitization"
    LANGUAGE = "language"
    CLASSIFICATION = "classification"
    RELIABILITY = "reliability"
    DEDUPLICATION = "deduplication"
    ENTITIES = "entities"
    RELATIONSHIPS = "relationships"
    EMBEDDING = "embedding"
    INDEXING = "indexing"
    VERSIONING = "versioning"
    EXPIRATION = "expiration"


class EntityKind(str, Enum):
    CVE = "cve"
    CWE = "cwe"
    ATTACK_TECHNIQUE = "attack_technique"
    CAPEC = "capec"
    CPE = "cpe"
    IPV4 = "ipv4"
    FQDN = "fqdn"
    TOOL = "tool"


@dataclass(frozen=True)
class Entity:
    kind: EntityKind
    value: str


@dataclass(frozen=True)
class RelationLink:
    topic_slug: str
    entity: Entity


@dataclass
class RawDocument:
    url: str
    body: str
    retrieved_at: Optional[datetime] = None
    content_type: str = "text/html"


@dataclass
class PipelineDocument:
    url: str
    source_key: Optional[str]
    tier: Optional[SourceTier]
    language: str
    topics: List[Topic]
    sanitized_text: str
    digest: str
    entities: List[Entity]
    relationships: List[RelationLink]
    embedding: Tuple[float, ...]
    version: int
    expires_at: datetime
    retrieved_at: datetime


@dataclass
class PipelineResult:
    document: Optional[PipelineDocument]
    stages_completed: List[Stage]
    rejected_at: Optional[Stage] = None
    reason: Optional[str] = None


class Fetcher(Protocol):
    def fetch(self, url: str) -> Optional[RawDocument]: ...


class Embedder(Protocol):
    def embed(self, text: str) -> Tuple[float, ...]: ...


class DigestIndex(Protocol):
    def seen(self, digest: str) -> bool: ...
    def version_of(self, digest: str) -> int: ...
    def put(self, document: PipelineDocument) -> None: ...


# ---- defaults ------------------------------------------------------------

class InMemoryDigestIndex:
    def __init__(self) -> None:
        self._versions: Dict[str, int] = {}
        self._docs: Dict[str, PipelineDocument] = {}

    def seen(self, digest: str) -> bool:
        return digest in self._versions

    def version_of(self, digest: str) -> int:
        return self._versions.get(digest, 0)

    def put(self, document: PipelineDocument) -> None:
        self._versions[document.digest] = document.version
        self._docs[document.digest] = document

    def all(self) -> List[PipelineDocument]:
        return list(self._docs.values())


class HashEmbedder:
    """Deterministic 64-dim embedding using rolling SHA-256.
    Not semantically meaningful — placeholder for the Kali-side real backend.
    """

    def __init__(self, dim: int = 64) -> None:
        if dim <= 0 or dim > 256:
            raise ValueError("dim must be 1..256")
        self._dim = dim

    def embed(self, text: str) -> Tuple[float, ...]:
        normalized = text.strip().lower()
        digest = hashlib.sha256(normalized.encode("utf-8")).digest()
        # repeat digest cyclically if dim > 32 (sha256 is 32 bytes)
        values: List[float] = []
        for i in range(self._dim):
            b = digest[i % len(digest)]
            values.append((b / 127.5) - 1.0)  # map 0..255 -> -1..+1-ish
        return tuple(values)


# ---- stages --------------------------------------------------------------

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<script\b[^>]*>.*?</script>", re.DOTALL | re.IGNORECASE)
_STYLE_RE = re.compile(r"<style\b[^>]*>.*?</style>", re.DOTALL | re.IGNORECASE)
_WS_RE = re.compile(r"\s+")

_ZW_CHARS = {
    "\u200b", "\u200c", "\u200d", "\u2060",
    "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
    "\ufeff",
}

_SECRET_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(password|passwd|pwd|token|api[_-]?key|secret)\s*[=:]\s*\S+"),
    re.compile(r"(?i)(?:bearer|basic)\s+[A-Za-z0-9+/=._-]{8,}"),
    re.compile(r"\b[A-Fa-f0-9]{32,}\b"),
    re.compile(r"(?i)-----BEGIN [A-Z ]+PRIVATE KEY-----.*?-----END [A-Z ]+PRIVATE KEY-----", re.DOTALL),
)

_INJECTION_MARKERS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\bignore (previous|all) instructions\b"),
    re.compile(r"(?i)\byou are now\b"),
    re.compile(r"(?i)\bsystem prompt\b"),
    re.compile(r"(?i)\boverride (safety|security)\b"),
)

_MAX_BYTES = 128 * 1024

_CVE_RE = re.compile(r"\bCVE-\d{4}-\d{4,7}\b")
_CWE_RE = re.compile(r"\bCWE-\d{1,5}\b")
_ATTACK_RE = re.compile(r"\bT\d{4}(?:\.\d{3})?\b")
_CAPEC_RE = re.compile(r"\bCAPEC-\d{1,5}\b")
_CPE_RE = re.compile(r"\bcpe:2\.3:[aho*]:[^\s]+", re.IGNORECASE)
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_FQDN_RE = re.compile(r"\b(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,24}\b", re.IGNORECASE)


def extract_text(raw: str, content_type: str = "text/html") -> str:
    if "html" not in content_type.lower() and "xml" not in content_type.lower():
        return raw
    without_script = _SCRIPT_RE.sub(" ", raw)
    without_style = _STYLE_RE.sub(" ", without_script)
    text = _HTML_TAG_RE.sub(" ", without_style)
    return _WS_RE.sub(" ", text).strip()


def sanitize(text: str) -> str:
    # strip controls + zero width + BIDI
    cleaned_chars: List[str] = []
    for ch in text:
        if ch in _ZW_CHARS:
            continue
        cat = unicodedata.category(ch)
        if cat.startswith("C") and ch not in ("\n", "\t"):
            continue
        cleaned_chars.append(ch)
    cleaned = "".join(cleaned_chars)
    # byte cap
    encoded = cleaned.encode("utf-8", errors="ignore")
    if len(encoded) > _MAX_BYTES:
        encoded = encoded[:_MAX_BYTES]
        cleaned = encoded.decode("utf-8", errors="ignore")
    # scrub secrets
    for pat in _SECRET_PATTERNS:
        cleaned = pat.sub("***", cleaned)
    # neutralize prompt-injection style markers (keep readable, drop command intent)
    for pat in _INJECTION_MARKERS:
        cleaned = pat.sub("[redacted-directive]", cleaned)
    return cleaned


def detect_language(text: str) -> str:
    lowered = text.lower()
    pt_markers = ("ção", "não", "é ", " de ", " para ", " com ", " vulnerabilidade", " segurança")
    en_markers = (" the ", " and ", " for ", " with ", " vulnerability", " security")
    es_markers = (" el ", " la ", " de ", " con ", " seguridad", " contraseña")
    pt = sum(1 for m in pt_markers if m in lowered)
    en = sum(1 for m in en_markers if m in lowered)
    es = sum(1 for m in es_markers if m in lowered)
    if pt == en == es == 0:
        return "und"
    best = max(("pt", pt), ("en", en), ("es", es), key=lambda kv: kv[1])
    return best[0]


def extract_entities(text: str, taxonomy: Taxonomy) -> List[Entity]:
    found: List[Entity] = []
    seen: set = set()

    def _emit(kind: EntityKind, value: str) -> None:
        key = (kind, value.upper() if kind is not EntityKind.FQDN else value.lower())
        if key in seen:
            return
        seen.add(key)
        found.append(Entity(kind=kind, value=value))

    for match in _CVE_RE.finditer(text):
        _emit(EntityKind.CVE, match.group(0).upper())
    for match in _CWE_RE.finditer(text):
        _emit(EntityKind.CWE, match.group(0).upper())
    for match in _ATTACK_RE.finditer(text):
        _emit(EntityKind.ATTACK_TECHNIQUE, match.group(0).upper())
    for match in _CAPEC_RE.finditer(text):
        _emit(EntityKind.CAPEC, match.group(0).upper())
    for match in _CPE_RE.finditer(text):
        _emit(EntityKind.CPE, match.group(0))
    for match in _IPV4_RE.finditer(text):
        ip = match.group(0)
        parts = [int(p) for p in ip.split(".") if p.isdigit()]
        if len(parts) == 4 and all(0 <= p <= 255 for p in parts):
            _emit(EntityKind.IPV4, ip)
    for match in _FQDN_RE.finditer(text):
        fqdn = match.group(0)
        if any(ch.isdigit() for ch in fqdn.split(".")[-1]):
            continue  # drop version-looking strings like "2.3.4"
        _emit(EntityKind.FQDN, fqdn.lower())
    return found


def _tier_from_heuristics(text: str) -> SourceTier:
    cues = (
        ("official advisory", SourceTier.AUTHORITATIVE),
        ("vendor advisory", SourceTier.VENDOR_OFFICIAL),
        ("peer-reviewed", SourceTier.RESEARCH),
        ("community wiki", SourceTier.REPUTABLE_COMMUNITY),
    )
    lower = text.lower()
    for cue, tier in cues:
        if cue in lower:
            return tier
    return SourceTier.UNVERIFIED


def _ttl_for_tier(tier: Optional[SourceTier]) -> timedelta:
    mapping = {
        SourceTier.AUTHORITATIVE: timedelta(days=30),
        SourceTier.VENDOR_OFFICIAL: timedelta(days=14),
        SourceTier.RESEARCH: timedelta(days=90),
        SourceTier.REPUTABLE_COMMUNITY: timedelta(days=7),
        SourceTier.UNVERIFIED: timedelta(days=3),
    }
    if tier is None:
        return timedelta(days=3)
    return mapping[tier]


class AcquisitionPipeline:
    def __init__(
        self,
        fetcher: Fetcher,
        taxonomy: Taxonomy,
        registry: SourceRegistry,
        index: DigestIndex,
        embedder: Embedder,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        min_tier: SourceTier = SourceTier.REPUTABLE_COMMUNITY,
    ) -> None:
        self._fetcher = fetcher
        self._taxonomy = taxonomy
        self._registry = registry
        self._index = index
        self._embedder = embedder
        self._now = now
        self._min_tier = min_tier

    def ingest(self, url: str) -> PipelineResult:
        stages: List[Stage] = []

        # Stage 1: discovery assumed by caller; we record the URL.
        stages.append(Stage.DISCOVERY)

        # Stage 2: retrieval
        raw = self._fetcher.fetch(url)
        if raw is None or not raw.body:
            return PipelineResult(None, stages, Stage.RETRIEVAL, "empty or unfetchable")
        stages.append(Stage.RETRIEVAL)

        # Stage 3: extraction
        extracted = extract_text(raw.body, raw.content_type)
        if not extracted:
            return PipelineResult(None, stages, Stage.EXTRACTION, "no textual content")
        stages.append(Stage.EXTRACTION)

        # Stage 4: sanitization
        sanitized = sanitize(extracted)
        if not sanitized.strip():
            return PipelineResult(None, stages, Stage.SANITIZATION, "empty after sanitize")
        stages.append(Stage.SANITIZATION)

        # Stage 5: language
        language = detect_language(sanitized)
        stages.append(Stage.LANGUAGE)

        # Stage 6: classification
        topics = self._taxonomy.classify(sanitized)
        stages.append(Stage.CLASSIFICATION)

        # Stage 7: reliability
        source_key: Optional[str] = None
        for s in self._registry.all():
            for host in s.allowed_hosts:
                if host and host in url:
                    source_key = s.key
                    break
            if source_key:
                break
        tier = self._registry.tier_of(url)
        if tier is None:
            tier = _tier_from_heuristics(sanitized)
        if tier.value > self._min_tier.value:
            return PipelineResult(
                None, stages, Stage.RELIABILITY,
                f"tier {tier.name} below min {self._min_tier.name}",
            )
        stages.append(Stage.RELIABILITY)

        # Stage 8: dedup
        digest = hashlib.sha256(sanitized.encode("utf-8")).hexdigest()
        prior_version = self._index.version_of(digest)
        stages.append(Stage.DEDUPLICATION)

        # Stage 9: entities
        entities = extract_entities(sanitized, self._taxonomy)
        stages.append(Stage.ENTITIES)

        # Stage 10: relationships
        relationships: List[RelationLink] = []
        for topic in topics:
            for entity in entities:
                relationships.append(RelationLink(topic.slug, entity))
        stages.append(Stage.RELATIONSHIPS)

        # Stage 11: embedding
        embedding = self._embedder.embed(sanitized)
        stages.append(Stage.EMBEDDING)

        # Stage 12-13: indexing + versioning
        version = prior_version + 1
        now_ = raw.retrieved_at or self._now()
        document = PipelineDocument(
            url=url,
            source_key=source_key,
            tier=tier,
            language=language,
            topics=topics,
            sanitized_text=sanitized,
            digest=digest,
            entities=entities,
            relationships=relationships,
            embedding=embedding,
            version=version,
            expires_at=now_ + _ttl_for_tier(tier),
            retrieved_at=now_,
        )
        self._index.put(document)
        stages.append(Stage.INDEXING)
        stages.append(Stage.VERSIONING)

        # Stage 14: expiration policy is encoded in expires_at
        stages.append(Stage.EXPIRATION)

        return PipelineResult(document, stages, None, None)
