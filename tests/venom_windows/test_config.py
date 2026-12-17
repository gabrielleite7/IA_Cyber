"""Tests for the VenomWindowsConfig persistence."""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
SRC = HERE.parents[2] / "src"
sys.path.insert(0, str(SRC))

from venom_windows.config import VenomWindowsConfig  # noqa: E402


def test_save_and_load_roundtrip(tmp_path):
    cfg = VenomWindowsConfig(root=tmp_path / "root")
    cfg.ui.autostart = True
    cfg.voice.wake_word = "venom"
    cfg.locale = "pt-BR"
    cfg.save()

    loaded = VenomWindowsConfig.load(root=tmp_path / "root")
    assert loaded.ui.autostart is True
    assert loaded.voice.wake_word == "venom"
    assert loaded.locale == "pt-BR"


def test_ensure_dirs_creates_tree(tmp_path):
    cfg = VenomWindowsConfig(root=tmp_path / "root")
    cfg.ensure_dirs()
    for sub in ("memory", "logs", "projects", "skills", "cache"):
        assert (tmp_path / "root" / sub).exists()


def test_config_never_stores_api_key(tmp_path):
    cfg = VenomWindowsConfig(root=tmp_path / "root")
    cfg.save()
    text = (tmp_path / "root" / "config.json").read_text("utf-8")
    assert "api_key" not in text.lower()
    assert "secret" not in text.lower()
    assert "token" not in text.lower()
    # garante que a configuração carregada é um JSON válido
    data = json.loads(text)
    assert "nemotron" in data
    assert "api_key" not in data["nemotron"]
