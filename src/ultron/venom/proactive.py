"""Proactive engine for VENOM (Phase 16).

Decides whether VENOM should speak up on its own. The master prompt is
specific: VENOM must notice useful things (a vulnerability in scope, a
recurring mistake, a workflow improvement) *and* know when to stay
silent. The rules here are deterministic and auditable — no LLM
guessing — so a user who sees a proactive message can always ask
"why?" and get a concrete answer.

Design:

* Each event is a :class:`Signal` with a source, topic, score (0–1) and
  the raw evidence that justified it. The cognitive layer can turn a
  terminal observation, a CVE ingest or a memory write into a Signal
  before handing it to the engine.
* :class:`ProactiveEngine` applies four gates in order — quiet hours,
  per-topic cooldown, relevance threshold, duplicate suppression — and
  returns an :class:`Opportunity` (speak up) or a reason to stay silent.
* Feedback (:meth:`record_feedback`) raises or lowers the relevance of
  the originating topic so the user teaches it without touching code.

Everything here is stdlib-only and runs without the heavy stack, so the
unit suite covers all of the gating logic deterministically.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from datetime import datetime, time as dtime
from enum import Enum


class Verdict(str, Enum):
    SPEAK = "speak"
    QUIET_HOURS = "quiet_hours"
    COOLDOWN = "cooldown"
    BELOW_THRESHOLD = "below_threshold"
    DUPLICATE = "duplicate"


@dataclass(frozen=True)
class Signal:
    """One candidate thing VENOM could mention."""

    source: str                    # e.g. "cve_poller", "terminal_observer"
    topic: str                     # short pt-BR label the UI shows
    score: float                   # 0.0 \u2013 1.0; higher = more relevant
    evidence: str = ""             # one-line human-readable justification
    at: float = field(default_factory=time.time)

    @property
    def digest(self) -> str:
        h = hashlib.sha256()
        for part in (self.source, self.topic, self.evidence):
            h.update(part.encode("utf-8", errors="ignore"))
            h.update(b"\x1f")
        return h.hexdigest()


@dataclass
class Opportunity:
    """A signal the engine decided to voice. Carries the reasoning explicitly."""

    signal: Signal
    reason: str                    # pt-BR explanation, what the UI can echo
    verdict: Verdict = Verdict.SPEAK


@dataclass
class QuietHours:
    """Local-time window where only critical signals break through.

    ``critical_threshold`` lets a true emergency (an active CVE in the
    user's scope) still get through: scores >= this value bypass quiet
    hours but still respect per-topic cooldown.
    """

    start: dtime = dtime(22, 0)
    end: dtime = dtime(8, 0)
    critical_threshold: float = 0.9

    def contains(self, moment: datetime) -> bool:
        t = moment.time()
        if self.start <= self.end:
            return self.start <= t < self.end
        # Overnight range (e.g. 22:00 \u2013 08:00 next day).
        return t >= self.start or t < self.end


@dataclass
class ProactiveEngine:
    """Gating + scoring + dedup. One engine per user profile."""

    threshold: float = 0.55
    cooldown_s: float = 15 * 60            # 15 minutes per topic
    quiet: QuietHours = field(default_factory=QuietHours)
    _recent_digests: dict[str, float] = field(default_factory=dict)
    _topic_last_spoken: dict[str, float] = field(default_factory=dict)
    _topic_bias: dict[str, float] = field(default_factory=dict)
    _dedup_window_s: float = 60 * 60       # 1 hour: don't repeat the same signal

    def consider(
        self,
        signal: Signal,
        *,
        now: datetime | None = None,
    ) -> Opportunity | Verdict:
        """Decide whether to speak up. Returns an :class:`Opportunity` or a :class:`Verdict`."""
        at = now or datetime.now()

        # 1) Duplicate suppression — same digest within the dedup window.
        prior = self._recent_digests.get(signal.digest)
        if prior is not None and (signal.at - prior) < self._dedup_window_s:
            return Verdict.DUPLICATE

        # Apply user-taught bias to the score before gating.
        bias = self._topic_bias.get(signal.topic, 0.0)
        effective_score = max(0.0, min(1.0, signal.score + bias))

        # 2) Relevance threshold.
        if effective_score < self.threshold:
            return Verdict.BELOW_THRESHOLD

        # 3) Quiet hours — only critical signals get through.
        if self.quiet.contains(at) and effective_score < self.quiet.critical_threshold:
            return Verdict.QUIET_HOURS

        # 4) Per-topic cooldown.
        last_spoken = self._topic_last_spoken.get(signal.topic)
        if last_spoken is not None and (signal.at - last_spoken) < self.cooldown_s:
            return Verdict.COOLDOWN

        # Commit.
        self._recent_digests[signal.digest] = signal.at
        self._topic_last_spoken[signal.topic] = signal.at
        return Opportunity(
            signal=signal,
            reason=(
                f"Tópico '{signal.topic}' com relevância {effective_score:.2f}"
                f" — {signal.evidence}" if signal.evidence
                else f"Tópico '{signal.topic}' com relevância {effective_score:.2f}"
            ),
        )

    def record_feedback(self, topic: str, helpful: bool) -> None:
        """Teach the engine: ``helpful=True`` raises the topic's floor, ``False`` lowers it.

        Bias is capped so the user cannot accidentally tune the engine
        into pathological behavior (all-silent or all-chatty).
        """
        step = 0.05 if helpful else -0.10
        current = self._topic_bias.get(topic, 0.0)
        self._topic_bias[topic] = max(-0.4, min(0.3, current + step))

    @property
    def topic_bias(self) -> dict[str, float]:
        return dict(self._topic_bias)


__all__ = [
    "Opportunity",
    "ProactiveEngine",
    "QuietHours",
    "Signal",
    "Verdict",
]
