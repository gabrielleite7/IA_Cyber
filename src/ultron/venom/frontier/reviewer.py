"""Independent reviewer.

Challenges a solution rather than approving it. In production the reviewer
is a second Nemotron Ultra call with a confrontational prompt; here the
interface accepts a ``challenge_fn`` so tests can inject deterministic
behaviour.

The reviewer returns ReviewFindings, each with severity, category, and the
exact concern. The orchestrator can then decide to loop back to planning.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, List, Optional, Sequence, Tuple


class ReviewSeverity(str, Enum):
    BLOCKER = "blocker"
    MAJOR = "major"
    MINOR = "minor"
    NIT = "nit"


class ReviewCategory(str, Enum):
    CORRECTNESS = "correctness"
    SECURITY = "security"
    PERFORMANCE = "performance"
    STYLE = "style"
    DESIGN = "design"
    MISSING = "missing"


@dataclass(frozen=True)
class ReviewFinding:
    severity: ReviewSeverity
    category: ReviewCategory
    concern: str
    suggestion: str = ""


class ReviewVerdict(str, Enum):
    APPROVED = "approved"
    APPROVED_WITH_NITS = "approved_with_nits"
    CHANGES_REQUESTED = "changes_requested"
    REJECTED = "rejected"


@dataclass
class ReviewReport:
    verdict: ReviewVerdict
    findings: Tuple[ReviewFinding, ...]

    @property
    def blockers(self) -> Tuple[ReviewFinding, ...]:
        return tuple(f for f in self.findings if f.severity is ReviewSeverity.BLOCKER)


ChallengeFn = Callable[[str, str], Sequence[ReviewFinding]]


def _rollup(findings: Sequence[ReviewFinding]) -> ReviewVerdict:
    if any(f.severity is ReviewSeverity.BLOCKER for f in findings):
        return ReviewVerdict.REJECTED
    if any(f.severity is ReviewSeverity.MAJOR for f in findings):
        return ReviewVerdict.CHANGES_REQUESTED
    if any(f.severity in (ReviewSeverity.MINOR, ReviewSeverity.NIT) for f in findings):
        return ReviewVerdict.APPROVED_WITH_NITS
    return ReviewVerdict.APPROVED


class IndependentReviewer:
    def __init__(self, challenge_fn: Optional[ChallengeFn] = None) -> None:
        self._challenge = challenge_fn or self._default_challenge

    def review(self, objective: str, solution: str) -> ReviewReport:
        findings = tuple(self._challenge(objective, solution))
        return ReviewReport(verdict=_rollup(findings), findings=findings)

    @staticmethod
    def _default_challenge(objective: str, solution: str) -> List[ReviewFinding]:
        findings: List[ReviewFinding] = []
        sol_lower = solution.lower()
        if "eval(" in sol_lower or "exec(" in sol_lower:
            findings.append(ReviewFinding(
                severity=ReviewSeverity.BLOCKER,
                category=ReviewCategory.SECURITY,
                concern="uso de eval/exec expõe RCE",
                suggestion="substituir por parser estruturado",
            ))
        if "shell=true" in sol_lower:
            findings.append(ReviewFinding(
                severity=ReviewSeverity.MAJOR,
                category=ReviewCategory.SECURITY,
                concern="subprocess com shell=True permite injeção",
                suggestion="passar lista de argumentos sem shell",
            ))
        if "TODO" in solution or "FIXME" in solution:
            findings.append(ReviewFinding(
                severity=ReviewSeverity.MAJOR,
                category=ReviewCategory.CORRECTNESS,
                concern="solução incompleta — contém TODO/FIXME",
                suggestion="completar antes de entregar",
            ))
        if not solution.strip():
            findings.append(ReviewFinding(
                severity=ReviewSeverity.BLOCKER,
                category=ReviewCategory.MISSING,
                concern="solução vazia",
            ))
        # nit if no explicit verification
        if "test" not in sol_lower and "assert" not in sol_lower:
            findings.append(ReviewFinding(
                severity=ReviewSeverity.NIT,
                category=ReviewCategory.STYLE,
                concern="não indica verificação",
                suggestion="adicionar um teste ou checklist",
            ))
        return findings
