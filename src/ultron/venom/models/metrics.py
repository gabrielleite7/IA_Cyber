"""Usage metrics for every model call.

Writes are append-only; reads are aggregates. Stored in process memory; the
production ledger syncs to Supabase through an adapter not included here.
"""
from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .provider import ModelTier


@dataclass(frozen=True)
class CallRecord:
    at: float
    tier: ModelTier
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    outcome: str                   # "ok" | "error" | "fallback"
    reason: str = ""


class MetricsLedger:
    def __init__(self, *, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._records: List[CallRecord] = []

    def record(
        self,
        *,
        tier: ModelTier,
        model: str,
        input_tokens: int,
        output_tokens: int,
        latency_ms: int,
        outcome: str,
        reason: str = "",
    ) -> CallRecord:
        rec = CallRecord(
            at=self._clock(),
            tier=tier,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            outcome=outcome,
            reason=reason,
        )
        self._records.append(rec)
        return rec

    def records(self) -> List[CallRecord]:
        return list(self._records)

    def summary(self) -> Dict[str, Dict[str, int]]:
        by_tier: Dict[str, Dict[str, int]] = defaultdict(lambda: {
            "calls": 0, "input_tokens": 0, "output_tokens": 0,
            "latency_ms_total": 0, "ok": 0, "error": 0, "fallback": 0,
        })
        for r in self._records:
            b = by_tier[r.tier.value]
            b["calls"] += 1
            b["input_tokens"] += r.input_tokens
            b["output_tokens"] += r.output_tokens
            b["latency_ms_total"] += r.latency_ms
            if r.outcome in b:
                b[r.outcome] += 1
        for b in by_tier.values():
            b["latency_ms_avg"] = b["latency_ms_total"] // max(1, b["calls"])
        return dict(by_tier)
