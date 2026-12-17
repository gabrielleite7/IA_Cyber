"""Tests for the VENOM voice-pipeline primitives (Phase 5 — spine, no hardware)."""

from __future__ import annotations

import math
import time

from ultron.venom.voice import (
    LatencyLedger,
    SpeakerEnrollment,
    SpeakerRegistry,
    Stage,
    VerificationResult,
    VoiceIdentity,
)


# ---------------------------------------------------------------------------
# Speaker registry
# ---------------------------------------------------------------------------
def _unit(vec):
    n = math.sqrt(sum(x * x for x in vec))
    return tuple(x / n for x in vec)


def test_registry_rejects_noise_regardless_of_embedding() -> None:
    reg = SpeakerRegistry()
    reg.enroll(SpeakerEnrollment("gabriel", "Gabriel", _unit((1.0, 0.0, 0.0))))
    r = reg.verify(_unit((1.0, 0.0, 0.0)), is_speech=False)
    assert r.identity is VoiceIdentity.NOISE


def test_registry_recognises_the_enrolled_voice() -> None:
    reg = SpeakerRegistry(threshold=0.60)
    reg.enroll(SpeakerEnrollment("gabriel", "Gabriel", _unit((1.0, 0.0, 0.0))))
    # Vector close to the enrolled one: cosine ~ 0.996.
    r = reg.verify(_unit((0.95, 0.05, 0.05)))
    assert r.identity is VoiceIdentity.REGISTERED
    assert r.user_id == "gabriel"
    assert r.score > r.threshold


def test_registry_falls_back_to_uncertain_below_threshold() -> None:
    reg = SpeakerRegistry(threshold=0.95)
    reg.enroll(SpeakerEnrollment("gabriel", "Gabriel", _unit((1.0, 0.0, 0.0))))
    # Vector well below the (very strict) threshold.
    r = reg.verify(_unit((0.2, 1.0, 0.0)))
    assert r.identity is VoiceIdentity.UNCERTAIN


def test_registry_returns_uncertain_when_two_speakers_are_too_close() -> None:
    reg = SpeakerRegistry(threshold=0.50)
    reg.enroll(SpeakerEnrollment("a", "Ana", _unit((1.0, 0.0, 0.0))))
    reg.enroll(SpeakerEnrollment("b", "Bruno", _unit((0.99, 0.1, 0.0))))
    # Query vector equidistant between the two enrolled ones.
    r = reg.verify(_unit((1.0, 0.05, 0.0)))
    assert r.identity is VoiceIdentity.UNCERTAIN


def test_registry_without_enrollments_is_uncertain_not_registered() -> None:
    reg = SpeakerRegistry()
    r = reg.verify(_unit((1.0, 0.0, 0.0)))
    assert r.identity is VoiceIdentity.UNCERTAIN


def test_enrollment_rejects_empty_embedding() -> None:
    try:
        SpeakerEnrollment("x", "X", ())
    except ValueError:
        return
    raise AssertionError("esperava ValueError para embedding vazio")


# ---------------------------------------------------------------------------
# Latency ledger
# ---------------------------------------------------------------------------
def test_ledger_records_stages_monotonically() -> None:
    ledger = LatencyLedger()
    ledger.start()
    ledger.mark(Stage.VAD_DETECTED)
    time.sleep(0.002)
    ledger.mark(Stage.STT_FIRST_TOKEN)
    time.sleep(0.002)
    ledger.mark(Stage.TTS_FIRST_AUDIO)

    summary = ledger.summary()
    keys = (
        f"{Stage.VAD_DETECTED.value}_ms",
        f"{Stage.STT_FIRST_TOKEN.value}_ms",
        f"{Stage.TTS_FIRST_AUDIO.value}_ms",
    )
    for k in keys:
        assert k in summary
    # Monotonic within a normal machine; cap at a generous 100 ms so flaky
    # CPUs don't fail the shape test.
    assert 0.0 <= summary[keys[0]] <= summary[keys[1]] <= summary[keys[2]] <= 100.0
    assert "ttfa_ms" in summary  # alias for time-to-first-audio


def test_ledger_summary_is_empty_before_start() -> None:
    ledger = LatencyLedger()
    assert ledger.summary() == {}


def test_ledger_accepts_string_stage_too() -> None:
    ledger = LatencyLedger()
    ledger.start()
    ledger.mark("custom_stage")
    assert "custom_stage_ms" in ledger.summary()


# ---------------------------------------------------------------------------
# Verification result shape — small guard against accidental API changes.
# ---------------------------------------------------------------------------
def test_verification_result_defaults_are_safe() -> None:
    r = VerificationResult(identity=VoiceIdentity.UNCERTAIN)
    assert r.user_id == "" and r.label == "" and r.score == 0.0
