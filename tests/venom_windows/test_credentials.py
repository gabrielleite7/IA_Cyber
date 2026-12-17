"""Tests for the cross-platform secret store fallback."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
SRC = HERE.parents[2] / "src"
sys.path.insert(0, str(SRC))

from venom_windows.credentials import FileSecretStore  # noqa: E402


def test_set_get_delete_roundtrip(tmp_path):
    store = FileSecretStore(tmp_path / "secrets.json")
    store.set("nemotron_key", "sk-top-secret-123")
    assert store.get("nemotron_key") == "sk-top-secret-123"
    assert store.delete("nemotron_key") is True
    assert store.get("nemotron_key") is None


def test_missing_key_returns_none(tmp_path):
    store = FileSecretStore(tmp_path / "secrets.json")
    assert store.get("nothing") is None
    assert store.delete("nothing") is False


def test_ciphertext_is_not_plaintext_on_disk(tmp_path):
    store = FileSecretStore(tmp_path / "secrets.json")
    store.set("k", "plaintext-value-xyz")
    disk = (tmp_path / "secrets.json").read_text("utf-8")
    assert "plaintext-value-xyz" not in disk


def test_two_sets_use_different_salts(tmp_path):
    store = FileSecretStore(tmp_path / "secrets.json")
    store.set("a", "same-value")
    store.set("b", "same-value")
    data = (tmp_path / "secrets.json").read_text("utf-8")
    # Mesmo valor, salts diferentes → ciphertexts diferentes.
    import json
    j = json.loads(data)
    assert j["a"]["ciphertext"] != j["b"]["ciphertext"]
