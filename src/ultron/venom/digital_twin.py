"""Digital Twin — impact analysis before action.

Given a proposed change (a Skill invocation, a system command, a config
edit), estimate blast radius and produce a rollback plan. Pure stdlib,
deterministic. No real execution happens here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Set


class SimulationMode(str, Enum):
    STATIC = "static"         # purely structural analysis
    DEPENDENCY = "dependency" # walks known dependency graph
    ISOLATED = "isolated"     # run-in-sandbox analysis (no real run)
    SCENARIO = "scenario"     # against a what-if system model


class RiskGrade(str, Enum):
    TRIVIAL = "trivial"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class ProposedChange:
    change_id: str
    kind: str                   # "command" | "file_edit" | "service_restart" | "skill_invocation" | ...
    targets: List[str] = field(default_factory=list)
    reversible: bool = True
    requires_network: bool = False
    touches_credentials: bool = False
    description: str = ""


@dataclass
class ImpactReport:
    change_id: str
    mode: SimulationMode
    risk: RiskGrade
    affected: List[str] = field(default_factory=list)   # resolved blast radius
    warnings: List[str] = field(default_factory=list)
    rollback_plan: List[str] = field(default_factory=list)
    approvals_required: List[str] = field(default_factory=list)  # roles / humans
    confidence: float = 0.0                              # [0,1]


class DigitalTwin:
    """Static dependency graph + rule-based risk grading."""

    def __init__(self) -> None:
        self._deps: Dict[str, Set[str]] = {}

    def declare_dependency(self, node: str, depends_on: Sequence[str]) -> None:
        self._deps.setdefault(node, set()).update(depends_on)

    def dependents(self, node: str) -> Set[str]:
        """All nodes that transitively depend on ``node``."""
        out: Set[str] = set()
        for n, deps in self._deps.items():
            if node in deps:
                out.add(n)
        # transitive closure
        frontier = set(out)
        while frontier:
            next_frontier: Set[str] = set()
            for n, deps in self._deps.items():
                if n in out:
                    continue
                if deps & frontier:
                    next_frontier.add(n)
            out |= next_frontier
            frontier = next_frontier
        return out

    def simulate(
        self,
        change: ProposedChange,
        mode: SimulationMode = SimulationMode.STATIC,
    ) -> ImpactReport:
        affected: List[str] = []
        for t in change.targets:
            affected.append(t)
            affected.extend(sorted(self.dependents(t)))
        # dedupe preserving order
        seen: Set[str] = set()
        affected_dedup = [a for a in affected if not (a in seen or seen.add(a))]

        warnings: List[str] = []
        approvals: List[str] = []
        risk = RiskGrade.TRIVIAL

        if change.touches_credentials:
            warnings.append("change touches credentials")
            approvals.append("human")
            risk = RiskGrade.HIGH
        if not change.reversible:
            warnings.append("change is not reversible")
            approvals.append("human")
            risk = _max_risk(risk, RiskGrade.HIGH)
        if change.requires_network:
            warnings.append("change requires outbound network")
            risk = _max_risk(risk, RiskGrade.MEDIUM)
        if len(affected_dedup) >= 5:
            warnings.append(f"wide blast radius: {len(affected_dedup)} nodes")
            risk = _max_risk(risk, RiskGrade.MEDIUM)
        if len(affected_dedup) >= 10:
            risk = _max_risk(risk, RiskGrade.HIGH)
        if change.kind == "service_restart":
            risk = _max_risk(risk, RiskGrade.MEDIUM)
        if change.kind == "file_edit" and any(
            t.startswith("/etc/") or t.startswith("/boot/") for t in change.targets
        ):
            risk = _max_risk(risk, RiskGrade.HIGH)
            approvals.append("human")

        rollback = self._rollback_plan(change)
        confidence = {
            SimulationMode.STATIC: 0.5,
            SimulationMode.DEPENDENCY: 0.65,
            SimulationMode.ISOLATED: 0.8,
            SimulationMode.SCENARIO: 0.9,
        }[mode]

        return ImpactReport(
            change_id=change.change_id,
            mode=mode,
            risk=risk,
            affected=affected_dedup,
            warnings=warnings,
            rollback_plan=rollback,
            approvals_required=sorted(set(approvals)),
            confidence=confidence,
        )

    def _rollback_plan(self, change: ProposedChange) -> List[str]:
        if not change.reversible:
            return ["no automatic rollback — snapshot system state before applying"]
        if change.kind == "file_edit":
            return [f"restore backup of {t}" for t in change.targets]
        if change.kind == "service_restart":
            return [f"restart {t} with previous config" for t in change.targets]
        if change.kind == "command":
            return ["review command history", "undo last command manually if needed"]
        return ["revert via the inverse of the change procedure"]


_ORDER = [RiskGrade.TRIVIAL, RiskGrade.LOW, RiskGrade.MEDIUM, RiskGrade.HIGH, RiskGrade.CRITICAL]


def _max_risk(a: RiskGrade, b: RiskGrade) -> RiskGrade:
    return _ORDER[max(_ORDER.index(a), _ORDER.index(b))]
