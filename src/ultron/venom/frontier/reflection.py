"""Self-reflection stage.

Given a candidate solution, answers:
  * Is it technically correct?
  * Does it satisfy the original objective?
  * Hidden assumptions?
  * Security implications?
  * Simpler alternatives?
  * Can the result be verified?
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional, Sequence, Tuple


class ReflectionLens(str, Enum):
    CORRECTNESS = "correctness"
    OBJECTIVE_MATCH = "objective_match"
    HIDDEN_ASSUMPTIONS = "hidden_assumptions"
    SECURITY = "security"
    SIMPLICITY = "simplicity"
    VERIFIABILITY = "verifiability"


@dataclass
class ReflectionReport:
    verdict: Dict[ReflectionLens, bool]
    notes: Dict[ReflectionLens, str]
    overall_ok: bool
    weak_lenses: Tuple[ReflectionLens, ...]

    def as_dict(self) -> Dict[str, object]:
        return {
            "verdict": {k.value: v for k, v in self.verdict.items()},
            "notes": {k.value: v for k, v in self.notes.items()},
            "overall_ok": self.overall_ok,
            "weak_lenses": [l.value for l in self.weak_lenses],
        }


LensFn = Callable[[str, str], Tuple[bool, str]]


def _default_correctness(objective: str, solution: str) -> Tuple[bool, str]:
    stripped = solution.strip()
    if not stripped:
        return False, "solução vazia"
    if "TODO" in stripped or "FIXME" in stripped:
        return False, "solução contém TODO/FIXME"
    return True, "sem marcadores de rascunho"


def _default_objective_match(objective: str, solution: str) -> Tuple[bool, str]:
    obj_words = {w for w in objective.lower().split() if len(w) >= 4}
    sol_lower = solution.lower()
    matched = [w for w in obj_words if w in sol_lower]
    if obj_words and len(matched) / max(1, len(obj_words)) < 0.2:
        return False, f"baixa correspondência léxica ({len(matched)}/{len(obj_words)})"
    return True, f"{len(matched)}/{len(obj_words)} termos do objetivo presentes"


def _default_hidden_assumptions(objective: str, solution: str) -> Tuple[bool, str]:
    cues = ("i assume", "presumo", "assuming that", "assumindo que")
    found = [c for c in cues if c in solution.lower()]
    if found:
        return False, f"suposições não explicitadas: {', '.join(found)}"
    return True, "sem cues de suposição não explicitada"


def _default_security(objective: str, solution: str) -> Tuple[bool, str]:
    sol = solution.lower()
    red_flags = ("eval(", "exec(", "shell=true", "os.system(", "subprocess.call(")
    hits = [f for f in red_flags if f in sol]
    if hits:
        return False, f"flags de risco: {', '.join(hits)}"
    return True, "sem red flags evidentes"


def _default_simplicity(objective: str, solution: str) -> Tuple[bool, str]:
    lines = [l for l in solution.splitlines() if l.strip()]
    if len(lines) > 400:
        return False, f"{len(lines)} linhas — considere dividir"
    return True, f"{len(lines)} linhas"


def _default_verifiability(objective: str, solution: str) -> Tuple[bool, str]:
    sol = solution.lower()
    if "test" in sol or "assert" in sol or "espera" in sol:
        return True, "menciona teste/assert/esperado"
    return False, "não indica como verificar"


_DEFAULT_LENSES: Dict[ReflectionLens, LensFn] = {
    ReflectionLens.CORRECTNESS: _default_correctness,
    ReflectionLens.OBJECTIVE_MATCH: _default_objective_match,
    ReflectionLens.HIDDEN_ASSUMPTIONS: _default_hidden_assumptions,
    ReflectionLens.SECURITY: _default_security,
    ReflectionLens.SIMPLICITY: _default_simplicity,
    ReflectionLens.VERIFIABILITY: _default_verifiability,
}


class SelfReflector:
    def __init__(self, lenses: Optional[Dict[ReflectionLens, LensFn]] = None) -> None:
        self._lenses = dict(lenses) if lenses is not None else dict(_DEFAULT_LENSES)

    def reflect(self, objective: str, solution: str) -> ReflectionReport:
        verdict: Dict[ReflectionLens, bool] = {}
        notes: Dict[ReflectionLens, str] = {}
        for lens, fn in self._lenses.items():
            ok, note = fn(objective, solution)
            verdict[lens] = ok
            notes[lens] = note
        weak = tuple(l for l, v in verdict.items() if not v)
        return ReflectionReport(
            verdict=verdict,
            notes=notes,
            overall_ok=not weak,
            weak_lenses=weak,
        )
