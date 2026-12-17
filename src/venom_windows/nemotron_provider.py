"""Provider HTTP para a API OpenAI-compatível da NVIDIA Nemotron.

Implementa o Protocol ``ultron.venom.models.provider.ModelProvider`` (quando o
pacote base está disponível) consumindo o endpoint
``POST /chat/completions`` do NVIDIA NIM. Usa ``httpx``.

Carregado apenas no backend empacotado — os testes stdlib-only não o importam.
"""
from __future__ import annotations

import time
from typing import Dict, List, Optional, Sequence

try:
    import httpx
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore

from ultron.venom.models.provider import (  # type: ignore
    DegradedProviderError,
    ModelInfo,
    ModelRequest,
    ModelResponse,
    ModelTier,
)


class NemotronProvider:
    """Provider OpenAI-compatível para NVIDIA Nemotron Ultra/Super."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        ultra_model: str,
        super_model: str,
        timeout_s: float = 60.0,
    ) -> None:
        if httpx is None:
            raise DegradedProviderError("httpx ausente; instale fastapi[standard] ou httpx")
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._models: Dict[ModelTier, str] = {
            ModelTier.ULTRA: ultra_model,
            ModelTier.SUPER: super_model,
        }
        self._client = httpx.Client(timeout=timeout_s)

    # ------------------------------------------------------------------
    # ModelProvider protocol
    # ------------------------------------------------------------------

    def available_tiers(self) -> Sequence[ModelTier]:
        return (ModelTier.ULTRA, ModelTier.SUPER)

    def info(self, tier: ModelTier) -> Optional[ModelInfo]:
        name = self._models.get(tier)
        if name is None:
            return None
        return ModelInfo(
            tier=tier,
            name=name,
            context_window=131_072,
            supports_tools=True,
            supports_streaming=True,
            supports_json_mode=True,
        )

    def complete(self, tier: ModelTier, request: ModelRequest) -> ModelResponse:
        model = self._models.get(tier)
        if model is None:
            raise DegradedProviderError(f"tier indisponível: {tier}")

        messages: List[Dict[str, str]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        for m in request.messages:
            messages.append({"role": m.get("role", "user"), "content": m.get("content", "")})

        body: Dict[str, object] = {
            "model": model,
            "messages": messages,
            "max_tokens": int(request.max_tokens),
            "temperature": float(request.temperature),
            "stream": False,
        }
        if request.stop:
            body["stop"] = list(request.stop)
        if request.json_mode:
            body["response_format"] = {"type": "json_object"}

        headers = {
            "authorization": f"Bearer {self._api_key}",
            "accept": "application/json",
            "content-type": "application/json",
        }

        t0 = time.time()
        try:
            resp = self._client.post(
                f"{self._base_url}/chat/completions",
                json=body, headers=headers,
            )
        except httpx.HTTPError as exc:
            raise DegradedProviderError(f"erro HTTP ao chamar Nemotron: {exc}") from exc
        if resp.status_code >= 400:
            raise DegradedProviderError(f"Nemotron {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        try:
            choice = data["choices"][0]
            text = choice["message"]["content"] or ""
            finish = choice.get("finish_reason", "stop")
            usage = data.get("usage") or {}
        except (KeyError, IndexError, TypeError) as exc:
            raise DegradedProviderError(f"resposta Nemotron malformada: {exc}") from exc

        return ModelResponse(
            tier=tier,
            model=model,
            text=text,
            tool_calls=(),
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            latency_ms=int((time.time() - t0) * 1000),
            finish_reason=finish,
            raw=data,
        )


__all__ = ["NemotronProvider"]
