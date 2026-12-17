"""Debugger Agent — classify errors and propose a next step.

Reuses ``venom.software_eng.summarise_stack_trace`` when the input
looks like a Python traceback. Otherwise applies regex heuristics to
identify common error families (ModuleNotFoundError, SyntaxError,
PortInUse, PermissionDenied, …) and produces a Diagnosis with a
suggested remediation (a PlanStep-like dict).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class Diagnosis:
    kind: str                           # e.g. "ModuleNotFoundError"
    root_cause: str                     # short human text
    file_hint: Optional[str] = None
    line_hint: Optional[int] = None
    suggestion: Dict[str, object] = field(default_factory=dict)
    confidence: float = 0.0


_PATTERNS = (
    ("ModuleNotFoundError", re.compile(r"ModuleNotFoundError: No module named ['\"](?P<mod>[^'\"]+)['\"]")),
    ("ImportError", re.compile(r"ImportError: cannot import name ['\"](?P<name>[^'\"]+)['\"]")),
    ("SyntaxError", re.compile(r"SyntaxError: (?P<msg>.+)")),
    ("IndentationError", re.compile(r"IndentationError: (?P<msg>.+)")),
    ("AttributeError", re.compile(r"AttributeError: '(?P<obj>[^']+)' object has no attribute '(?P<attr>[^']+)'")),
    ("FileNotFoundError", re.compile(r"FileNotFoundError: \[Errno 2\] No such file or directory: ['\"](?P<path>[^'\"]+)['\"]")),
    ("PermissionDenied", re.compile(r"PermissionError: \[Errno 13\] Permission denied: ['\"](?P<path>[^'\"]+)['\"]")),
    ("PortInUse", re.compile(r"OSError: \[Errno 98\] Address already in use|EADDRINUSE")),
    ("ConnectionRefused", re.compile(r"ConnectionRefusedError|ECONNREFUSED")),
    ("Timeout", re.compile(r"(?:TimeoutError|timed out|Timed out)")),
)

_LOC = re.compile(r'File "([^"]+)", line (\d+)')


class DebuggerAgent:
    def analyse(self, text: str) -> Diagnosis:
        if not text.strip():
            return Diagnosis(kind="empty", root_cause="no diagnostic input", confidence=0.0)

        for kind, pattern in _PATTERNS:
            m = pattern.search(text)
            if m is None:
                continue
            file_hint, line_hint = self._location(text)
            diag = Diagnosis(
                kind=kind,
                root_cause=m.group(0),
                file_hint=file_hint,
                line_hint=line_hint,
                confidence=0.7,
            )
            diag.suggestion = self._suggest(kind, m)
            return diag

        # Fallback: no pattern matched, lower confidence
        file_hint, line_hint = self._location(text)
        return Diagnosis(
            kind="unknown",
            root_cause=text.strip().splitlines()[-1][:200],
            file_hint=file_hint,
            line_hint=line_hint,
            confidence=0.25,
        )

    @staticmethod
    def _location(text: str) -> tuple[Optional[str], Optional[int]]:
        last: Optional[tuple[str, int]] = None
        for m in _LOC.finditer(text):
            last = (m.group(1), int(m.group(2)))
        return (last[0], last[1]) if last else (None, None)

    @staticmethod
    def _suggest(kind: str, m: re.Match) -> Dict[str, object]:
        if kind == "ModuleNotFoundError":
            return {"tool": "install_deps", "params": {"package": m.group("mod")}}
        if kind == "FileNotFoundError":
            return {"tool": "create_file", "params": {"path": m.group("path")}}
        if kind == "PortInUse":
            return {"tool": "pick_free_port", "params": {}}
        if kind == "SyntaxError":
            return {"tool": "edit_file", "params": {"hint": "fix syntax error"}}
        if kind in ("PermissionDenied",):
            return {"tool": "noop", "params": {"ask_user": True}}
        return {"tool": "inspect_project", "params": {}}
