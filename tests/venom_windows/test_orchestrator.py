"""Tests for the Windows orchestrator façade."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
SRC = HERE.parents[2] / "src"
sys.path.insert(0, str(SRC))

from venom_windows.config import VenomWindowsConfig  # noqa: E402
from venom_windows.orchestrator import VenomWindowsOrchestrator  # noqa: E402


def _config(tmp_path):
    cfg = VenomWindowsConfig(root=tmp_path / "venom")
    cfg.ensure_dirs()
    return cfg


def test_chat_offline_returns_didactic_echo(tmp_path):
    orch = VenomWindowsOrchestrator(config=_config(tmp_path))
    r = orch.chat("s1", "olá venom")
    assert "VENOM (offline)" in r.text
    assert r.turn_id


def test_chat_persists_turns(tmp_path):
    cfg = _config(tmp_path)
    orch = VenomWindowsOrchestrator(config=cfg)
    orch.chat("s2", "primeira")
    orch.chat("s2", "segunda")
    turns = orch.memory.recent_turns("s2", limit=10)
    assert [t.role for t in turns] == ["user", "assistant", "user", "assistant"]
    assert turns[0].content == "primeira"


def test_chat_uses_injected_model_caller(tmp_path):
    seen = {"calls": 0}

    def fake(messages):
        seen["calls"] += 1
        # system + 0 histórico + user
        assert messages[0]["role"] == "system"
        assert messages[-1]["role"] == "user"
        return "resposta do modelo"

    orch = VenomWindowsOrchestrator(config=_config(tmp_path), model_caller=fake)
    r = orch.chat("s3", "teste")
    assert r.text == "resposta do modelo"
    assert seen["calls"] == 1


def test_emotional_state_detection(tmp_path):
    orch = VenomWindowsOrchestrator(config=_config(tmp_path))
    assert orch._emotional_from("Ocorreu um erro grave") == "concerned"
    assert orch._emotional_from("Pronto, feito") == "satisfied"
    assert orch._emotional_from("Vamos analisando o código") == "focused"
    assert orch._emotional_from("Você entendeu?") == "curious"
    assert orch._emotional_from("texto neutro") == "analytical"


def test_remember_and_forget(tmp_path):
    orch = VenomWindowsOrchestrator(config=_config(tmp_path))
    fid = orch.remember("gostos:musica", "rock", source="user")
    assert orch.forget(fid) is True
    assert orch.forget("nope") is False


def test_preferences_shape(tmp_path):
    orch = VenomWindowsOrchestrator(config=_config(tmp_path))
    prefs = orch.preferences()
    assert prefs["locale"] == "pt-BR"
    assert prefs["voice"]["wake_word"] == "venom"
    assert "ui" in prefs
