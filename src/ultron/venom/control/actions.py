"""JARVIS command grammar and risk classification (pure logic, stdlib only).

The pilot speaks a tiny verb language, mirroring the Windows Pilot so the UX is
the same across platforms:

    open <app/url>              launch or focus something
    click <target>             click a control found by its visible text
    point <description>        click by sight at x,y the vision model returned
    double <target>            double-click
    right <target>             right-click
    type <text>                type literal text
    press <keys>               press a key / chord (e.g. "enter", "ctrl+s")
    scroll <up|down> [amount]  scroll the active window
    move <x> <y>               move the pointer to absolute coords
    wait <seconds>             pause
    say <text>                 speak / log, no action
    done [text]                finish the run

Risk drives the confirmation gate in :mod:`pilot`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum


class ActionRisk(str, Enum):
    SAFE = "safe"             # observe/speak/move/scroll/wait — no side effects
    STATE_CHANGING = "state_changing"  # click/type/press — alters app state
    SENSITIVE = "sensitive"   # submit/pay/delete/send — needs explicit OK


# Words that make a click/type/press SENSITIVE (pt-BR + en).
_SENSITIVE = re.compile(
    r"\b("
    r"delete|remove|apagar|excluir|deletar|"
    r"pay|payment|pagar|comprar|buy|purchase|checkout|finalizar|"
    r"send|enviar|submit|enviar|confirmar|confirm|"
    r"transfer|transferir|wire|"
    r"format|formatar|wipe|shutdown|desligar|reiniciar|reboot|"
    r"sudo|rm\b|senha|password|login|sign ?in|entrar"
    r")\b",
    re.I,
)

_VERBS = {
    "open", "click", "point", "double", "right",
    "type", "press", "scroll", "move", "wait", "say", "done",
}

# Verbs that actuate the machine (vs. pure observation).
_ACTUATING = {"open", "click", "point", "double", "right", "type", "press", "scroll", "move"}

_GRAMMAR = re.compile(
    r"^(?P<cmd>open|click|point|double|right|type|press|scroll|move|wait|say|done)\b\s*(?P<rest>.*)$",
    re.I | re.S,
)


@dataclass
class Action:
    verb: str
    arg: str = ""
    # filled by parse for structured verbs
    x: int | None = None
    y: int | None = None
    reasons: list[str] = field(default_factory=list)

    @property
    def actuates(self) -> bool:
        return self.verb in _ACTUATING


def parse_action(line: str) -> Action | None:
    """Parse one JARVIS command line. Returns None if it isn't a command."""
    line = (line or "").strip()
    if not line:
        return None
    m = _GRAMMAR.match(line)
    if not m:
        return None
    verb = m.group("cmd").lower()
    rest = (m.group("rest") or "").strip()

    if verb == "move":
        nums = re.findall(r"-?\d+", rest)
        if len(nums) >= 2:
            return Action(verb="move", arg=rest, x=int(nums[0]), y=int(nums[1]))
        return Action(verb="move", arg=rest, reasons=["coordenadas invalidas"])

    if verb == "point":
        # "point <desc> @ x,y" — coords may be appended by the vision model
        nums = re.findall(r"-?\d+", rest)
        x, y = (int(nums[-2]), int(nums[-1])) if len(nums) >= 2 else (None, None)
        return Action(verb="point", arg=rest, x=x, y=y)

    return Action(verb=verb, arg=rest)


def classify_action(action: Action) -> ActionRisk:
    """Classify an action for the confirmation gate."""
    if action.verb in {"say", "wait"}:
        return ActionRisk.SAFE
    if action.verb in {"move", "scroll"}:
        return ActionRisk.SAFE
    if action.verb == "done":
        return ActionRisk.SAFE
    # Actuating verbs: sensitive if their target/text reads like a commit action.
    if _SENSITIVE.search(action.arg or ""):
        return ActionRisk.SENSITIVE
    if action.verb in {"open"}:
        # opening a URL/app is low-impact but still an action
        return ActionRisk.STATE_CHANGING
    return ActionRisk.STATE_CHANGING


def is_known_verb(word: str) -> bool:
    return word.lower() in _VERBS
