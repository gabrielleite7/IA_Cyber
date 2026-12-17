"""Bridge between the VENOM layer and the base inference engine.

Builds a :data:`~ultron.venom.agents.orchestrator.CompletionFn` backed by the
base framework's NVIDIA Nemotron (NIM) engine. The heavy engine is imported
lazily inside the factory, so importing this module (and unit-testing the VENOM
layer) never pulls in the ML stack.
"""
from __future__ import annotations

from collections.abc import Callable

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


def build_orchestrator(**kwargs) -> Orchestrator:
    """Construct a VENOM orchestrator wired to Nemotron with the VENOM persona."""
    return Orchestrator(
        complete=build_nemotron_completion(**kwargs),
        persona_prefix=load_persona(),
    )
