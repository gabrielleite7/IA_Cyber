from typing import List, Sequence

import pytest

from ultron.venom.models import (
    ComplexitySignal,
    DegradedProviderError,
    ModelInfo,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ModelRouter,
    ModelTier,
)


class _Provider:
    def __init__(self, tiers: Sequence[ModelTier], fail_tier: ModelTier | None = None) -> None:
        self._tiers = list(tiers)
        self._fail_tier = fail_tier
        self.calls: List[ModelTier] = []

    def available_tiers(self):
        return list(self._tiers)

    def info(self, tier):
        return ModelInfo(tier=tier, name=f"nemotron-{tier.value}", context_window=128_000)

    def complete(self, tier, request):
        self.calls.append(tier)
        if self._fail_tier is tier:
            raise RuntimeError(f"{tier.value} down")
        return ModelResponse(
            tier=tier,
            model=f"nemotron-{tier.value}",
            text="ok",
            input_tokens=100,
            output_tokens=10,
            latency_ms=42,
        )


def _req(msg: str, **kwargs):
    return ModelRequest(system="", messages=({"role": "user", "content": msg},), **kwargs)


def test_short_simple_prompt_routes_to_super():
    prov = _Provider([ModelTier.ULTRA, ModelTier.SUPER])
    router = ModelRouter(prov)
    decision = router.choose(_req("qual é o status?"))
    assert decision.tier is ModelTier.SUPER


def test_long_prompt_with_code_routes_to_ultra():
    prov = _Provider([ModelTier.ULTRA, ModelTier.SUPER])
    router = ModelRouter(prov)
    msg = "planeja o refactor:\n```python\ndef f():\n    pass\n```\n" + "x " * 1500
    decision = router.choose(_req(msg))
    assert decision.tier is ModelTier.ULTRA
    assert ComplexitySignal.LONG_PROMPT in decision.signals


def test_explicit_hint_wins():
    prov = _Provider([ModelTier.ULTRA, ModelTier.SUPER])
    router = ModelRouter(prov)
    decision = router.choose(_req("qual é o status?", tier_hint=ModelTier.ULTRA))
    assert decision.tier is ModelTier.ULTRA


def test_degraded_runtime_routes_everything_to_available_tier():
    prov = _Provider([ModelTier.SUPER])
    router = ModelRouter(prov)
    msg = "refatorar esse monorepo gigante " + "x " * 2000
    decision = router.choose(_req(msg))
    assert decision.tier is ModelTier.SUPER
    assert decision.degraded is True


def test_no_tier_raises():
    prov = _Provider([])
    router = ModelRouter(prov)
    with pytest.raises(DegradedProviderError):
        router.choose(_req("x"))


def test_ultra_failure_falls_back_to_super():
    prov = _Provider([ModelTier.ULTRA, ModelTier.SUPER], fail_tier=ModelTier.ULTRA)
    router = ModelRouter(prov)
    req = _req("investigar a rede com profundidade", tier_hint=ModelTier.ULTRA)
    response, decision = router.complete(req)
    assert response.tier is ModelTier.SUPER
    assert "fallback" in decision.rationale
    summary = router.metrics.summary()
    assert summary["ultra"]["fallback"] == 1
    assert summary["super"]["ok"] >= 1


def test_investigation_verb_adds_signal():
    prov = _Provider([ModelTier.ULTRA, ModelTier.SUPER])
    router = ModelRouter(prov)
    decision = router.choose(_req("analisar CVE-2024-1234 no servidor"))
    # investigação + "analisar" + "cve" push to ultra
    assert ComplexitySignal.INVESTIGATION in decision.signals
