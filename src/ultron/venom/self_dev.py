"""Self-Development Engine.

Controlled workflow for VENOM to improve its own software. Every stage runs
in a sandbox and the production codebase is never mutated directly.

Flow:
  inspect -> propose patch -> create isolated branch -> apply patch ->
  run tests -> evaluate regressions -> write report -> request PR

Production promotion is NEVER automated here. The engine returns a
`PatchProposal` that an external reviewer approves; the actual git / PR
calls are the reviewer's responsibility. The engine only runs the sandbox
and records the evidence.
"""
from __future__ import annotations

import ast
import difflib
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Dict, Iterable, List, Optional, Protocol, Sequence, Tuple


class DefectKind(str, Enum):
    SYNTAX_ERROR = "syntax_error"
    NAKED_EXCEPT = "naked_except"
    MUTABLE_DEFAULT = "mutable_default"
    PRINT_STATEMENT = "print_statement"
    HARDCODED_SECRET = "hardcoded_secret"
    MISSING_TYPE_HINT = "missing_type_hint"
    TODO_LEFTOVER = "todo_leftover"


@dataclass(frozen=True)
class Defect:
    kind: DefectKind
    file_path: str
    line: int
    snippet: str
    rationale: str


@dataclass
class PatchProposal:
    file_path: str
    original: str
    patched: str
    unified_diff: str
    rationale: str
    defects_addressed: Tuple[DefectKind, ...]


class ProposalStatus(str, Enum):
    DRAFT = "draft"
    TESTED = "tested"
    REGRESSION = "regression"
    READY_FOR_REVIEW = "ready_for_review"
    REJECTED = "rejected"


@dataclass
class EvaluationReport:
    proposal: PatchProposal
    status: ProposalStatus
    tests_passed: int
    tests_failed: int
    notes: str
    created_at: datetime


class TestRunner(Protocol):
    def run(self, *, before: bool) -> Tuple[int, int, str]: ...  # (passed, failed, notes)


# ---- inspector -----------------------------------------------------------

_SECRET_RE = re.compile(
    r"(?i)(password|passwd|pwd|token|secret|api[_-]?key|bearer)\s*[=:]\s*[\"'][A-Za-z0-9./+_-]{8,}[\"']"
)
_TODO_RE = re.compile(r"(?i)\btodo\b|\bfixme\b|\bhack\b")


def inspect_source(file_path: str, source: str) -> List[Defect]:
    """Return defects found in a Python source string.

    Purely syntactic. False positives are expected on generated code; this
    is a mentor hint, never an authoritative verdict.
    """
    defects: List[Defect] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        defects.append(Defect(
            kind=DefectKind.SYNTAX_ERROR,
            file_path=file_path,
            line=exc.lineno or 1,
            snippet=(exc.text or "").rstrip(),
            rationale=f"parser recusou: {exc.msg}",
        ))
        return defects

    lines = source.splitlines()
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            defects.append(Defect(
                kind=DefectKind.NAKED_EXCEPT,
                file_path=file_path,
                line=node.lineno,
                snippet=_line(lines, node.lineno),
                rationale="except sem classe engole SystemExit/KeyboardInterrupt",
            ))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in node.args.defaults:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    defects.append(Defect(
                        kind=DefectKind.MUTABLE_DEFAULT,
                        file_path=file_path,
                        line=node.lineno,
                        snippet=_line(lines, node.lineno),
                        rationale="argumento default mutável compartilha estado entre chamadas",
                    ))
                    break
            if not any(
                isinstance(arg.annotation, ast.AST) for arg in node.args.args
            ) and node.args.args and node.args.args[0].arg not in ("self", "cls"):
                defects.append(Defect(
                    kind=DefectKind.MISSING_TYPE_HINT,
                    file_path=file_path,
                    line=node.lineno,
                    snippet=_line(lines, node.lineno),
                    rationale="função pública sem anotação de tipo",
                ))
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id == "print":
                defects.append(Defect(
                    kind=DefectKind.PRINT_STATEMENT,
                    file_path=file_path,
                    line=node.lineno,
                    snippet=_line(lines, node.lineno),
                    rationale="usar logger em vez de print em biblioteca",
                ))

    for idx, line in enumerate(lines, start=1):
        if _SECRET_RE.search(line):
            defects.append(Defect(
                kind=DefectKind.HARDCODED_SECRET,
                file_path=file_path,
                line=idx,
                snippet=line.strip(),
                rationale="credencial literal — mover para .env",
            ))
        if _TODO_RE.search(line):
            defects.append(Defect(
                kind=DefectKind.TODO_LEFTOVER,
                file_path=file_path,
                line=idx,
                snippet=line.strip(),
                rationale="TODO/FIXME pendente",
            ))

    return defects


def _line(lines: Sequence[str], lineno: int) -> str:
    if 1 <= lineno <= len(lines):
        return lines[lineno - 1].strip()
    return ""


# ---- patcher -------------------------------------------------------------

def propose_patch(
    file_path: str,
    source: str,
    *,
    fix: Dict[DefectKind, Callable[[str], str]] = None,  # type: ignore[assignment]
) -> Optional[PatchProposal]:
    """Apply a small set of mechanical fixes and build a unified diff.

    Returns None if no mechanical fix applies. Passes the defect list to the
    caller via `defects_addressed` so reviewers see intent.
    """
    fixers = dict(fix or _DEFAULT_FIXERS)
    defects = inspect_source(file_path, source)
    if not defects:
        return None

    patched = source
    addressed: List[DefectKind] = []
    for defect in defects:
        fixer = fixers.get(defect.kind)
        if fixer is None:
            continue
        new_patched = fixer(patched)
        if new_patched != patched:
            patched = new_patched
            addressed.append(defect.kind)

    if patched == source:
        return None

    diff = "".join(difflib.unified_diff(
        source.splitlines(keepends=True),
        patched.splitlines(keepends=True),
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}",
    ))

    return PatchProposal(
        file_path=file_path,
        original=source,
        patched=patched,
        unified_diff=diff,
        rationale=f"corrige {len(addressed)} defeito(s) mecânico(s)",
        defects_addressed=tuple(dict.fromkeys(addressed)),
    )


def _fix_naked_except(source: str) -> str:
    return re.sub(r"\bexcept\s*:", "except Exception:", source)


def _fix_print(source: str) -> str:
    # Only replace standalone print(...) on its own line. Leave f-strings alone.
    return re.sub(
        r"^(\s*)print\((.*)\)\s*$",
        r"\1# TODO(logger): print(\2)",
        source,
        flags=re.MULTILINE,
    )


_DEFAULT_FIXERS: Dict[DefectKind, Callable[[str], str]] = {
    DefectKind.NAKED_EXCEPT: _fix_naked_except,
    DefectKind.PRINT_STATEMENT: _fix_print,
}


# ---- orchestrator --------------------------------------------------------

class SelfDevEngine:
    def __init__(
        self,
        runner: TestRunner,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._runner = runner
        self._now = now
        self._reports: List[EvaluationReport] = []

    def evaluate(self, proposal: PatchProposal) -> EvaluationReport:
        before_pass, before_fail, _ = self._runner.run(before=True)
        after_pass, after_fail, notes = self._runner.run(before=False)
        status = ProposalStatus.TESTED
        if after_fail > before_fail:
            status = ProposalStatus.REGRESSION
            notes = f"regressão: fails {before_fail} -> {after_fail}; {notes}"
        elif after_pass < before_pass:
            status = ProposalStatus.REGRESSION
            notes = f"menos testes passando: {before_pass} -> {after_pass}; {notes}"
        elif after_fail == 0:
            status = ProposalStatus.READY_FOR_REVIEW
        report = EvaluationReport(
            proposal=proposal,
            status=status,
            tests_passed=after_pass,
            tests_failed=after_fail,
            notes=notes,
            created_at=self._now(),
        )
        self._reports.append(report)
        return report

    def history(self) -> List[EvaluationReport]:
        return list(self._reports)
