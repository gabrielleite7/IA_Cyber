"""Personal Learning Engine.

Tracks the user's competence per domain, based on **observed evidence**,
never on inference from a tool simply being used. Generates adaptive
exercises and selects the mentor voice tone appropriate to the level.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Sequence


class Level(str, Enum):
    NOVICE = "novice"
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"
    EXPERT = "expert"


_LEVEL_ORDER = [Level.NOVICE, Level.BEGINNER, Level.INTERMEDIATE, Level.ADVANCED, Level.EXPERT]


@dataclass(frozen=True)
class Evidence:
    """A concrete datapoint supporting a competence estimate."""
    ts: float
    domain: str
    signal: str   # short description, e.g. "completed buffer-overflow lab unaided"
    weight: float # >=1 strong, <1 weak
    polarity: int # +1 supports mastery, -1 supports weakness


@dataclass
class Competence:
    domain: str
    level: Level = Level.NOVICE
    score: float = 0.0        # signed cumulative evidence weight
    evidence_count: int = 0
    last_updated_ts: float = 0.0


@dataclass
class Exercise:
    exercise_id: str
    domain: str
    level: Level
    prompt: str
    success_criteria: str
    hints: List[str] = field(default_factory=list)


class CompetenceMap:
    """Per-user, per-domain competence tracker."""

    # thresholds for level transitions, on signed score
    THRESHOLDS = {
        Level.NOVICE: 0.0,
        Level.BEGINNER: 3.0,
        Level.INTERMEDIATE: 8.0,
        Level.ADVANCED: 15.0,
        Level.EXPERT: 25.0,
    }

    def __init__(self) -> None:
        self._competences: Dict[str, Competence] = {}
        self.evidences: List[Evidence] = []

    def declare_domain(self, domain: str) -> Competence:
        if domain not in self._competences:
            self._competences[domain] = Competence(domain=domain)
        return self._competences[domain]

    def record(self, evidence: Evidence) -> Competence:
        c = self.declare_domain(evidence.domain)
        c.score += evidence.weight * evidence.polarity
        c.evidence_count += 1
        c.last_updated_ts = evidence.ts
        c.level = self._level_for(c.score)
        self.evidences.append(evidence)
        return c

    def get(self, domain: str) -> Optional[Competence]:
        return self._competences.get(domain)

    def map(self) -> Dict[str, Competence]:
        return dict(self._competences)

    def _level_for(self, score: float) -> Level:
        level = Level.NOVICE
        for lvl in _LEVEL_ORDER:
            if score >= self.THRESHOLDS[lvl]:
                level = lvl
        return level


class AdaptiveMentor:
    """Produces exercises calibrated to the user's current level.

    The exercise catalogue is injected (no hard-coded content shipped
    here). The mentor picks one at or slightly above the current level.
    """

    def __init__(self, catalogue: Sequence[Exercise]) -> None:
        self._catalogue: List[Exercise] = list(catalogue)

    def add(self, exercise: Exercise) -> None:
        self._catalogue.append(exercise)

    def next_for(self, competence: Competence, stretch: int = 1) -> Optional[Exercise]:
        """Return an exercise at level = current + ``stretch`` (clamped)."""
        if stretch < 0:
            raise ValueError("stretch must be >= 0")
        target_index = min(
            _LEVEL_ORDER.index(competence.level) + stretch,
            len(_LEVEL_ORDER) - 1,
        )
        target_level = _LEVEL_ORDER[target_index]
        # prefer same domain + same level
        for ex in self._catalogue:
            if ex.domain == competence.domain and ex.level == target_level:
                return ex
        # fallback: any exercise in the domain at the current level
        for ex in self._catalogue:
            if ex.domain == competence.domain and ex.level == competence.level:
                return ex
        return None

    def tone_for(self, level: Level) -> str:
        """Return a short descriptor of the appropriate mentor voice."""
        return {
            Level.NOVICE: "patient, explains fundamentals, defines jargon",
            Level.BEGINNER: "didactic, examples, little jargon",
            Level.INTERMEDIATE: "direct, challenges with why/next steps",
            Level.ADVANCED: "peer, discusses trade-offs, assumes context",
            Level.EXPERT: "collegial, debates edge cases, minimal hand-holding",
        }[level]
