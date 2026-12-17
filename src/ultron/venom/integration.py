"""Bridge between the VENOM layer and the base inference engine.

Builds a :data:`~ultron.venom.agents.orchestrator.CompletionFn` backed by the
base framework's NVIDIA Nemotron (NIM) engine. The heavy engine is imported
lazily inside the factory, so importing this module (and unit-testing the VENOM
layer) never pulls in the ML stack.
"""
from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable

from .agents import Orchestrator
from .persona import load_persona


# Default Nemotron model when none is given / configured.
DEFAULT_MODEL = "nvidia/llama-3.3-nemotron-super-49b-v1"


def build_nemotron_completion(
    *, model: str | None = None, temperature: float = 0.4, max_tokens: int = 1024
) -> Callable[[str, str], str]:
    """Return a ``(system, user) -> text`` function backed by the NIM engine.

    Raises ``RuntimeError`` with a clear pt-BR message if the engine or key is
    unavailable, so the caller can degrade gracefully.
    """
    try:
        from ultron.core.types import Message, Role  # type: ignore
        from ultron.engine.nim import NIMEngine  # type: ignore
    except Exception as exc:  # pragma: no cover - requires base deps
        raise RuntimeError(
            "Motor NIM indisponivel: instale as dependencias do backend. "
            f"Detalhe: {exc}"
        ) from exc

    engine = NIMEngine()
    chosen_model = model or DEFAULT_MODEL

    def complete(system: str, user: str) -> str:
        messages = [
            Message(role=Role.SYSTEM, content=system),
            Message(role=Role.USER, content=user),
        ]
        result = engine.generate(
            messages, model=chosen_model, temperature=temperature, max_tokens=max_tokens
        )
        return (result or {}).get("content", "") if isinstance(result, dict) else str(result)

    return complete


def build_nemotron_stream(
    *, model: str | None = None, temperature: float = 0.4, max_tokens: int = 1024
) -> Callable[[str, str], AsyncIterator[str]]:
    """Return an async ``(system, user) -> AsyncIterator[str]`` token stream.

    Backed by the NIM engine's streaming API so the first token reaches the
    caller in well under a second instead of after the whole answer. Sends
    ``reasoning_effort=none`` so Nemotron does not "think" silently before the
    first word (roughly 1.7s -> 0.6s to first token). Raises ``RuntimeError``
    with a pt-BR message when the engine/key is unavailable.

    When ``VENOM_FAST_HOST`` is set (e.g. a local Ollama/NIM at
    ``http://127.0.0.1:11434``), short prompts are routed there through the
    optional fast-path for sub-second local answers; everything else uses
    Nemotron. The fast-path is strictly opt-in and never required.
    """
    try:
        from ultron.core.types import Message, Role  # type: ignore
        from ultron.engine.nim import NIMEngine  # type: ignore
    except Exception as exc:  # pragma: no cover - requires base deps
        raise RuntimeError(
            "Motor NIM indisponivel: instale as dependencias do backend. "
            f"Detalhe: {exc}"
        ) from exc

    primary = NIMEngine()
    chosen_model = model or DEFAULT_MODEL

    fast_host = os.environ.get("VENOM_FAST_HOST", "").strip()
    fast_model = os.environ.get("VENOM_FAST_MODEL", "").strip()
    fast_engine = NIMEngine(host=fast_host) if fast_host and fast_model else None
    try:
        fast_max_chars = int(os.environ.get("VENOM_FAST_MAX_CHARS", "160"))
    except ValueError:
        fast_max_chars = 160

    async def stream(system: str, user: str) -> AsyncIterator[str]:
        messages = [
            Message(role=Role.SYSTEM, content=system),
            Message(role=Role.USER, content=user),
        ]
        use_fast = fast_engine is not None and len(user) <= fast_max_chars
        if use_fast:
            try:
                async for tok in fast_engine.stream(
                    messages,
                    model=fast_model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                ):
                    yield tok
                return
            except Exception:  # noqa: BLE001 - fall through to Nemotron
                pass
        async for tok in primary.stream(
            messages,
            model=chosen_model,
            temperature=temperature,
            max_tokens=max_tokens,
            reasoning_effort="none",
        ):
            yield tok

    return stream


def build_orchestrator(**kwargs) -> Orchestrator:
    """Construct a VENOM orchestrator wired to Nemotron with the VENOM persona.

    Both the blocking completion and the streaming token source are wired, so
    callers can use ``handle`` (full text) or ``stream_handle`` (low-latency
    token stream) as appropriate.
    """
    return Orchestrator(
        complete=build_nemotron_completion(**kwargs),
        stream_complete=build_nemotron_stream(**kwargs),
        persona_prefix=load_persona(),
    )
