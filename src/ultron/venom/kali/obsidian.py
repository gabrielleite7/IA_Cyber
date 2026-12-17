"""Obsidian vault writer for VENOM notes (stdlib only, filesystem-only).

The autonomous learning engine turns :class:`KnowledgeItem` and
:class:`Finding` records into Markdown notes the user can read and edit in
Obsidian. This module is deliberately filesystem-only: no sync, no HTTP,
no model calls. It gives the rest of the system a deterministic place to
write notes, with the folder layout the master prompt asked for:

    00-PERFIL/
    01-CYBERSECURITY/
    02-PENTEST/
    03-RED-TEAM/
    04-BLUE-TEAM/
    05-TOOLS/
    06-LABS/
    07-REPORTS/
    08-LEARNING-PROGRESS/
    09-INTELLIGENCE/
    10-PROJECTS/

What callers get:

* :func:`init_vault` to lay the folder structure down on disk (idempotent).
* :func:`write_note` to upsert a note with YAML frontmatter and markdown
  body, keyed by its slug + folder; writes are atomic (temp file + rename).
* :func:`note_path` for callers that want to reference where a note ended up.
* :class:`ObsidianVault` as a small OO wrapper around the three.

Credentials never land here: `_scrub()` strips common key/token shapes from
title, body and frontmatter values before writing. This is defence in depth
on top of `kali.investigation.redact_secrets` — the two use overlapping
patterns on purpose so a bug in either still leaves the other.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


# The exact folders the master prompt asked for, in order.
VAULT_FOLDERS: tuple[str, ...] = (
    "00-PERFIL",
    "01-CYBERSECURITY",
    "02-PENTEST",
    "03-RED-TEAM",
    "04-BLUE-TEAM",
    "05-TOOLS",
    "06-LABS",
    "07-REPORTS",
    "08-LEARNING-PROGRESS",
    "09-INTELLIGENCE",
    "10-PROJECTS",
)


_SECRET = re.compile(
    r"(?:--?(?:password|passwd|token|api[-_]?key|secret)\b[=\s]\S+"
    r"|\b(?:PASSWORD|PASSWD|TOKEN|API[_-]?KEY|SECRET|AUTH)=\S+"
    r"|Bearer\s+\S+"
    r"|\b[A-Fa-f0-9]{32,}\b"
    r"|\b[A-Za-z0-9+/_-]{40,}={0,2}\b)",
    re.I,
)
_SLUG = re.compile(r"[^a-z0-9]+")


def _scrub(text: str) -> str:
    """Remove credential-shaped substrings. Best-effort."""
    if not text:
        return text
    return _SECRET.sub("***", text)


def slugify(title: str) -> str:
    """Lowercased, dash-separated, ASCII-only slug suitable for a filename."""
    # Strip accents without external deps.
    import unicodedata

    nfkd = unicodedata.normalize("NFKD", title or "")
    ascii_only = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    cleaned = _SLUG.sub("-", ascii_only.lower()).strip("-")
    return cleaned or "nota"


def init_vault(root: str | Path) -> Path:
    """Create the vault folder layout if it doesn't exist. Returns the root."""
    base = Path(root).expanduser()
    base.mkdir(parents=True, exist_ok=True)
    for folder in VAULT_FOLDERS:
        (base / folder).mkdir(exist_ok=True)
    return base


def _render_frontmatter(meta: Mapping[str, object]) -> str:
    """Return a minimal YAML frontmatter block (no external dep).

    We never emit nested structures here (the schema is flat: strings, numbers,
    booleans and shallow lists of strings). Keeps parsing predictable and
    avoids pulling in PyYAML just for notes.
    """
    if not meta:
        return ""
    lines = ["---"]
    for key, value in meta.items():
        safe_key = str(key).strip().replace(":", "_")
        lines.append(f"{safe_key}: {_render_scalar(value)}")
    lines.append("---")
    return "\n".join(lines)


def _render_scalar(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        parts = ", ".join(f'"{_escape(str(v))}"' for v in value)
        return f"[{parts}]"
    return f'"{_escape(str(value))}"'


def _escape(value: str) -> str:
    return _scrub(value).replace("\\", "\\\\").replace('"', '\\"')


def note_path(root: str | Path, folder: str, title: str) -> Path:
    """Where a note with this folder/title would live.

    Credentials are stripped from ``title`` (via :func:`_scrub`) *before*
    the slug is derived, so a title that accidentally contains an API key
    or password never becomes part of the filename.
    """
    base = Path(root).expanduser()
    if folder not in VAULT_FOLDERS:
        raise ValueError(
            f"Pasta desconhecida para o cofre Obsidian: {folder!r}. "
            f"Permitidas: {', '.join(VAULT_FOLDERS)}."
        )
    return base / folder / f"{slugify(_scrub(title))}.md"


def write_note(
    root: str | Path,
    *,
    folder: str,
    title: str,
    body: str,
    frontmatter: Mapping[str, object] | None = None,
) -> Path:
    """Upsert a note. Returns the file path.

    The write is atomic (temp file in the same folder + os.replace) so a
    crash mid-write cannot corrupt an existing note. ``title`` goes through
    :func:`slugify` for the filename and is also kept in the body as an H1.
    """
    target = note_path(root, folder, title)
    target.parent.mkdir(parents=True, exist_ok=True)

    fm_block = _render_frontmatter(frontmatter or {})
    scrubbed_title = _scrub(title).strip() or "nota"
    scrubbed_body = _scrub(body or "")
    pieces = []
    if fm_block:
        pieces.append(fm_block)
    pieces.append(f"# {scrubbed_title}")
    pieces.append("")
    pieces.append(scrubbed_body.rstrip() + "\n")
    content = "\n".join(pieces)

    fd, tmp_path = tempfile.mkstemp(
        prefix=".venom-", suffix=".md", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_path, target)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
    return target


@dataclass
class ObsidianVault:
    """Small OO wrapper so callers can hold one vault reference and write notes."""

    root: Path

    @classmethod
    def ensure(cls, root: str | Path) -> "ObsidianVault":
        return cls(root=init_vault(root))

    def note_path(self, folder: str, title: str) -> Path:
        return note_path(self.root, folder, title)

    def write(
        self,
        *,
        folder: str,
        title: str,
        body: str,
        frontmatter: Mapping[str, object] | None = None,
    ) -> Path:
        return write_note(
            self.root, folder=folder, title=title, body=body, frontmatter=frontmatter
        )


__all__ = [
    "VAULT_FOLDERS",
    "ObsidianVault",
    "init_vault",
    "note_path",
    "slugify",
    "write_note",
]
