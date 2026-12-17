"""Skill Evolution Engine.

Skills are declarative, versioned, sandbox-tested procedures that VENOM
learns over time. They are NOT executed here — execution still goes
through the Permission Broker (``venom.control``). This module models
the lifecycle: draft → sandbox → approved → published → retired, plus
success-rate tracking. stdlib only, deterministic.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


class SkillState(str, Enum):
    DRAFT = "draft"
    SANDBOX = "sandbox"
    APPROVED = "approved"
    PUBLISHED = "published"
    RETIRED = "retired"


class RiskLevel(str, Enum):
    READ_ONLY = "read_only"
    LOCAL_SIDE_EFFECT = "local_side_effect"
    NETWORK = "network"
    DESTRUCTIVE = "destructive"


@dataclass
class SkillTest:
    """A deterministic sanity check for a skill."""
    name: str
    assertion: str  # human-readable predicate; evaluated by a Callable passed to sandbox
    expected: Any = True


@dataclass
class SkillAttempt:
    """A single execution record."""
    ts: float
    inputs_digest: str
    outcome: str  # "success" | "failure" | "aborted"
    duration_s: float
    notes: str = ""


@dataclass
class Skill:
    skill_id: str
    name: str
    version: int = 1
    description: str = ""
    preconditions: List[str] = field(default_factory=list)
    inputs: Dict[str, str] = field(default_factory=dict)  # name -> type hint
    outputs: Dict[str, str] = field(default_factory=dict)
    procedure: List[str] = field(default_factory=list)   # ordered steps in natural language or pseudo-cmd
    risks: List[RiskLevel] = field(default_factory=list)
    tests: List[SkillTest] = field(default_factory=list)
    state: SkillState = SkillState.DRAFT
    successes: int = 0
    failures: int = 0
    history: List[SkillAttempt] = field(default_factory=list)
    supersedes: Optional[str] = None  # previous skill_id

    def success_rate(self) -> float:
        total = self.successes + self.failures
        return (self.successes / total) if total else 0.0

    def digest(self) -> str:
        payload = json.dumps(
            {
                "name": self.name,
                "version": self.version,
                "procedure": self.procedure,
                "inputs": self.inputs,
                "outputs": self.outputs,
                "risks": [r.value for r in self.risks],
            },
            sort_keys=True,
        ).encode()
        return hashlib.sha256(payload).hexdigest()[:16]


class SkillRegistry:
    """In-memory registry with lifecycle enforcement.

    The sandbox and approval callables are injected so this module stays
    pure. The registry never executes procedures; it only tracks state.
    """

    def __init__(self) -> None:
        self._skills: Dict[str, Skill] = {}

    def register(self, skill: Skill) -> Skill:
        if skill.skill_id in self._skills:
            raise ValueError(f"skill_id already registered: {skill.skill_id}")
        skill.state = SkillState.DRAFT
        self._skills[skill.skill_id] = skill
        return skill

    def get(self, skill_id: str) -> Optional[Skill]:
        return self._skills.get(skill_id)

    def list(self, state: Optional[SkillState] = None) -> List[Skill]:
        if state is None:
            return list(self._skills.values())
        return [s for s in self._skills.values() if s.state == state]

    def sandbox(
        self,
        skill_id: str,
        runner: Callable[[Skill, SkillTest], Any],
    ) -> Tuple[bool, List[str]]:
        """Run the skill's tests through an injected ``runner`` and move
        to SANDBOX state. Returns (ok, failure_messages)."""
        skill = self._require(skill_id)
        if skill.state not in (SkillState.DRAFT, SkillState.SANDBOX):
            raise ValueError(f"cannot sandbox skill in state {skill.state}")
        failures: List[str] = []
        for t in skill.tests:
            try:
                actual = runner(skill, t)
                if actual != t.expected:
                    failures.append(f"{t.name}: got {actual!r}, want {t.expected!r}")
            except Exception as exc:  # pragma: no cover - defensive
                failures.append(f"{t.name}: raised {exc!r}")
        skill.state = SkillState.SANDBOX
        return (not failures), failures

    def approve(self, skill_id: str, approver: str) -> Skill:
        """Mark a sandboxed skill as approved by a named human/agent."""
        skill = self._require(skill_id)
        if skill.state != SkillState.SANDBOX:
            raise ValueError("only SANDBOX skills can be approved")
        if any(r == RiskLevel.DESTRUCTIVE for r in skill.risks) and not approver:
            raise ValueError("destructive skill requires an explicit approver")
        skill.state = SkillState.APPROVED
        return skill

    def publish(self, skill_id: str) -> Skill:
        skill = self._require(skill_id)
        if skill.state != SkillState.APPROVED:
            raise ValueError("only APPROVED skills can be published")
        skill.state = SkillState.PUBLISHED
        if skill.supersedes and skill.supersedes in self._skills:
            self._skills[skill.supersedes].state = SkillState.RETIRED
        return skill

    def retire(self, skill_id: str) -> Skill:
        skill = self._require(skill_id)
        skill.state = SkillState.RETIRED
        return skill

    def record_attempt(self, skill_id: str, attempt: SkillAttempt) -> None:
        skill = self._require(skill_id)
        skill.history.append(attempt)
        if attempt.outcome == "success":
            skill.successes += 1
        elif attempt.outcome == "failure":
            skill.failures += 1

    def _require(self, skill_id: str) -> Skill:
        skill = self._skills.get(skill_id)
        if skill is None:
            raise KeyError(f"unknown skill: {skill_id}")
        return skill
