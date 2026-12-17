"""Nemotron provider abstraction + Ultra/Super router.

Design:

  * ``ModelProvider`` is the stdlib Protocol — real HTTP clients (httpx,
    OpenAI-SDK-compatible, NVIDIA NIM) implement it on Kali.
  * ``ModelRouter`` picks Ultra or Super for each turn based on task
    complexity signals and records usage metrics for every call.
  * Graceful degradation: when only one tier is available at runtime, the
    router routes everything to it and logs the degraded state.
  * Fallback: Ultra->Super on Ultra failure, never the reverse (quality
    monotonicity).
"""
from .provider import (
    ModelTier,
    ModelInfo,
    ModelRequest,
    ModelResponse,
    ModelProvider,
    DegradedProviderError,
)
from .router import (
    ComplexitySignal,
    RoutingPolicy,
    RoutingDecision,
    ModelRouter,
    default_policy,
)
from .metrics import (
    CallRecord,
    MetricsLedger,
)

__all__ = [
    "ModelTier",
    "ModelInfo",
    "ModelRequest",
    "ModelResponse",
    "ModelProvider",
    "DegradedProviderError",
    "ComplexitySignal",
    "RoutingPolicy",
    "RoutingDecision",
    "ModelRouter",
    "default_policy",
    "CallRecord",
    "MetricsLedger",
]
