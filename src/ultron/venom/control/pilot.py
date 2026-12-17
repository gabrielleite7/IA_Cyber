"""The VENOM pilot loop: perceive → decide → confirm → act (Linux).

Like Tony Stark's JARVIS, but on a leash: the model proposes one small action
at a time, the operator confirms anything sensitive, and moving the mouse (or a
``should_abort`` callback) stops the run immediately.

The loop is dependency-injected so it is testable without a screen:
- ``decide(goal, screen_text, history) -> str`` returns ONE JARVIS command
  (see :mod:`.actions`). In production this is Nemotron.
- ``confirm(action, risk) -> bool`` is asked before SENSITIVE actions (and,
  when ``require_confirmation``, before any actuating action).
- ``actuator`` performs actions; the default drives the real backend, tests
  pass a fake that records calls.
"""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Protocol

from .actions import Action, ActionRisk, classify_action, parse_action

DecideFn = Callable[[str, str, list[str]], str]
ConfirmFn = Callable[[Action, ActionRisk], bool]


class Actuator(Protocol):
    def screenshot(self) -> tuple[bytes, tuple[int, int]]: ...
    def screen_text(self, png: bytes) -> str: ...
    def locate(self, png: bytes, target: str) -> tuple[int, int] | None: ...
    def move(self, x: int, y: int) -> None: ...
    def click(self, x: int | None, y: int | None, *, button: str, clicks: int) -> None: ...
    def type_text(self, text: str) -> None: ...
    def press(self, keys: str) -> None: ...
    def scroll(self, amount: int) -> None: ...
    def open(self, target: str) -> None: ...


class RealActuator:
    """Drives the real Linux backend. Imported lazily so no display is needed
    to construct a PilotSession."""

    def screenshot(self) -> tuple[bytes, tuple[int, int]]:
        from .backend import grab_screen

        return grab_screen()

    def screen_text(self, png: bytes) -> str:
        from .locate import read_screen_text

        return read_screen_text(png)

    def locate(self, png: bytes, target: str) -> tuple[int, int] | None:
        from .locate import find_best

        m = find_best(png, target)
        return m.center if m else None

    def move(self, x: int, y: int) -> None:
        from . import backend

        backend.move(x, y)

    def click(self, x, y, *, button="left", clicks=1) -> None:
        from . import backend

        backend.click(x, y, button=button, clicks=clicks)

    def type_text(self, text: str) -> None:
        from . import backend

        backend.type_text(text)

    def press(self, keys: str) -> None:
        from . import backend

        backend.press(keys)

    def scroll(self, amount: int) -> None:
        from . import backend

        backend.scroll(amount)

    def open(self, target: str) -> None:
        # xdg-open handles URLs and files; apps are better launched via the
        # terminal + execution broker, so we do not exec arbitrary commands here.
        subprocess.run(["xdg-open", target], check=False, timeout=10)


@dataclass
class Step:
    index: int
    raw: str
    verb: str
    arg: str
    risk: ActionRisk
    status: str              # done | skipped | blocked | not_found | aborted | error
    note: str = ""


@dataclass
class PilotSession:
    decide: DecideFn
    confirm: ConfirmFn | None = None
    actuator: Actuator = field(default_factory=RealActuator)
    require_confirmation: bool = True        # confirm every actuating step
    max_steps: int = 25
    audit_path: str | Path | None = None
    should_abort: Callable[[], bool] | None = None
    steps: list[Step] = field(default_factory=list)

    # -- helpers -----------------------------------------------------------
    def _gate(self, action: Action, risk: ActionRisk) -> bool:
        """Return True if the action may proceed."""
        if risk is ActionRisk.SENSITIVE:
            # Sensitive always needs an explicit yes.
            return bool(self.confirm and self.confirm(action, risk))
        if self.require_confirmation and action.actuates:
            return bool(self.confirm and self.confirm(action, risk))
        return True

    def _audit(self, step: Step) -> None:
        if not self.audit_path:
            return
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "index": step.index,
            "verb": step.verb,
            "arg": step.arg,
            "risk": step.risk.value,
            "status": step.status,
            "note": step.note,
        }
        p = Path(self.audit_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _record(self, index, action, risk, status, note="") -> Step:
        step = Step(index, f"{action.verb} {action.arg}".strip(), action.verb, action.arg, risk, status, note)
        self.steps.append(step)
        self._audit(step)
        return step

    # -- main loop ---------------------------------------------------------
    def run(self, goal: str) -> list[Step]:
        history: list[str] = []
        for i in range(1, self.max_steps + 1):
            if self.should_abort and self.should_abort():
                self._record(i, Action("done", "abort"), ActionRisk.SAFE, "aborted", "operador interrompeu")
                break

            png, _size = self.actuator.screenshot()
            try:
                text = self.actuator.screen_text(png)
            except Exception as exc:  # OCR may be unavailable; model can still use 'point'
                text = ""
                history.append(f"[sem OCR: {type(exc).__name__}]")

            raw = (self.decide(goal, text, history) or "").strip()
            action = parse_action(raw)
            if action is None:
                self._record(i, Action("say", raw), ActionRisk.SAFE, "skipped", "comando nao reconhecido")
                history.append(f"? {raw}")
                continue

            risk = classify_action(action)

            if action.verb == "done":
                self._record(i, action, risk, "done", action.arg)
                break
            if action.verb in {"say", "wait"}:
                if action.verb == "wait":
                    time.sleep(min(_as_float(action.arg, 1.0), 10.0))
                self._record(i, action, risk, "done")
                history.append(raw)
                continue

            if not self._gate(action, risk):
                self._record(i, action, risk, "blocked", "sem confirmacao do operador")
                history.append(f"[bloqueado] {raw}")
                # A blocked sensitive step ends the run; the operator said no.
                if risk is ActionRisk.SENSITIVE:
                    break
                continue

            try:
                note = self._execute(action, png)
                self._record(i, action, risk, note[0], note[1])
                history.append(raw)
            except Exception as exc:  # noqa: BLE001 - keep the loop resilient
                self._record(i, action, risk, "error", f"{type(exc).__name__}: {exc}")
                history.append(f"[erro] {raw}")
        return self.steps

    # -- action execution --------------------------------------------------
    def _execute(self, action: Action, png: bytes) -> tuple[str, str]:
        a = self.actuator
        v = action.arg
        if action.verb == "open":
            a.open(v)
            return ("done", f"abri {v}")
        if action.verb in {"click", "double", "right"}:
            button = "right" if action.verb == "right" else "left"
            clicks = 2 if action.verb == "double" else 1
            pos = a.locate(png, v)
            if pos is None:
                return ("not_found", f"nao encontrei '{v}' na tela")
            a.click(pos[0], pos[1], button=button, clicks=clicks)
            return ("done", f"{action.verb} em '{v}' @ {pos}")
        if action.verb == "point":
            if action.x is None or action.y is None:
                return ("not_found", "point sem coordenadas")
            a.click(action.x, action.y, button="left", clicks=1)
            return ("done", f"cliquei em {action.x},{action.y}")
        if action.verb == "move":
            if action.x is None or action.y is None:
                return ("error", "move sem coordenadas")
            a.move(action.x, action.y)
            return ("done", f"movi para {action.x},{action.y}")
        if action.verb == "type":
            a.type_text(v)
            return ("done", f"digitei {len(v)} caracteres")
        if action.verb == "press":
            a.press(v)
            return ("done", f"pressionei {v}")
        if action.verb == "scroll":
            amount = _scroll_amount(v)
            a.scroll(amount)
            return ("done", f"scroll {amount}")
        return ("skipped", f"verbo nao tratado: {action.verb}")


def _as_float(s: str, default: float) -> float:
    try:
        return float((s or "").split()[0])
    except (ValueError, IndexError):
        return default


def _scroll_amount(arg: str) -> int:
    low = (arg or "").lower()
    n = 5
    for tok in low.split():
        if tok.isdigit():
            n = int(tok)
    return -n if "down" in low or "baixo" in low else n
