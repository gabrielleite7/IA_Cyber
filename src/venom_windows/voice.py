"""Contratos de voz para a edição Windows.

Este módulo define as classes de contrato que o backend consome. As
implementações reais (faster-whisper, Piper, Silero VAD, openWakeWord)
vivem em adaptadores carregados preguiçosamente — eles são opcionais e
baixados no primeiro uso, nunca embarcados no instalador.

Enquanto os modelos reais não estão disponíveis, a aplicação funciona em
**modo texto** completo (ver ``VoiceSpine.available``).

Testes rodam este módulo stdlib-only usando o fake STT/TTS em memória
(``InMemoryVoiceAdapter``).
"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Protocol


@dataclass
class STTResult:
    text: str
    is_final: bool
    confidence: float = 1.0
    at: float = field(default_factory=time.time)


@dataclass
class TTSChunk:
    pcm: bytes
    sample_rate: int = 22050
    is_final: bool = False


class STTAdapter(Protocol):
    def transcribe_chunk(self, pcm: bytes) -> Optional[STTResult]: ...
    def reset(self) -> None: ...


class TTSAdapter(Protocol):
    def synthesize(self, text: str) -> List[TTSChunk]: ...


class WakeWordAdapter(Protocol):
    def detect(self, pcm: bytes) -> bool: ...


# ---------------------------------------------------------------------------
# In-memory adapter for tests.
# ---------------------------------------------------------------------------


class InMemoryVoiceAdapter:
    """Implementa STT/TTS/wake por scripts pré-definidos (para testes)."""

    def __init__(self, wake_phrase: str = "venom") -> None:
        self._utterances: queue.Queue[str] = queue.Queue()
        self._spoken: List[str] = []
        self._wake = wake_phrase.lower()
        self._active = False

    def queue_utterance(self, text: str) -> None:
        self._utterances.put(text)

    def spoken_so_far(self) -> List[str]:
        return list(self._spoken)

    # STTAdapter
    def transcribe_chunk(self, pcm: bytes) -> Optional[STTResult]:
        try:
            text = self._utterances.get_nowait()
        except queue.Empty:
            return None
        return STTResult(text=text, is_final=True, confidence=0.99)

    def reset(self) -> None:
        self._spoken.clear()

    # TTSAdapter
    def synthesize(self, text: str) -> List[TTSChunk]:
        self._spoken.append(text)
        return [TTSChunk(pcm=text.encode("utf-8"), sample_rate=22050, is_final=True)]

    # WakeWordAdapter
    def detect(self, pcm: bytes) -> bool:
        try:
            text = pcm.decode("utf-8", errors="ignore").lower()
        except Exception:
            return False
        return self._wake in text


# ---------------------------------------------------------------------------
# VoiceSpine — orquestra STT/TTS/VAD/wake/barge-in.
# ---------------------------------------------------------------------------


class VoiceSpine:
    """Camada de orquestração de voz (stdlib-only).

    Entradas síncronas para facilitar testes; em produção um wrapper async
    envelopa isto.
    """

    def __init__(
        self,
        stt: STTAdapter,
        tts: TTSAdapter,
        wake: WakeWordAdapter,
        wake_required: bool = True,
    ) -> None:
        self.stt = stt
        self.tts = tts
        self.wake = wake
        self.wake_required = wake_required
        self._awake = not wake_required
        self._speaking = False
        self._lock = threading.Lock()
        self._on_utterance: Optional[Callable[[str], None]] = None

    @property
    def available(self) -> bool:
        return True   # sempre True para in-memory; adaptadores reais fazem health-check

    def on_utterance(self, cb: Callable[[str], None]) -> None:
        self._on_utterance = cb

    def feed_audio(self, pcm: bytes) -> None:
        with self._lock:
            if self.wake_required and not self._awake:
                if self.wake.detect(pcm):
                    self._awake = True
                else:
                    return
            # barge-in: usuário falou enquanto VENOM falava → interrompe.
            if self._speaking:
                self._speaking = False
            result = self.stt.transcribe_chunk(pcm)
            if result and result.is_final and result.text:
                if self._on_utterance:
                    self._on_utterance(result.text)

    def speak(self, text: str) -> List[TTSChunk]:
        with self._lock:
            self._speaking = True
            chunks = self.tts.synthesize(text)
            # chunks são retornados; o caller stream-a no device
            self._speaking = False
            return chunks

    def sleep(self) -> None:
        with self._lock:
            self._awake = not self.wake_required

    @property
    def awake(self) -> bool:
        return self._awake


__all__ = [
    "STTResult",
    "TTSChunk",
    "STTAdapter",
    "TTSAdapter",
    "WakeWordAdapter",
    "InMemoryVoiceAdapter",
    "VoiceSpine",
]
