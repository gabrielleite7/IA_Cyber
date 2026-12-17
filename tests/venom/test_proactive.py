"""Tests for the proactive engine (Phase 16)."""

from __future__ import annotations

import time
from datetime import datetime, time as dtime

from ultron.venom.proactive import (
    Opportunity,
    ProactiveEngine,
    QuietHours,
    Signal,
    Verdict,
)


def _sig(score: float, *, topic: str = "cve", source: str = "poller", evidence: str = "x", at: float | None = None) -> Signal:
    return Signal(source=source, topic=topic, score=score, evidence=evidence, at=at if at is not None else time.time())


def test_signal_above_threshold_in_business_hours_speaks() -> None:
    engine = ProactiveEngine(threshold=0.5, quiet=QuietHours(dtime(22, 0), dtime(7, 0)))
    outcome = engine.consider(_sig(0.8), now=datetime(2026, 12, 17, 14, 0))
    assert isinstance(outcome, Opportunity)
    assert outcome.verdict is Verdict.SPEAK
    assert "cve" in outcome.reason.lower()


def test_signal_below_threshold_is_silent() -> None:
    engine = ProactiveEngine(threshold=0.9)
    assert engine.consider(_sig(0.5)) is Verdict.BELOW_THRESHOLD


def test_quiet_hours_blocks_non_critical_signals() -> None:
    engine = ProactiveEngine(
        threshold=0.5,
        quiet=QuietHours(dtime(22, 0), dtime(7, 0), critical_threshold=0.95),
    )
    late = datetime(2026, 12, 17, 23, 30)
    assert engine.consider(_sig(0.8), now=late) is Verdict.QUIET_HOURS


def test_critical_signal_breaks_quiet_hours() -> None:
    engine = ProactiveEngine(
        threshold=0.5,
        quiet=QuietHours(dtime(22, 0), dtime(7, 0), critical_threshold=0.9),
    )
    outcome = engine.consider(_sig(0.95, evidence="Exploit ativo em prod"), now=datetime(2026, 12, 17, 23, 30))
    assert isinstance(outcome, Opportunity)


def test_cooldown_suppresses_second_signal_on_same_topic() -> None:
    engine = ProactiveEngine(threshold=0.5, cooldown_s=1000)
    # Cooldown is measured from consideration time; two consider() calls
    # with the same `now` are inside the cooldown no matter what signal.at
    # the producer sets.
    now_business = datetime(2026, 12, 17, 15, 0)
    first = engine.consider(_sig(0.7), now=now_business)
    second = engine.consider(_sig(0.7, evidence="other"), now=now_business)
    assert isinstance(first, Opportunity)
    assert second is Verdict.COOLDOWN


def test_duplicate_digest_is_suppressed_even_after_cooldown() -> None:
    engine = ProactiveEngine(threshold=0.1, cooldown_s=0)
    now_business = datetime(2026, 12, 17, 15, 0)
    first = engine.consider(_sig(0.6), now=now_business)
    # Same source/topic/evidence -> same digest. Still suppressed inside the
    # 1-hour dedup window regardless of cooldown=0.
    second = engine.consider(_sig(0.6), now=now_business)
    assert isinstance(first, Opportunity)
    assert second is Verdict.DUPLICATE


def test_replay_with_stale_signal_at_still_counts_as_duplicate() -> None:
    """Regression: dedup window measured from consideration time, not signal.at."""
    engine = ProactiveEngine(threshold=0.1, cooldown_s=0)
    now_business = datetime(2026, 12, 17, 15, 0)
    base = time.time()
    first = engine.consider(_sig(0.6, at=base - 10_000), now=now_business)
    assert isinstance(first, Opportunity)
    # Replay the same signal with an even older `at`. Must still be DUPLICATE
    # because consideration time barely moved.
    second = engine.consider(_sig(0.6, at=base - 20_000), now=now_business)
    assert second is Verdict.DUPLICATE


def test_feedback_moves_the_topic_bias_in_bounds() -> None:
    engine = ProactiveEngine()
    for _ in range(20):
        engine.record_feedback("cve", helpful=True)
    # Capped at +0.3.
    assert engine.topic_bias["cve"] == 0.3
    for _ in range(20):
        engine.record_feedback("cve", helpful=False)
    # Capped at -0.4.
    assert engine.topic_bias["cve"] == -0.4


def test_feedback_can_lift_a_borderline_topic_above_threshold() -> None:
    engine = ProactiveEngine(threshold=0.6, cooldown_s=0, quiet=QuietHours(dtime(0, 0), dtime(0, 0)))
    # Score just below threshold would be BELOW_THRESHOLD.
    now = datetime(2026, 12, 17, 15, 0)
    assert engine.consider(_sig(0.55), now=now) is Verdict.BELOW_THRESHOLD
    for _ in range(3):
        engine.record_feedback("cve", helpful=True)  # +0.15 total
    outcome = engine.consider(
        _sig(0.55, evidence="de novo com bias"), now=now
    )
    assert isinstance(outcome, Opportunity)
