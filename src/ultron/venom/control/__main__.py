"""Run the VENOM pilot from the terminal on Kali.

    python -m ultron.venom.control --check            # report capabilities only
    python -m ultron.venom.control "abra o firefox e pesquise nmap cheat sheet"

The loop confirms sensitive steps interactively and stops if you move the mouse.
Needs a graphical X11 session and the control deps (see docs/CONTROLE_LINUX.md).
"""

from __future__ import annotations

import sys

from .backend import capabilities


def _print_caps() -> None:
    c = capabilities()
    print("VENOM — capacidades de controle")
    print(f"  sessao        : {c.session}")
    print(f"  ver tela      : {c.screen_backend or '—'}  (can_see={c.can_see})")
    print(f"  mouse/teclado : {c.input_backend or '—'}  (can_act={c.can_act})")
    print(f"  OCR           : {c.ocr}")
    for n in c.notes:
        print(f"  • {n}")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"--check", "-c"}:
        _print_caps()
        return 0

    goal = " ".join(args)
    c = capabilities()
    if not c.can_act:
        print("Controle indisponivel nesta sessao:")
        _print_caps()
        return 2

    from .integration import run_pilot

    print(f"[VENOM] objetivo: {goal}")
    print("[VENOM] confirmo passos sensiveis; mova o mouse para abortar.\n")
    steps = run_pilot(goal, interactive=True)
    print("\n--- resumo ---")
    for s in steps:
        print(f"  {s.index:>2} {s.status:<10} {s.verb} {s.arg}  {('· ' + s.note) if s.note else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
