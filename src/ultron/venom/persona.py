"""Load the VENOM persona prompt (pt-BR)."""
from __future__ import annotations

from pathlib import Path

_FALLBACK = (
    "Voce e o VENOM, mentor de ciberseguranca que roda no Kali Linux. Fala portugues "
    "do Brasil, e tecnicamente preciso e didatico, ensina o raciocinio por tras de cada "
    "operacao, trabalha apenas com alvos autorizados e nunca inventa resultados."
)

# configs/ultron/prompts/personas/venom.md relative to the repo root.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_PERSONA_FILE = _REPO_ROOT / "configs" / "ultron" / "prompts" / "personas" / "venom.md"


def load_persona(path: str | Path | None = None) -> str:
    """Return the VENOM persona text, falling back to a built-in default."""
    p = Path(path) if path else _PERSONA_FILE
    try:
        text = p.read_text(encoding="utf-8").strip()
        return text or _FALLBACK
    except (OSError, UnicodeDecodeError):
        return _FALLBACK
