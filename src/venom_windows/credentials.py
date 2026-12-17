"""Armazenamento seguro de credenciais no Windows.

Dois backends:

- :class:`WindowsCredentialStore` — Windows Credential Manager via ``pywin32``
  (``win32cred``). Em Windows real é a opção default. A proteção é
  delegada à DPAPI do SO.
- :class:`FileSecretStore` — fallback para dev/testes em plataformas sem
  DPAPI. Usa scrypt para derivar chave de 256 bits e **AES-256-GCM** via
  ``cryptography.hazmat`` para cifrar/autenticar. Se ``cryptography`` não
  estiver importável, ``set`` recusa (não existe "ofuscação" aqui).

A chave da NVIDIA Nemotron é sempre lida via ``get``; nunca persiste em
.env ou JSON em claro.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import stat
import sys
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
# File-based fallback com AES-256-GCM.
# ---------------------------------------------------------------------------


class CryptographyUnavailableError(RuntimeError):
    """O backend file-based requer ``cryptography`` para cifrar.

    Sem ele, ``set`` recusa — é melhor falhar alto do que simular proteção.
    """


class FileSecretStore:
    """Backend file-based com AES-256-GCM autenticado.

    Formato em disco (por entrada):

      {
        "kdf": "scrypt",
        "salt": <base64 16B>,
        "n": 32768, "r": 8, "p": 1,
        "nonce": <base64 12B>,
        "ct": <base64 ciphertext+tag>
      }

    Associated data: o nome da entrada, autenticando o par (nome, valor).
    Arquivo em 0600.
    """

    _SCRYPT_N = 1 << 15   # 32768
    _SCRYPT_R = 8
    _SCRYPT_P = 1
    _KEY_LEN = 32
    _SCRYPT_MAXMEM = 64 * 1024 * 1024   # OpenSSL default (32MB) é apertado p/ N=32768

    def __init__(self, path: Path, master_key: Optional[bytes] = None) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._master = master_key or self._derive_machine_key()

    # -- key derivation --------------------------------------------------

    def _derive_machine_key(self) -> bytes:
        seed = (
            os.environ.get("VENOM_MACHINE_SEED")
            or f"{platform.node()}|{sys.platform}|venom-ai"
        )
        return hashlib.scrypt(
            seed.encode("utf-8"),
            salt=b"venom-ai",
            n=self._SCRYPT_N, r=self._SCRYPT_R, p=self._SCRYPT_P,
            dklen=self._KEY_LEN,
            maxmem=self._SCRYPT_MAXMEM,
        )

    def _wrap_key(self, salt: bytes) -> bytes:
        return hashlib.scrypt(
            self._master,
            salt=salt,
            n=self._SCRYPT_N, r=self._SCRYPT_R, p=self._SCRYPT_P,
            dklen=self._KEY_LEN,
            maxmem=self._SCRYPT_MAXMEM,
        )

    # -- file I/O --------------------------------------------------------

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

    # -- SecretStore API -------------------------------------------------

    def set(self, name: str, value: str) -> None:
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError as exc:
            raise CryptographyUnavailableError(
                "cryptography ausente: instale 'cryptography' para gravar segredos "
                "fora do Windows Credential Manager."
            ) from exc

        salt = os.urandom(16)
        key = self._wrap_key(salt)
        nonce = os.urandom(12)
        ct = AESGCM(key).encrypt(nonce, value.encode("utf-8"), name.encode("utf-8"))
        data = self._load()
        data[name] = {
            "kdf": "scrypt",
            "n": self._SCRYPT_N, "r": self._SCRYPT_R, "p": self._SCRYPT_P,
            "salt": base64.b64encode(salt).decode("ascii"),
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "ct": base64.b64encode(ct).decode("ascii"),
        }
        self._save(data)

    def get(self, name: str) -> Optional[str]:
        data = self._load()
        entry = data.get(name)
        if not entry:
            return None
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError:
            return None
        try:
            salt = base64.b64decode(entry["salt"])
            nonce = base64.b64decode(entry["nonce"])
            ct = base64.b64decode(entry["ct"])
        except (KeyError, ValueError):
            return None
        key = self._wrap_key(salt)
        try:
            pt = AESGCM(key).decrypt(nonce, ct, name.encode("utf-8"))
        except Exception:
            return None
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


__all__ = [
    "SecretStore",
    "WindowsCredentialStore",
    "FileSecretStore",
    "CryptographyUnavailableError",
    "default_store",
]
