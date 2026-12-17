"""Five coordinated memory layers.

Episodic   — conversations, terminal activity, events
Semantic   — cybersecurity knowledge and concepts
Procedural — workflows, playbooks, operational know-how
Profile    — user preferences, objectives, projects, progression
Working    — current session: open apps, running tasks, active investigation

All layers share the same record shape (MemoryRecord). Each layer applies its
own retention policy and relevance scorer. A MemoryManager coordinates writes
and cross-layer retrieval and runs the consolidation sweep.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple


class Layer(str, Enum):
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROCEDURAL = "procedural"
    PROFILE = "profile"
    WORKING = "working"


@dataclass
class MemoryRecord:
    rid: str
    layer: Layer
    text: str
    created_at: datetime
    updated_at: datetime
    tags: Tuple[str, ...] = field(default_factory=tuple)
    confidence: float = 0.5           # 0..1
    provenance: Optional[str] = None  # URL or source_key
    expires_at: Optional[datetime] = None
    uses: int = 0                     # times retrieved

    def is_expired(self, now: datetime) -> bool:
        return self.expires_at is not None and self.expires_at <= now


_SECRET_RE = re.compile(
    r"(?i)(password|passwd|pwd|token|api[_-]?key|secret|bearer)\s*[=:]\s*\S+"
)


def _scrub(text: str) -> str:
    return _SECRET_RE.sub(r"\1=***", text)


def _record_id(layer: Layer, text: str, created_at: datetime) -> str:
    key = f"{layer.value}|{text}|{created_at.isoformat()}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def _tokenize(text: str) -> List[str]:
    return [t for t in re.findall(r"[a-zA-Z0-9_\-]{2,}", text.lower())]


def _jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    aset, bset = set(a), set(b)
    if not aset or not bset:
        return 0.0
    return len(aset & bset) / len(aset | bset)


@dataclass
class _LayerPolicy:
    ttl: Optional[timedelta]
    max_records: int
    dedup_threshold: float  # jaccard above which two records are deduped


_POLICIES: Dict[Layer, _LayerPolicy] = {
    Layer.EPISODIC:   _LayerPolicy(ttl=timedelta(days=180), max_records=5000, dedup_threshold=0.92),
    Layer.SEMANTIC:   _LayerPolicy(ttl=None,                 max_records=20000, dedup_threshold=0.85),
    Layer.PROCEDURAL: _LayerPolicy(ttl=None,                 max_records=2000, dedup_threshold=0.80),
    Layer.PROFILE:    _LayerPolicy(ttl=None,                 max_records=500,   dedup_threshold=0.70),
    Layer.WORKING:    _LayerPolicy(ttl=timedelta(hours=8),  max_records=256,   dedup_threshold=0.90),
}


class MemoryManager:
    """Thread-unsafe in-memory layered store. Supabase binding is additive."""

    def __init__(self, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._now = now
        self._records: Dict[Layer, Dict[str, MemoryRecord]] = {layer: {} for layer in Layer}

    # ---- writes ---------------------------------------------------------

    def remember(
        self,
        layer: Layer,
        text: str,
        *,
        tags: Sequence[str] = (),
        confidence: float = 0.5,
        provenance: Optional[str] = None,
        expires_at: Optional[datetime] = None,
    ) -> MemoryRecord:
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be in [0,1]")
        cleaned = _scrub(text).strip()
        if not cleaned:
            raise ValueError("empty text after scrub")
        now = self._now()
        policy = _POLICIES[layer]
        ttl_expiry = now + policy.ttl if policy.ttl else None
        effective_expiry = expires_at or ttl_expiry

        # dedup against existing records in the same layer
        tokens = _tokenize(cleaned)
        for rec in self._records[layer].values():
            if rec.is_expired(now):
                continue
            if _jaccard(tokens, _tokenize(rec.text)) >= policy.dedup_threshold:
                rec.updated_at = now
                rec.confidence = max(rec.confidence, confidence)
                merged_tags = tuple(dict.fromkeys(list(rec.tags) + list(tags)))
                rec.tags = merged_tags
                if provenance and not rec.provenance:
                    rec.provenance = provenance
                if effective_expiry and (
                    rec.expires_at is None or effective_expiry > rec.expires_at
                ):
                    rec.expires_at = effective_expiry
                return rec

        rid = _record_id(layer, cleaned, now)
        rec = MemoryRecord(
            rid=rid,
            layer=layer,
            text=cleaned,
            created_at=now,
            updated_at=now,
            tags=tuple(dict.fromkeys(tags)),
            confidence=confidence,
            provenance=provenance,
            expires_at=effective_expiry,
        )
        self._records[layer][rid] = rec
        self._enforce_capacity(layer)
        return rec

    # ---- deletes --------------------------------------------------------

    def forget(self, rid: str) -> bool:
        for bucket in self._records.values():
            if rid in bucket:
                del bucket[rid]
                return True
        return False

    def forget_matching(self, text_contains: str) -> int:
        count = 0
        for bucket in self._records.values():
            for rid, rec in list(bucket.items()):
                if text_contains.lower() in rec.text.lower():
                    del bucket[rid]
                    count += 1
        return count

    # ---- reads ----------------------------------------------------------

    def recall(
        self,
        query: str,
        *,
        layers: Optional[Sequence[Layer]] = None,
        limit: int = 10,
    ) -> List[Tuple[MemoryRecord, float]]:
        now = self._now()
        target_layers = layers or list(Layer)
        q_tokens = _tokenize(query)
        scored: List[Tuple[MemoryRecord, float]] = []
        for layer in target_layers:
            for rec in self._records[layer].values():
                if rec.is_expired(now):
                    continue
                relevance = self._relevance(q_tokens, rec, now)
                if relevance > 0.0:
                    scored.append((rec, relevance))
        scored.sort(key=lambda kv: kv[1], reverse=True)
        return scored[:limit]

    def _relevance(
        self, q_tokens: Sequence[str], rec: MemoryRecord, now: datetime
    ) -> float:
        # Jaccard * recency * confidence.
        text_tokens = _tokenize(rec.text)
        jac = _jaccard(q_tokens, text_tokens)
        if jac == 0.0:
            return 0.0
        age_hours = max(0.0, (now - rec.updated_at).total_seconds() / 3600.0)
        recency = 1.0 / (1.0 + age_hours / 48.0)
        use_boost = 1.0 + min(rec.uses, 10) * 0.02
        return jac * recency * (0.5 + 0.5 * rec.confidence) * use_boost

    def mark_used(self, rid: str) -> None:
        for bucket in self._records.values():
            if rid in bucket:
                bucket[rid].uses += 1
                return

    def correct(self, rid: str, new_text: str, *, confidence: float = 0.6) -> Optional[MemoryRecord]:
        for bucket in self._records.values():
            if rid in bucket:
                rec = bucket[rid]
                rec.text = _scrub(new_text).strip()
                rec.confidence = max(rec.confidence, confidence)
                rec.updated_at = self._now()
                return rec
        return None

    # ---- maintenance ----------------------------------------------------

    def consolidate(self) -> Dict[str, int]:
        """Promote high-confidence episodic memories to semantic and expire stale ones."""
        now = self._now()
        promoted = 0
        expired = 0
        for layer, bucket in self._records.items():
            for rid, rec in list(bucket.items()):
                if rec.is_expired(now):
                    del bucket[rid]
                    expired += 1
        for rid, rec in list(self._records[Layer.EPISODIC].items()):
            if rec.confidence >= 0.8 and rec.uses >= 3:
                self.remember(
                    Layer.SEMANTIC,
                    rec.text,
                    tags=rec.tags + ("consolidated",),
                    confidence=min(rec.confidence, 0.9),
                    provenance=rec.provenance,
                )
                promoted += 1
        return {"promoted": promoted, "expired": expired}

    def _enforce_capacity(self, layer: Layer) -> None:
        bucket = self._records[layer]
        policy = _POLICIES[layer]
        if len(bucket) <= policy.max_records:
            return
        ranked = sorted(bucket.values(), key=lambda r: (r.confidence, r.uses, r.updated_at))
        overflow = len(bucket) - policy.max_records
        for rec in ranked[:overflow]:
            bucket.pop(rec.rid, None)

    # ---- introspection --------------------------------------------------

    def stats(self) -> Dict[str, int]:
        return {layer.value: len(bucket) for layer, bucket in self._records.items()}

    def layer_records(self, layer: Layer) -> List[MemoryRecord]:
        return list(self._records[layer].values())
