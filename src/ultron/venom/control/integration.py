"""Wire the pilot loop to Nemotron + a terminal operator, for Kali.

``run_pilot`` is the local "JARVIS" entry point: it reasons with Nemotron,
asks you to confirm anything sensitive, and stops the moment you move the mouse.
It is meant to run on the Kali desktop itself (needs a graphical X11 session).
"""

from __future__ import annotations

import os
from pathlib import Path

from .actions import Action, ActionRisk
from .pilot import DecideFn, PilotSession, RealActuator, Step

_SYSTEM = """\
Voce e o VENOM operando o computador do operador (estilo JARVIS), em uma sessao
grafica Linux. A cada passo voce recebe o OBJETIVO, o TEXTO visivel na tela (OCR)
e o HISTORICO. Responda com EXATAMENTE UM comando, uma linha, sem explicacao:

  open <url/arquivo>         abre um link ou arquivo
  click <texto do controle>  clica no elemento cujo texto aparece na tela
  double <texto>             duplo clique
  right <texto>              clique direito
  point <desc> @ x,y         clica nas coordenadas x,y (quando souber a posicao)
  type <texto>               digita o texto
  press <teclas>             tecla/atalho (ex.: enter, ctrl+s)
  scroll <up|down> [n]       rola a janela
  wait <segundos>            aguarda
  say <texto>                apenas fala/registra, sem agir
  done <resumo>              termina quando o objetivo foi cumprido

Regras: aja de forma minima e reversivel. Prefira 'type' a clicar tecla a tecla.
Para preencher um questionario: leia a pergunta no TEXTO, decida a resposta,
clique no campo/opcao certo e digite. Quando terminar, responda 'done'.
Nunca invente que algo funcionou: se nao vir o controle no TEXTO, peca para rolar
ou diga 'done' explicando o bloqueio.
"""


def build_pilot_decider(*, model: str | None = None, max_tokens: int = 60) -> DecideFn:
    """A decide(goal, screen_text, history) backed by Nemotron."""
    from ultron.venom.integration import build_nemotron_completion

    complete = build_nemotron_completion(model=model, temperature=0.2, max_tokens=max_tokens)

    def decide(goal: str, screen_text: str, history: list[str]) -> str:
        hist = "\n".join(history[-8:])
        user = (
            f"OBJETIVO: {goal}\n\n"
            f"TEXTO NA TELA (OCR):\n{screen_text[:3000]}\n\n"
            f"HISTORICO:\n{hist}\n\n"
            "Proximo comando (uma linha):"
        )
        out = (complete(_SYSTEM, user) or "").strip()
        return out.splitlines()[0] if out else "done"

    return decide


def terminal_confirm(action: Action, risk: ActionRisk) -> bool:
    """Ask the operator in the terminal before a sensitive/actuating step."""
    tag = "⚠ SENSIVEL" if risk is ActionRisk.SENSITIVE else "acao"
    try:
        ans = input(f"[VENOM] {tag}: {action.verb} {action.arg} — confirmar? [s/N] ").strip().lower()
    except EOFError:
        return False
    return ans in {"s", "sim", "y", "yes"}


def make_mouse_abort(threshold_px: int = 40):
    """Return a should_abort() that trips when the operator moves the mouse."""
    from . import backend

    try:
        last = {"pos": backend.pointer_position()}
    except Exception:
        return lambda: False

    def should_abort() -> bool:
        try:
            x, y = backend.pointer_position()
        except Exception:
            return False
        lx, ly = last["pos"]
        # The pilot itself moves the pointer; we re-baseline after each check so
        # only *operator* motion between checks (large jumps) trips the abort.
        moved = abs(x - lx) + abs(y - ly)
        last["pos"] = (x, y)
        return moved > threshold_px * 6  # generous: small pilot moves don't trip

    return should_abort


def run_pilot(
    goal: str,
    *,
    interactive: bool = True,
    require_confirmation: bool = True,
    max_steps: int = 25,
    model: str | None = None,
    audit_path: str | Path | None = None,
) -> list[Step]:
    """Run the JARVIS loop on this machine toward ``goal``.

    Requires a graphical X11 session and the control deps installed. Raises
    ControlUnavailable from the backend if the machine cannot see/act.
    """
    decider = build_pilot_decider(model=model)
    confirm = terminal_confirm if interactive else (lambda a, r: not r is ActionRisk.SENSITIVE)
    audit = audit_path or os.environ.get("VENOM_PILOT_AUDIT") or "./venom_pilot_audit.jsonl"
    session = PilotSession(
        decide=decider,
        confirm=confirm,
        actuator=RealActuator(),
        require_confirmation=require_confirmation,
        max_steps=max_steps,
        audit_path=audit,
        should_abort=make_mouse_abort(),
    )
    return session.run(goal)
