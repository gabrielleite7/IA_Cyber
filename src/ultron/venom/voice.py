"""VENOM voice pipeline: protocols, speaker enrollment, latency ledger.

Phase 5 of the master prompt asks for a low-latency voice stack: wake
word, VAD, noise suppression, streaming STT/TTS, speaker verification
and barge-in. The heavy pieces (openWakeWord, Silero VAD, SpeechBrain,
faster-whisper, Piper) must be evaluated and wired **on the user's
Kali**, because they depend on the microphone, GPU driver and audio
server actually present there. What this module adds is the part that
can be designed, tested and reasoned about *without* hardware:

* Typed :class:`Protocol` contracts the heavy backends will implement,
  so the rest of the system can be coded against a stable API now and
  swapped between backends later.
* :class:`SpeakerEnrollment` and :class:`SpeakerRegistry` — a stdlib
  registry of enrolled voice embeddings with a cosine-similarity
  verifier. The embeddings themselves come from SpeechBrain (ECAPA) or
  an equivalent on the Kali box; here we test the comparison logic with
  plain float vectors.
* :class:`LatencyLedger` — structured instrumentation of every stage
  the master prompt listed (speech detection → transcription → first
  model token → first audio output → total). Sub-5ms overhead, so it is
  safe to leave on in production.

The module makes **no claim about perfect speaker recognition** and
exposes the confidence score the caller must weigh before taking
sensitive action. Credentials and other sensitive operations must not
depend on voice identity alone (see master prompt §10).
"""

from __future__ import annotations

import math
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol, runtime_checkable


# ---------------------------------------------------------------------------
# Protocols — the interface every backend must implement.
# ---------------------------------------------------------------------------
@runtime_checkable
class VoiceActivityDetector(Protocol):
    """Decides whether a frame of audio contains speech."""

    def is_speech(self, frame: bytes, *, sample_rate: int) -> bool: ...


@runtime_checkable
class WakeWordDetector(Protocol):
    """Detects the configured wake word in a streaming buffer."""

    name: str

    def detect(self, frame: bytes, *, sample_rate: int) -> bool: ...


@runtime_checkable
class NoiseSuppressor(Protocol):
    """Returns a cleaned copy of a frame."""

    def suppress(self, frame: bytes, *, sample_rate: int) -> bytes: ...


@runtime_checkable
class SpeechToText(Protocol):
    """Streaming or buffered STT. Backends decide which calls to accept."""

    def transcribe(self, audio: bytes, *, sample_rate: int, language: str = "pt") -> str: ...


@runtime_checkable
class TextToSpeech(Protocol):
    """Streaming TTS emitting PCM frames the player can stream to the sound card."""

    def synthesize(self, text: str, *, voice: str | None = None) -> Iterable[bytes]: ...


# ---------------------------------------------------------------------------
# Speaker enrollment + verification.
# ---------------------------------------------------------------------------
class VoiceIdentity(str, Enum):
    """Result of a verification attempt — what to do with the utterance."""

    REGISTERED = "registered"
    OTHER_SPEAKER = "other_speaker"
    NOISE = "noise"                # VAD rejected the frame
    UNCERTAIN = "uncertain"        # best score below confidence threshold


@dataclass(frozen=True)
class SpeakerEnrollment:
    """One enrolled user. Embeddings must have unit-ish norm (SpeechBrain style)."""

    user_id: str
    label: str                     # pt-BR display name
    embedding: tuple[float, ...]   # fixed-dim vector, SpeechBrain ECAPA = 192

    def __post_init__(self) -> None:
        if not self.embedding:
            raise ValueError("Enrollment embedding nao pode ser vazio.")


@dataclass
class VerificationResult:
    identity: VoiceIdentity
    user_id: str = ""
    label: str = ""
    score: float = 0.0            # cosine similarity in [-1, 1]
    threshold: float = 0.0


@dataclass
class SpeakerRegistry:
    """Cosine-similarity verification over enrolled embeddings.

    This is deliberately not a drop-in replacement for SpeechBrain: the
    production code gets the embeddings from a real model and feeds them
    here. The comparison math and the thresholding, however, are the
    same, and are the part that must be rigorous.
    """

    threshold: float = 0.60       # conservative default; tune per model
    _by_id: dict[str, SpeakerEnrollment] = field(default_factory=dict)

    def enroll(self, enrollment: SpeakerEnrollment) -> None:
        self._by_id[enrollment.user_id] = enrollment

    def list_users(self) -> list[SpeakerEnrollment]:
        return list(self._by_id.values())

    def verify(
        self,
        embedding: Sequence[float],
        *,
        is_speech: bool = True,
    ) -> VerificationResult:
        """Return who the utterance belongs to and with what confidence."""
        if not is_speech:
            return VerificationResult(
                identity=VoiceIdentity.NOISE, threshold=self.threshold
            )
        if not self._by_id or not embedding:
            return VerificationResult(
                identity=VoiceIdentity.UNCERTAIN, threshold=self.threshold
            )
        best_score = -1.0
        best: SpeakerEnrollment | None = None
        for user in self._by_id.values():
            score = _cosine(user.embedding, embedding)
            if score > best_score:
                best_score = score
                best = user
        if best is None:
            return VerificationResult(
                identity=VoiceIdentity.UNCERTAIN, threshold=self.threshold, score=best_score
            )
        if best_score < self.threshold:
            # Any speaker under the bar is either background chatter or an
            # unknown voice; never fall back to the primary user.
            return VerificationResult(
                identity=VoiceIdentity.UNCERTAIN,
                threshold=self.threshold,
                score=best_score,
            )
        # Above threshold: still distinguish the registered user from another
        # above-threshold speaker if one is enrolled (future multi-user).
        identity = VoiceIdentity.REGISTERED
        if len(self._by_id) > 1:
            runner_up = max(
                (_cosine(u.embedding, embedding) for uid, u in self._by_id.items() if uid != best.user_id),
                default=-1.0,
            )
            if runner_up >= self.threshold and (best_score - runner_up) < 0.05:
                identity = VoiceIdentity.UNCERTAIN
        return VerificationResult(
            identity=identity,
            user_id=best.user_id,
            label=best.label,
            score=best_score,
            threshold=self.threshold,
        )


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b):
        raise ValueError(
            f"Dimensoes incompatives para cosine: {len(a)} vs {len(b)}"
        )
    num = sum(x * y for x, y in zip(a, b))
    denom = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    if denom == 0.0:
        return 0.0
    return num / denom


# ---------------------------------------------------------------------------
# Latency ledger — one record per voice turn, stages the master prompt listed.
# ---------------------------------------------------------------------------
class Stage(str, Enum):
    VAD_DETECTED = "vad_detected"
    STT_FIRST_TOKEN = "stt_first_token"
    STT_DONE = "stt_done"
    MODEL_FIRST_TOKEN = "model_first_token"
    TTS_FIRST_AUDIO = "tts_first_audio"
    TTS_DONE = "tts_done"


@dataclass
class LatencyLedger:
    """Nanosecond-resolution timings for one voice turn.

    Use :meth:`start` once per turn, then :meth:`mark` as each stage
    completes. :meth:`summary` returns the deltas in milliseconds, ready
    for OpenTelemetry attributes or the ``/metrics`` endpoint.
    """

    marks: dict[str, int] = field(default_factory=dict)
    started_ns: int | None = None

    def start(self) -> None:
        self.started_ns = time.perf_counter_ns()
        self.marks = {}

    def mark(self, stage: Stage | str) -> None:
        if self.started_ns is None:
            self.start()
        key = stage.value if isinstance(stage, Stage) else str(stage)
        self.marks[key] = time.perf_counter_ns()

    def summary(self) -> dict[str, float]:
        """Return deltas (ms) from start, one entry per recorded stage."""
        if self.started_ns is None:
            return {}
        out: dict[str, float] = {}
        for key, ns in self.marks.items():
            out[key + "_ms"] = max(0.0, (ns - self.started_ns) / 1_000_000)
        # Total only makes sense when the TTS actually started.
        if Stage.TTS_FIRST_AUDIO.value in self.marks:
            out["ttfa_ms"] = out[Stage.TTS_FIRST_AUDIO.value + "_ms"]
        return out


__all__ = [
    "LatencyLedger",
    "NoiseSuppressor",
    "SpeakerEnrollment",
    "SpeakerRegistry",
    "SpeechToText",
    "Stage",
    "TextToSpeech",
    "VerificationResult",
    "VoiceActivityDetector",
    "VoiceIdentity",
    "WakeWordDetector",
]
