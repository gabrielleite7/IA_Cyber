"""Sandboxed file operations for VENOM CODE.

Every operation is confined to a project root chosen at construction
time. Path traversal (``..``, symlinks escaping the root, absolute
paths outside the root) is rejected. Secrets heuristics flag
``.env``, ``id_rsa`` etc. as protected: reads succeed but return the
canonical warning string unless ``allow_secret=True`` is passed by an
authorised caller.
"""
from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator, List, Optional, Sequence, Tuple


class FileToolsError(Exception):
    """Base error."""


class PathNotAllowed(FileToolsError):
    """Raised when a path escapes the sandbox root."""


_SECRET_NAMES = {
    ".env", ".env.local", ".env.production", "id_rsa", "id_dsa",
    "id_ecdsa", "id_ed25519", "credentials.json", "service-account.json",
    ".netrc", ".pgpass",
}

_SECRET_EXT = {".pem", ".key", ".kdbx"}


def _looks_secret(path: Path) -> bool:
    if path.name in _SECRET_NAMES:
        return True
    if path.suffix in _SECRET_EXT:
        return True
    return False


@dataclass
class SandboxedFiles:
    """Confined filesystem façade.

    ``root`` is a real directory; the sandbox resolves every path
    relative to it and refuses anything that escapes it.
    """
    root: Path

    def __post_init__(self) -> None:
        self.root = Path(self.root).resolve()
        if not self.root.exists():
            raise FileToolsError(f"root does not exist: {self.root}")
        if not self.root.is_dir():
            raise FileToolsError(f"root is not a directory: {self.root}")

    # ---- path safety -----------------------------------------------

    def _resolve(self, rel: str) -> Path:
        candidate = (self.root / rel).resolve()
        try:
            candidate.relative_to(self.root)
        except ValueError as exc:
            raise PathNotAllowed(f"path escapes root: {rel}") from exc
        return candidate

    def resolve(self, rel: str) -> str:
        return str(self._resolve(rel))

    # ---- read ------------------------------------------------------

    def read_file(self, rel: str, *, allow_secret: bool = False) -> str:
        p = self._resolve(rel)
        if _looks_secret(p) and not allow_secret:
            return "[redacted: file contents protected]"
        return p.read_text(encoding="utf-8", errors="replace")

    def list_directory(self, rel: str = ".") -> List[str]:
        p = self._resolve(rel)
        if not p.exists() or not p.is_dir():
            raise FileToolsError(f"not a directory: {rel}")
        return sorted(child.name for child in p.iterdir())

    def search_files(self, pattern: str, *, start: str = ".") -> List[str]:
        start_p = self._resolve(start)
        rx = re.compile(pattern)
        hits: List[str] = []
        for base, _dirs, files in os.walk(start_p):
            for name in files:
                if rx.search(name):
                    full = Path(base) / name
                    hits.append(str(full.relative_to(self.root)))
        return sorted(hits)

    def search_content(
        self,
        regex: str,
        *,
        start: str = ".",
        max_hits: int = 500,
        file_pattern: Optional[str] = None,
    ) -> List[Tuple[str, int, str]]:
        start_p = self._resolve(start)
        rx = re.compile(regex)
        file_rx = re.compile(file_pattern) if file_pattern else None
        out: List[Tuple[str, int, str]] = []
        for base, _dirs, files in os.walk(start_p):
            for name in files:
                if file_rx is not None and not file_rx.search(name):
                    continue
                full = Path(base) / name
                try:
                    if _looks_secret(full):
                        continue
                    for i, line in enumerate(
                        full.read_text(encoding="utf-8", errors="replace").splitlines(),
                        start=1,
                    ):
                        if rx.search(line):
                            out.append((
                                str(full.relative_to(self.root)),
                                i,
                                line.rstrip(),
                            ))
                            if len(out) >= max_hits:
                                return out
                except (OSError, UnicodeDecodeError):
                    continue
        return out

    # ---- write -----------------------------------------------------

    def write_file(self, rel: str, content: str, *, create_parents: bool = True) -> int:
        p = self._resolve(rel)
        if create_parents:
            p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return len(content.encode("utf-8"))

    def edit_file(self, rel: str, old: str, new: str, *, count: int = 1) -> int:
        """Replace ``old`` with ``new``. Returns the number of
        replacements performed. Raises if ``old`` is not unique when
        ``count == 1``."""
        if not old:
            raise FileToolsError("edit_file: old string must be non-empty")
        p = self._resolve(rel)
        text = p.read_text(encoding="utf-8")
        hits = text.count(old)
        if count == 1 and hits != 1:
            raise FileToolsError(
                f"edit_file: expected 1 occurrence of old, found {hits}"
            )
        if hits == 0:
            return 0
        new_text = text.replace(old, new, count if count > 0 else -1)
        p.write_text(new_text, encoding="utf-8")
        return hits if count <= 0 else min(hits, count)

    def delete_file(self, rel: str) -> None:
        p = self._resolve(rel)
        if _looks_secret(p):
            raise FileToolsError(f"refusing to delete secret-like file: {rel}")
        if p.is_dir():
            raise FileToolsError("use delete_directory for directories")
        p.unlink(missing_ok=True)

    def create_directory(self, rel: str) -> None:
        p = self._resolve(rel)
        p.mkdir(parents=True, exist_ok=True)

    def move_file(self, src: str, dst: str) -> None:
        sp = self._resolve(src)
        dp = self._resolve(dst)
        dp.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(sp), str(dp))

    def copy_file(self, src: str, dst: str) -> None:
        sp = self._resolve(src)
        dp = self._resolve(dst)
        dp.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(sp), str(dp))

    # ---- misc ------------------------------------------------------

    def exists(self, rel: str) -> bool:
        try:
            return self._resolve(rel).exists()
        except PathNotAllowed:
            return False
