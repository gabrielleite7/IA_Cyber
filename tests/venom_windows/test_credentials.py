"""Tests for the cross-platform secret store fallback (AES-GCM)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
SRC = HERE.parents[2] / "src"
sys.path.insert(0, str(SRC))

cryptography = pytest.importorskip("cryptography")   # noqa: F841

from venom_windows.credentials import (  # noqa: E402
    CryptographyUnavailableError,
    FileSecretStore,
)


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


def test_two_sets_use_different_salts_and_nonces(tmp_path):
    store = FileSecretStore(tmp_path / "secrets.json")
    store.set("a", "same-value")
    store.set("b", "same-value")
    data = json.loads((tmp_path / "secrets.json").read_text("utf-8"))
    assert data["a"]["salt"] != data["b"]["salt"]
    assert data["a"]["nonce"] != data["b"]["nonce"]
    assert data["a"]["ct"] != data["b"]["ct"]


def test_tampered_ciphertext_fails_authentication(tmp_path):
    store = FileSecretStore(tmp_path / "secrets.json")
    store.set("k", "original")
    data = json.loads((tmp_path / "secrets.json").read_text("utf-8"))
    # Flipa o primeiro byte do ciphertext em base64 (muda significativamente).
    import base64
    ct = bytearray(base64.b64decode(data["k"]["ct"]))
    ct[0] ^= 0x01
    data["k"]["ct"] = base64.b64encode(bytes(ct)).decode("ascii")
    (tmp_path / "secrets.json").write_text(json.dumps(data), encoding="utf-8")
    assert store.get("k") is None   # autenticação falhou → nada volta


def test_renaming_entry_breaks_aead(tmp_path):
    """O nome é associated data: renomear a entrada deve invalidar o decrypt."""
    store = FileSecretStore(tmp_path / "secrets.json")
    store.set("a", "val")
    data = json.loads((tmp_path / "secrets.json").read_text("utf-8"))
    data["b"] = data.pop("a")
    (tmp_path / "secrets.json").write_text(json.dumps(data), encoding="utf-8")
    assert store.get("b") is None


def test_set_without_cryptography_refuses(monkeypatch, tmp_path):
    """Sem cryptography, set() DEVE recusar — nada de ofuscação."""
    # Simula a ausência de cryptography.hazmat.primitives.ciphers.aead
    real_import = __builtins__["__import__"] if isinstance(__builtins__, dict) else __import__

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name.startswith("cryptography"):
            raise ImportError("simulated missing cryptography")
        return real_import(name, globals, locals, fromlist, level)

    import builtins
    monkeypatch.setattr(builtins, "__import__", fake_import)

    store = FileSecretStore(tmp_path / "secrets.json")
    with pytest.raises(CryptographyUnavailableError):
        store.set("k", "v")
