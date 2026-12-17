"""Nemotron Ultra / Super router.

Heuristics (deterministic, auditable):

  * Explicit tier hint on the request wins (if available at runtime).
  * Then scoring: longer prompts, more messages, tool use, code blocks,
    investigation/planning verbs, or caller-provided signals push the
    decision toward ULTRA. Short classification / summarisation / format
    tasks go to SUPER.

Fallback: on Ultra failure, retry once on Super and record it.
Never auto-escalate a Super failure to Ultra on the same request (quality
would improve but silently inflates cost — require explicit retry).
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .metrics import MetricsLedger
from .provider import (
    DegradedProviderError,
    ModelInfo,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ModelTier,
)


class ComplexitySignal(str, Enum):
    LONG_PROMPT = "long_prompt"
    MANY_MESSAGES = "many_messages"
    TOOL_USE = "tool_use"
    CODE_IN_INPUT = "code_in_input"
    PLANNING_VERB = "planning_verb"
    INVESTIGATION = "investigation"
    EXPLICIT_HINT = "explicit_hint"
    CRITICAL_REVIEW = "critical_review"


@dataclass
class RoutingPolicy:
    ultra_score_threshold: int = 2
    long_prompt_chars: int = 2000
    many_messages_count: int = 8
    planning_verbs: Tuple[str, ...] = (
        "plan", "planeja", "implementar", "implement",
        "design", "arquitetura", "architecture",
        "investigate", "investigar", "debug", "profundo",
        "refactor", "refatorar",
    )
    investigation_verbs: Tuple[str, ...] = (
        "pentest", "red team", "blue team", "cve",
        "vulnerabilidade", "exploit", "forense", "análise",
    )


def default_policy() -> RoutingPolicy:
    return RoutingPolicy()


@dataclass
class RoutingDecision:
    tier: ModelTier
    signals: Tuple[ComplexitySignal, ...]
    score: int
    degraded: bool
    rationale: str


_CODE_FENCE = re.compile(r"```")


class ModelRouter:
    def __init__(
        self,
        provider: ModelProvider,
        *,
        policy: RoutingPolicy = default_policy(),
        metrics: Optional[MetricsLedger] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._provider = provider
        self._policy = policy
        self._metrics = metrics or MetricsLedger()
        self._clock = clock

    @property
    def metrics(self) -> MetricsLedger:
        return self._metrics

    def choose(self, request: ModelRequest) -> RoutingDecision:
        available = set(self._provider.available_tiers())
        if not available:
            raise DegradedProviderError("no model tier available")

        signals: List[ComplexitySignal] = []
        score = 0

        if request.tier_hint is not None and request.tier_hint in available:
            signals.append(ComplexitySignal.EXPLICIT_HINT)
            return RoutingDecision(
                tier=request.tier_hint,
                signals=tuple(signals),
                score=99,
                degraded=len(available) == 1,
                rationale="explicit hint honored",
            )

        combined = " ".join(m.get("content", "") for m in request.messages) + " " + request.system
        combined_lower = combined.lower()

        if len(combined) >= self._policy.long_prompt_chars:
            signals.append(ComplexitySignal.LONG_PROMPT)
            score += 1
        if len(request.messages) >= self._policy.many_messages_count:
            signals.append(ComplexitySignal.MANY_MESSAGES)
            score += 1
        if request.tools:
            signals.append(ComplexitySignal.TOOL_USE)
            score += 1
        if _CODE_FENCE.search(combined):
            signals.append(ComplexitySignal.CODE_IN_INPUT)
            score += 1
        if any(v in combined_lower for v in self._policy.planning_verbs):
            signals.append(ComplexitySignal.PLANNING_VERB)
            score += 1
        if any(v in combined_lower for v in self._policy.investigation_verbs):
            signals.append(ComplexitySignal.INVESTIGATION)
            score += 1

        picks_ultra = score >= self._policy.ultra_score_threshold
        if picks_ultra and ModelTier.ULTRA in available:
            tier = ModelTier.ULTRA
            rationale = f"score {score} >= {self._policy.ultra_score_threshold}"
        elif ModelTier.SUPER in available:
            tier = ModelTier.SUPER
            rationale = f"score {score} < {self._policy.ultra_score_threshold}"
        else:
            tier = ModelTier.ULTRA  # only Ultra available
            rationale = "super unavailable; routed to ultra"

        degraded = len(available) == 1
        if degraded:
            rationale += " (degraded: single-tier runtime)"

        return RoutingDecision(
            tier=tier,
            signals=tuple(signals),
            score=score,
            degraded=degraded,
            rationale=rationale,
        )

    def complete(self, request: ModelRequest) -> Tuple[ModelResponse, RoutingDecision]:
        decision = self.choose(request)
        started = self._clock()
        try:
            response = self._provider.complete(decision.tier, request)
            self._metrics.record(
                tier=response.tier,
                model=response.model,
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                latency_ms=response.latency_ms or int((self._clock() - started) * 1000),
                outcome="ok",
                reason=decision.rationale,
            )
            return response, decision
        except Exception as exc:
            # fallback only ULTRA -> SUPER, never the reverse
            available = set(self._provider.available_tiers())
            if decision.tier is ModelTier.ULTRA and ModelTier.SUPER in available:
                self._metrics.record(
                    tier=decision.tier,
                    model=str(exc.__class__.__name__),
                    input_tokens=0,
                    output_tokens=0,
                    latency_ms=int((self._clock() - started) * 1000),
                    outcome="fallback",
                    reason=f"ultra failed: {exc}",
                )
                response = self._provider.complete(ModelTier.SUPER, request)
                self._metrics.record(
                    tier=response.tier,
                    model=response.model,
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                    latency_ms=response.latency_ms,
                    outcome="ok",
                    reason="fallback from ultra",
                )
                return response, RoutingDecision(
                    tier=ModelTier.SUPER,
                    signals=decision.signals + (ComplexitySignal.EXPLICIT_HINT,),
                    score=decision.score,
                    degraded=True,
                    rationale="fallback from ultra",
                )
            self._metrics.record(
                tier=decision.tier,
                model="n/a",
                input_tokens=0,
                output_tokens=0,
                latency_ms=int((self._clock() - started) * 1000),
                outcome="error",
                reason=str(exc),
            )
            raise
