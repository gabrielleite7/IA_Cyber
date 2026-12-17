"""Repository comprehension helpers.

A minimal, stdlib-only toolbox that supports the Software Engineering
agent's typical workflow:

  1. inspect_repo(path) -> RepoProfile
  2. navigate_module(path, name) -> list of candidate files
  3. summarise_stack_trace(text) -> StackTraceSummary
  4. SoftwareEngineeringWorkflow — orchestrates 11 steps

All reads are read-only. The workflow NEVER mutates the filesystem; it
only records intent. The caller executes mutations through the desktop
broker in a separate PR.
"""
from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


# ---- repo profile --------------------------------------------------------

@dataclass
class ModuleStat:
    path: str
    lines: int
    classes: int
    functions: int
    imports: Tuple[str, ...]


@dataclass
class RepoProfile:
    root: str
    total_files: int
    python_files: int
    languages: Dict[str, int]       # ext -> count
    top_modules: List[ModuleStat]
    has_tests: bool
    pyproject: bool
    readme: bool


_LANG_EXTS = {
    ".py": "python", ".rs": "rust", ".ts": "typescript", ".tsx": "typescript",
    ".js": "javascript", ".jsx": "javascript", ".go": "go", ".c": "c",
    ".cpp": "cpp", ".h": "c-header", ".sh": "shell", ".md": "markdown",
    ".toml": "toml", ".yaml": "yaml", ".yml": "yaml", ".json": "json",
    ".sql": "sql",
}

_SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", ".mypy_cache"}


def _is_test(path: str) -> bool:
    return "tests" in path.replace("\\", "/").split("/") or path.endswith("_test.py")


def inspect_repo(root: str, *, max_modules: int = 20) -> RepoProfile:
    if not os.path.isdir(root):
        raise FileNotFoundError(root)
    total = 0
    py_count = 0
    langs: Dict[str, int] = {}
    stats: List[ModuleStat] = []
    has_tests = False
    pyproject = False
    readme = False

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for name in filenames:
            full = os.path.join(dirpath, name)
            total += 1
            ext = os.path.splitext(name)[1].lower()
            lang = _LANG_EXTS.get(ext)
            if lang:
                langs[lang] = langs.get(lang, 0) + 1
            if name == "pyproject.toml":
                pyproject = True
            if name.lower().startswith("readme"):
                readme = True
            if _is_test(full):
                has_tests = True
            if ext == ".py":
                py_count += 1
                if len(stats) < max_modules:
                    stat = _module_stat(full)
                    if stat is not None:
                        stats.append(stat)

    stats.sort(key=lambda s: s.lines, reverse=True)
    return RepoProfile(
        root=os.path.abspath(root),
        total_files=total,
        python_files=py_count,
        languages=langs,
        top_modules=stats[:max_modules],
        has_tests=has_tests,
        pyproject=pyproject,
        readme=readme,
    )


def _module_stat(path: str) -> Optional[ModuleStat]:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            source = fh.read()
    except OSError:
        return None
    lines = source.count("\n") + 1
    classes = 0
    functions = 0
    imports: List[str] = []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ModuleStat(path=path, lines=lines, classes=0, functions=0, imports=())
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            classes += 1
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions += 1
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            imports.append(mod)
    return ModuleStat(
        path=path,
        lines=lines,
        classes=classes,
        functions=functions,
        imports=tuple(dict.fromkeys(imports))[:16],
    )


# ---- navigation ----------------------------------------------------------

def navigate_module(root: str, needle: str, *, max_hits: int = 10) -> List[str]:
    """Return absolute paths of files whose name or symbols contain ``needle``.

    Lightweight — grep-style, case-insensitive. Good for pointing the SE
    agent at the right file before a deeper read.
    """
    needle_lower = needle.lower()
    out: List[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for name in filenames:
            if not name.endswith(".py"):
                continue
            full = os.path.join(dirpath, name)
            if needle_lower in name.lower():
                out.append(full)
                if len(out) >= max_hits:
                    return out
                continue
            try:
                with open(full, "r", encoding="utf-8", errors="ignore") as fh:
                    head = fh.read(16_384)
            except OSError:
                continue
            if needle_lower in head.lower():
                out.append(full)
                if len(out) >= max_hits:
                    return out
    return out


# ---- stack trace ---------------------------------------------------------

@dataclass
class StackFrame:
    file: str
    line: int
    function: str
    code: str = ""


@dataclass
class StackTraceSummary:
    exception_type: Optional[str]
    exception_message: Optional[str]
    frames: List[StackFrame]
    hotspot: Optional[StackFrame]    # most likely owner frame
    is_third_party_only: bool


_FRAME_RE = re.compile(
    r'File "(?P<file>[^"]+)", line (?P<line>\d+), in (?P<func>[^\n]+)'
)
_EXC_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_\.]*Error|Exception[A-Za-z0-9_]*):\s*(.*)$")


def summarise_stack_trace(text: str, *, project_root: Optional[str] = None) -> StackTraceSummary:
    frames: List[StackFrame] = []
    for m in _FRAME_RE.finditer(text):
        frames.append(StackFrame(
            file=m.group("file"),
            line=int(m.group("line")),
            function=m.group("func").strip(),
        ))
    exc_type: Optional[str] = None
    exc_msg: Optional[str] = None
    for line in reversed(text.splitlines()):
        m = _EXC_RE.match(line.strip())
        if m:
            exc_type, exc_msg = m.group(1), m.group(2)
            break

    hotspot: Optional[StackFrame] = None
    is_third_party_only = True
    if project_root:
        root = os.path.abspath(project_root)
        for f in reversed(frames):
            try:
                abs_file = os.path.abspath(f.file)
            except Exception:
                continue
            if abs_file.startswith(root):
                hotspot = f
                is_third_party_only = False
                break
    if hotspot is None and frames:
        hotspot = frames[-1]

    return StackTraceSummary(
        exception_type=exc_type,
        exception_message=exc_msg,
        frames=frames,
        hotspot=hotspot,
        is_third_party_only=is_third_party_only,
    )


# ---- workflow ------------------------------------------------------------

class WorkflowStep(str, Enum):
    REPO_INSPECTION = "repo_inspection"
    REQUIREMENT_ANALYSIS = "requirement_analysis"
    ARCHITECTURE_ASSESSMENT = "architecture_assessment"
    IMPLEMENTATION_PLANNING = "implementation_planning"
    CODE_MODIFICATION = "code_modification"
    STATIC_ANALYSIS = "static_analysis"
    UNIT_TESTING = "unit_testing"
    INTEGRATION_TESTING = "integration_testing"
    SECURITY_REVIEW = "security_review"
    INDEPENDENT_REVIEW = "independent_review"
    FINAL_REPORT = "final_report"


@dataclass
class WorkflowEntry:
    step: WorkflowStep
    status: str        # "pending" | "ok" | "skipped" | "failed"
    detail: str = ""


class SoftwareEngineeringWorkflow:
    """Records progress through the 11-step SE loop.

    The agent flips entries from "pending" to "ok" / "failed" as each step
    actually runs. The orchestrator refuses to declare completion while any
    entry is still pending.
    """

    def __init__(self) -> None:
        self._entries: List[WorkflowEntry] = [
            WorkflowEntry(step=s, status="pending") for s in WorkflowStep
        ]

    def entries(self) -> List[WorkflowEntry]:
        return list(self._entries)

    def record(self, step: WorkflowStep, status: str, *, detail: str = "") -> None:
        if status not in ("pending", "ok", "skipped", "failed"):
            raise ValueError(status)
        for entry in self._entries:
            if entry.step is step:
                entry.status = status
                entry.detail = detail
                return
        raise KeyError(step)

    def is_complete(self) -> bool:
        return all(e.status in ("ok", "skipped") for e in self._entries)

    def pending(self) -> List[WorkflowStep]:
        return [e.step for e in self._entries if e.status == "pending"]
