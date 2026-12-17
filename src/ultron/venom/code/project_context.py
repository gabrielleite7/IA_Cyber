"""Project context detection and persistence.

Fingerprints a project from its files alone (no execution). Produces
a ``ProjectFingerprint`` that the orchestrator uses to pick tools and
model-prompting strategy. Also manages the ``VENOM.md`` / ``TASKS.md``
project memory files.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .filetools import SandboxedFiles


class Language(str, Enum):
    PYTHON = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    RUST = "rust"
    GO = "go"
    SHELL = "shell"
    HTML = "html"
    CSS = "css"
    SQL = "sql"
    UNKNOWN = "unknown"


_SUFFIX_TO_LANG: Dict[str, Language] = {
    ".py": Language.PYTHON,
    ".pyi": Language.PYTHON,
    ".js": Language.JAVASCRIPT,
    ".mjs": Language.JAVASCRIPT,
    ".cjs": Language.JAVASCRIPT,
    ".ts": Language.TYPESCRIPT,
    ".tsx": Language.TYPESCRIPT,
    ".rs": Language.RUST,
    ".go": Language.GO,
    ".sh": Language.SHELL,
    ".bash": Language.SHELL,
    ".html": Language.HTML,
    ".htm": Language.HTML,
    ".css": Language.CSS,
    ".scss": Language.CSS,
    ".sql": Language.SQL,
}


@dataclass(frozen=True)
class FrameworkSignature:
    name: str
    language: Language
    files: Tuple[str, ...]
    deps: Tuple[str, ...] = ()


_FRAMEWORKS: Tuple[FrameworkSignature, ...] = (
    FrameworkSignature("fastapi", Language.PYTHON, ("requirements.txt", "pyproject.toml"), ("fastapi",)),
    FrameworkSignature("django", Language.PYTHON, ("manage.py",)),
    FrameworkSignature("flask", Language.PYTHON, ("requirements.txt",), ("flask",)),
    FrameworkSignature("pytest", Language.PYTHON, ("pytest.ini", "pyproject.toml")),
    FrameworkSignature("react", Language.TYPESCRIPT, ("package.json",), ("react",)),
    FrameworkSignature("next", Language.TYPESCRIPT, ("next.config.js", "next.config.ts")),
    FrameworkSignature("vite", Language.TYPESCRIPT, ("vite.config.ts", "vite.config.js")),
    FrameworkSignature("tauri", Language.RUST, ("src-tauri/tauri.conf.json",)),
    FrameworkSignature("cargo", Language.RUST, ("Cargo.toml",)),
)


@dataclass
class ProjectFingerprint:
    root: str
    languages: Dict[Language, int] = field(default_factory=dict)  # count of files
    frameworks: List[str] = field(default_factory=list)
    has_git: bool = False
    has_tests: bool = False
    config_files: List[str] = field(default_factory=list)
    entrypoints: List[str] = field(default_factory=list)
    primary_language: Language = Language.UNKNOWN

    def to_dict(self) -> Dict:
        return {
            "root": self.root,
            "languages": {k.value: v for k, v in self.languages.items()},
            "frameworks": list(self.frameworks),
            "has_git": self.has_git,
            "has_tests": self.has_tests,
            "config_files": list(self.config_files),
            "entrypoints": list(self.entrypoints),
            "primary_language": self.primary_language.value,
        }


class ProjectContext:
    """Facade over fingerprint + VENOM.md / TASKS.md persistence."""

    VENOM_FILE = "VENOM.md"
    TASKS_FILE = "TASKS.md"
    CONTEXT_FILE = "PROJECT_CONTEXT.md"
    PLAN_FILE = "DEVELOPMENT_PLAN.md"

    def __init__(self, files: SandboxedFiles) -> None:
        self.files = files

    # ---- fingerprint ----------------------------------------------

    def fingerprint(self) -> ProjectFingerprint:
        fp = ProjectFingerprint(root=str(self.files.root))
        root = self.files.root

        for base, dirs, filenames in self._walk():
            # avoid walking virtualenvs / node_modules
            dirs[:] = [d for d in dirs if d not in {
                ".git", "node_modules", ".venv", "venv", "__pycache__",
                "dist", "build", "target",
            }]
            for name in filenames:
                p = Path(base) / name
                lang = _SUFFIX_TO_LANG.get(p.suffix.lower())
                if lang is not None:
                    fp.languages[lang] = fp.languages.get(lang, 0) + 1
                if name in {"pytest.ini", "tox.ini"} or name.startswith("test_") or name.endswith("_test.py"):
                    fp.has_tests = True
                if name in {
                    "pyproject.toml", "requirements.txt", "setup.py", "setup.cfg",
                    "package.json", "tsconfig.json", "Cargo.toml", "go.mod",
                    "pytest.ini", "tox.ini", "Makefile", "docker-compose.yml",
                    "Dockerfile",
                }:
                    fp.config_files.append(str(p.relative_to(root)))
                if name in {"main.py", "app.py", "manage.py", "index.js", "index.ts"}:
                    fp.entrypoints.append(str(p.relative_to(root)))

        fp.has_git = (root / ".git").exists()
        if fp.languages:
            fp.primary_language = max(fp.languages, key=lambda k: fp.languages[k])
        fp.frameworks = sorted(self._detect_frameworks())
        return fp

    def _walk(self):
        import os
        return os.walk(self.files.root)

    def _detect_frameworks(self) -> Set[str]:
        hits: Set[str] = set()
        root = self.files.root
        for sig in _FRAMEWORKS:
            present = [f for f in sig.files if (root / f).exists()]
            if not present:
                continue
            if sig.deps:
                found = False
                for f in present:
                    try:
                        text = (root / f).read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    if any(dep in text for dep in sig.deps):
                        found = True
                        break
                if not found:
                    continue
            hits.add(sig.name)
        return hits

    # ---- memory files ---------------------------------------------

    def read_memory(self, name: str) -> Optional[str]:
        if not self.files.exists(name):
            return None
        return self.files.read_file(name)

    def write_memory(self, name: str, content: str) -> None:
        self.files.write_file(name, content)

    def upsert_section(self, filename: str, heading: str, body: str) -> None:
        """Insert or replace a ``## <heading>`` section."""
        existing = self.read_memory(filename) or ""
        marker = f"## {heading}"
        if marker in existing:
            parts = existing.split(marker, 1)
            # Everything from marker to next top-level `##` is replaced.
            tail = parts[1]
            idx = tail.find("\n## ")
            if idx == -1:
                new_text = parts[0] + marker + "\n\n" + body + "\n"
            else:
                new_text = parts[0] + marker + "\n\n" + body + "\n" + tail[idx:]
        else:
            new_text = existing.rstrip() + ("\n\n" if existing else "") + marker + "\n\n" + body + "\n"
        self.write_memory(filename, new_text)
