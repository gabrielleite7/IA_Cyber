"""Model provider contract.

Keep this module stdlib-only. The real NVIDIA NIM / OpenAI-compatible
HTTP implementation lives on Kali; it wraps this Protocol.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Protocol, Sequence, Tuple


class ModelTier(str, Enum):
    ULTRA = "ultra"
    SUPER = "super"


@dataclass(frozen=True)
class ModelInfo:
    tier: ModelTier
    name: str                       # e.g. "nemotron-ultra-253b"
    context_window: int             # tokens
    supports_tools: bool = True
    supports_streaming: bool = True
    supports_json_mode: bool = True


@dataclass(frozen=True)
class ModelRequest:
    system: str
    messages: Tuple[Dict[str, str], ...]   # [{"role":"user"/"assistant","content":...}]
    tools: Tuple[Dict[str, object], ...] = field(default_factory=tuple)
    max_tokens: int = 1024
    temperature: float = 0.2
    stop: Tuple[str, ...] = field(default_factory=tuple)
    json_mode: bool = False
    tier_hint: Optional[ModelTier] = None   # router output; provider may ignore


@dataclass(frozen=True)
class ModelResponse:
    tier: ModelTier
    model: str
    text: str
    tool_calls: Tuple[Dict[str, object], ...] = field(default_factory=tuple)
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    finish_reason: str = "stop"
    raw: Optional[Dict[str, object]] = None  # provider-specific payload


class DegradedProviderError(RuntimeError):
    """Raised when neither tier is available."""


class ModelProvider(Protocol):
    """Implemented by any concrete backend (NIM, OpenAI-compat, mock)."""

    def available_tiers(self) -> Sequence[ModelTier]: ...
    def info(self, tier: ModelTier) -> Optional[ModelInfo]: ...
    def complete(self, tier: ModelTier, request: ModelRequest) -> ModelResponse: ...
