"""Organic Autonomy Loop.

Unifies the organic layer:

  * context_awareness.ContextAwareness
  * curiosity.CuriosityEngine
  * experience.ExperienceEngine
  * initiative via Opportunity dataclass (dependency-light shim)

Exposes a single ``tick(now)`` that advances every sub-engine and
returns actionable proposals. Nothing here calls out to tools or runs
commands; the integration layer is responsible for enacting proposals.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .context_awareness import ContextAwareness, ContextFact, Confidence
from .curiosity import CuriosityEngine, KnowledgeGap, CuriosityScore, Verdict
from .experience import ExperienceEngine, Experience


@dataclass
class Proposal:
    """One actionable item the organic loop surfaces."""
    kind: str                      # "learn" | "recall" | "ask" | "act"
    summary: str
    rationale: str
    confidence: float              # [0,1]
    at: float                      # monotonic ts
    payload: Dict[str, Any] = field(default_factory=dict)


class OrganicLoop:
    """Light orchestrator that does not own domain state.

    All sub-engines are injected so callers can reuse their own
    instances and so tests can run against a minimal setup.
    """

    def __init__(
        self,
        awareness: ContextAwareness,
        curiosity: CuriosityEngine,
        experience: ExperienceEngine,
    ) -> None:
        self.awareness = awareness
        self.curiosity = curiosity
        self.experience = experience

    def observe(self, fact: ContextFact, app: Optional[str] = None) -> None:
        self.awareness.set(fact, app=app)

    def consider_gap(self, gap: KnowledgeGap, score: CuriosityScore) -> Verdict:
        return self.curiosity.consider(gap, score)

    def tick(self, now: float) -> List[Proposal]:
        """Advance curiosity timeouts and surface current proposals."""
        self.curiosity.tick()
        proposals: List[Proposal] = []

        for exploration in self.curiosity.running():
            gap = exploration.gap
            proposals.append(
                Proposal(
                    kind="learn",
                    summary=f"explore gap: {gap.topic}",
                    rationale=f"{gap.kind.value} identified; curiosity accepted",
                    confidence=0.6,
                    at=now,
                    payload={"gap_id": gap.gap_id},
                )
            )

        # weak context → prompt a recall
        snapshot = self.awareness.snapshot()
        weak = [f for f in snapshot if f.confidence in (Confidence.HYPOTHESIS, Confidence.INFERENCE)]
        if weak:
            proposals.append(
                Proposal(
                    kind="recall",
                    summary=f"{len(weak)} weak context fact(s) pending confirmation",
                    rationale="hypotheses/inferences unconfirmed",
                    confidence=0.5,
                    at=now,
                    payload={"keys": [f.key for f in weak]},
                )
            )
        return proposals

    def ingest_experience(self, experience: Experience) -> None:
        """Pass-through, so callers interact with a single façade."""
        self.experience.ingest(experience)
