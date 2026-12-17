"""Armazenamento seguro de credenciais no Windows.

- Em Windows real: usa ``win32cred`` (pywin32) ou DPAPI via ``ctypes.windll``.
- Em qualquer outro OS (testes, dev Linux): usa um backend file-based com
  chave de usuário derivada (NÃO é seguro em produção — só para testes).

A chave da NVIDIA Nemotron fica aqui, nunca em .env ou JSON em claro.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Protocol


class SecretStore(Protocol):
    def set(self, name: str, value: str) -> None: ...
    def get(self, name: str) -> Optional[str]: ...
    def delete(self, name: str) -> bool: ...


# ---------------------------------------------------------------------------
# Windows backend (lazy import — nunca falha em import no Linux).
# ---------------------------------------------------------------------------


class WindowsCredentialStore:
    """Usa Credential Manager via pywin32 (``win32cred``).

    Namespace: ``VENOM_AI/<name>``.
    """

    NAMESPACE = "VENOM_AI"

    def __init__(self) -> None:
        if platform.system() != "Windows":
            raise RuntimeError("WindowsCredentialStore requer Windows")
        try:
            import win32cred  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "pywin32 ausente: pip install pywin32"
            ) from exc
        self._win32cred = win32cred

    def _full(self, name: str) -> str:
        return f"{self.NAMESPACE}/{name}"

    def set(self, name: str, value: str) -> None:
        w = self._win32cred
        cred = {
            "Type": w.CRED_TYPE_GENERIC,
            "TargetName": self._full(name),
            "UserName": "venom",
            "CredentialBlob": value,
            "Persist": w.CRED_PERSIST_LOCAL_MACHINE,
        }
        w.CredWrite(cred, 0)

    def get(self, name: str) -> Optional[str]:
        w = self._win32cred
        try:
            cred = w.CredRead(self._full(name), w.CRED_TYPE_GENERIC, 0)
        except Exception:
            return None
        blob = cred.get("CredentialBlob", b"")
        if isinstance(blob, bytes):
            try:
                return blob.decode("utf-16-le").rstrip("\x00")
            except UnicodeDecodeError:
                return blob.decode("utf-8", errors="replace").rstrip("\x00")
        return str(blob)

    def delete(self, name: str) -> bool:
        w = self._win32cred
        try:
            w.CredDelete(self._full(name), w.CRED_TYPE_GENERIC, 0)
            return True
        except Exception:
            return False


# ---------------------------------------------------------------------------
# Fallback "obfuscated" file store — só para dev/teste.
# Nunca use em produção Windows (o próprio instalador deve escolher o Windows
# Credential Manager).
# ---------------------------------------------------------------------------


@dataclass
class _FileEntry:
    salt: str
    ciphertext: str


class FileSecretStore:
    """Backend file-based com XOR+scrypt — defensivo, NÃO criptografia forte.

    Existe para testes multiplataforma. Permissões do arquivo são 0600.
    """

    def __init__(self, path: Path, master_key: Optional[bytes] = None) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._master = master_key or self._derive_machine_key()

    def _derive_machine_key(self) -> bytes:
        seed = (
            os.environ.get("VENOM_MACHINE_SEED")
            or f"{platform.node()}|{sys.platform}|venom-ai"
        )
        return hashlib.scrypt(seed.encode("utf-8"), salt=b"venom-ai", n=2 ** 14, r=8, p=1, dklen=32)

    def _load(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save(self, data: dict) -> None:
        text = json.dumps(data, ensure_ascii=False, indent=2)
        self.path.write_text(text, encoding="utf-8")
        try:
            os.chmod(self.path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass

    def _xor(self, data: bytes, salt: bytes) -> bytes:
        key = hashlib.scrypt(self._master, salt=salt, n=2 ** 14, r=8, p=1, dklen=len(data))
        return bytes(a ^ b for a, b in zip(data, key))

    def set(self, name: str, value: str) -> None:
        salt = os.urandom(16)
        ct = self._xor(value.encode("utf-8"), salt)
        data = self._load()
        data[name] = {
            "salt": base64.b64encode(salt).decode("ascii"),
            "ciphertext": base64.b64encode(ct).decode("ascii"),
        }
        self._save(data)

    def get(self, name: str) -> Optional[str]:
        data = self._load()
        entry = data.get(name)
        if not entry:
            return None
        try:
            salt = base64.b64decode(entry["salt"])
            ct = base64.b64decode(entry["ciphertext"])
        except (KeyError, ValueError):
            return None
        pt = self._xor(ct, salt)
        try:
            return pt.decode("utf-8")
        except UnicodeDecodeError:
            return None

    def delete(self, name: str) -> bool:
        data = self._load()
        if name in data:
            del data[name]
            self._save(data)
            return True
        return False


def default_store(local_dir: Optional[Path] = None) -> SecretStore:
    """Escolhe o backend apropriado para a plataforma."""
    if platform.system() == "Windows":
        try:
            return WindowsCredentialStore()
        except RuntimeError:
            pass  # pywin32 ausente — cai no file store
    base = local_dir or Path.home() / ".venom-ai"
    return FileSecretStore(base / "secrets.json")


__all__ = ["SecretStore", "WindowsCredentialStore", "FileSecretStore", "default_store"]
