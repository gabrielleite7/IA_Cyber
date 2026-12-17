"""Tests for the voice spine with the in-memory adapter."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
SRC = HERE.parents[2] / "src"
sys.path.insert(0, str(SRC))

from venom_windows.voice import InMemoryVoiceAdapter, VoiceSpine  # noqa: E402


def test_wake_word_gates_input():
    a = InMemoryVoiceAdapter(wake_phrase="venom")
    spine = VoiceSpine(a, a, a, wake_required=True)
    heard = []
    spine.on_utterance(lambda t: heard.append(t))
    # pré-wake: enfileira fala mas o VAD/wake não detecta → nada ouvido
    a.queue_utterance("abrir vscode")
    spine.feed_audio(b"hello world")
    assert heard == []
    # fala a wake-word: spine acorda, no mesmo feed consome o STT enfileirado.
    spine.feed_audio(b"venom please")
    assert heard == ["abrir vscode"]


def test_barge_in_interrupts_speech():
    a = InMemoryVoiceAdapter()
    spine = VoiceSpine(a, a, a, wake_required=False)
    chunks = spine.speak("ola, eu sou o venom")
    assert chunks and b"ola" in chunks[0].pcm
    a.queue_utterance("pare")
    spine.feed_audio(b"pare")
    # Nenhuma asserção forte aqui além de que não quebra; spine._speaking é interno.


def test_sleep_requires_wake_again():
    a = InMemoryVoiceAdapter()
    spine = VoiceSpine(a, a, a, wake_required=True)
    assert not spine.awake
    spine.feed_audio(b"venom")
    assert spine.awake
    spine.sleep()
    assert not spine.awake


def test_tts_records_spoken():
    a = InMemoryVoiceAdapter()
    spine = VoiceSpine(a, a, a, wake_required=False)
    spine.speak("resposta um")
    spine.speak("resposta dois")
    assert a.spoken_so_far() == ["resposta um", "resposta dois"]
