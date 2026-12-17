"""Kali terminal observation.

Two complementary capabilities:

1. ``ShellObserver`` — parses an OSC 133-style marker stream emitted by the
   user's shell (see ``BASH_INTEGRATION``) and reconstructs the command
   lifecycle deterministically:

       PROMPT_SHOWN -> TYPING -> SUBMITTED -> RUNNING -> COMPLETED | FAILED

   This is how iTerm2 / VS Code shell integration works. It lets VENOM tell a
   command being *typed* apart from one being *submitted*, a process *running*
   from one that *completed*, and a success from a failure — without ever
   executing anything itself.

2. ``run_in_pty`` — spawns a single command in a pseudo-terminal and captures
   its combined output and exit code, for the cases where VENOM is asked to run
   (and observe) a command through the broker.

Standard library only.
"""
from __future__ import annotations

import os
import pty
import re
import select
import shlex
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum

from .tools import ToolInfo, get_tool

# ---------------------------------------------------------------------------
# Shell integration markers (OSC 133) + custom command marker (OSC 633;E)
# ---------------------------------------------------------------------------
# A = prompt start, B = prompt end (input begins), C = command pre-exec,
# D;<code> = command finished. We also emit E;<cmd> with the command line so the
# text is captured reliably even when the terminal does not echo it.
_OSC = r"\x1b\]"
_BEL = r"(?:\x07|\x1b\\)"
_RE_A = re.compile(_OSC + r"133;A" + _BEL)
_RE_B = re.compile(_OSC + r"133;B" + _BEL)
_RE_C = re.compile(_OSC + r"133;C" + _BEL)
_RE_D = re.compile(_OSC + r"133;D;(-?\d+)" + _BEL)
_RE_E = re.compile(_OSC + r"633;E;([^\x07\x1b]*)" + _BEL)

# Bash snippet the installer drops into the user's shell to emit the markers.
BASH_INTEGRATION = r"""
# >>> VENOM shell integration >>>
# Emite marcadores OSC 133/633 para o observador do VENOM reconhecer o ciclo de
# vida de cada comando. Nao executa nada; apenas anota inicio/fim e codigo de saida.
__venom_preexec() {
  printf '\033]633;E;%s\007' "$1"
  printf '\033]133;C\007'
}
__venom_precmd() {
  local ec=$?
  printf '\033]133;D;%s\007' "$ec"
  printf '\033]133;A\007'
}
if [ -n "$BASH_VERSION" ]; then
  PS0='\[\033]133;C\007\]'
  PROMPT_COMMAND='__venom_precmd'"${PROMPT_COMMAND:+;$PROMPT_COMMAND}"
  trap '__venom_preexec "$BASH_COMMAND"' DEBUG
fi
# <<< VENOM shell integration <<<
"""


class CommandState(str, Enum):
    PROMPT_SHOWN = "prompt_shown"   # shell exibiu o prompt, aguardando entrada
    TYPING = "typing"               # usuario digitando (ainda nao enviou)
    SUBMITTED = "submitted"         # Enter pressionado, comando enviado
    RUNNING = "running"             # processo executando
    COMPLETED = "completed"         # terminou com sucesso (exit 0)
    FAILED = "failed"               # terminou com erro (exit != 0)


@dataclass
class ObservedCommand:
    command: str = ""
    state: CommandState = CommandState.PROMPT_SHOWN
    output: str = ""
    exit_code: int | None = None
    started_at: float | None = None
    finished_at: float | None = None

    @property
    def tool(self) -> ToolInfo | None:
        if not self.command:
            return None
        try:
            first = next(
                (p for p in shlex.split(self.command) if "=" not in p or p.startswith("-")),
                "",
            )
        except ValueError:
            first = self.command.split()[0] if self.command.split() else ""
        return get_tool(os.path.basename(first)) if first else None

    @property
    def duration_s(self) -> float | None:
        if self.started_at is not None and self.finished_at is not None:
            return self.finished_at - self.started_at
        return None


EventCallback = Callable[[ObservedCommand], None]


class ShellObserver:
    """Consumes a terminal byte/char stream and tracks the command lifecycle.

    Feed raw terminal output via :meth:`feed`. Register :meth:`on_event` to be
    notified on every state transition. The observer never runs commands.
    """

    def __init__(self) -> None:
        self._buf = ""
        self._current = ObservedCommand()
        self._callbacks: list[EventCallback] = []
        self.history: list[ObservedCommand] = []

    def on_event(self, cb: EventCallback) -> None:
        self._callbacks.append(cb)

    def _emit(self) -> None:
        for cb in self._callbacks:
            cb(self._current)

    def _transition(self, state: CommandState) -> None:
        self._current.state = state
        self._emit()

    def feed(self, chunk: str) -> None:
        """Feed a chunk of terminal output; parse markers in order."""
        self._buf += chunk
        # Process every marker we can find, left to right.
        while True:
            match, kind = self._next_marker()
            if match is None:
                break
            before = self._buf[: match.start()]
            # Text before a marker that belongs to the running command is output.
            if self._current.state in (CommandState.RUNNING, CommandState.SUBMITTED) and before:
                self._current.output += before
            self._buf = self._buf[match.end():]
            self._apply(kind, match)

    def _next_marker(self):
        candidates = []
        for kind, rx in (("A", _RE_A), ("B", _RE_B), ("C", _RE_C), ("D", _RE_D), ("E", _RE_E)):
            m = rx.search(self._buf)
            if m:
                candidates.append((m.start(), kind, m))
        if not candidates:
            return None, None
        candidates.sort(key=lambda t: t[0])
        _, kind, m = candidates[0]
        return m, kind

    def _apply(self, kind: str, match: re.Match) -> None:
        if kind == "A":
            # New prompt shown -> start a fresh command context.
            self._current = ObservedCommand(state=CommandState.PROMPT_SHOWN)
            self._emit()
        elif kind == "B":
            self._transition(CommandState.TYPING)
        elif kind == "E":
            self._current.command = match.group(1)
            self._transition(CommandState.SUBMITTED)
        elif kind == "C":
            self._current.started_at = time.monotonic()
            self._transition(CommandState.RUNNING)
        elif kind == "D":
            code = int(match.group(1))
            self._current.exit_code = code
            self._current.finished_at = time.monotonic()
            self._current.output = self._current.output.strip("\r\n")
            self._transition(
                CommandState.COMPLETED if code == 0 else CommandState.FAILED
            )
            self.history.append(self._current)

    @property
    def current(self) -> ObservedCommand:
        return self._current


# ---------------------------------------------------------------------------
# PTY execution (observe a command VENOM is asked to run)
# ---------------------------------------------------------------------------
@dataclass
class PtyResult:
    command: str
    exit_code: int
    output: str
    duration_s: float
    timed_out: bool = False


def run_in_pty(command: list[str] | str, *, timeout: int = 120, cwd: str | None = None) -> PtyResult:
    """Run a single command in a PTY and capture combined output + exit code.

    A PTY makes interactive tools behave as they would for a human operator
    (colour, progress, line buffering).
    """
    if isinstance(command, str):
        argv = shlex.split(command)
    else:
        argv = command
    master, slave = pty.openpty()
    start = time.monotonic()
    timed_out = False
    output = bytearray()
    try:
        proc = subprocess.Popen(  # noqa: S603
            argv, stdin=slave, stdout=slave, stderr=slave, cwd=cwd, close_fds=True,
        )
        os.close(slave)
        deadline = start + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                proc.kill()
                break
            r, _, _ = select.select([master], [], [], min(remaining, 0.5))
            if master in r:
                try:
                    data = os.read(master, 65536)
                except OSError:
                    break
                if not data:
                    break
                output.extend(data)
            if proc.poll() is not None:
                # Drain any remaining buffered output.
                while True:
                    r, _, _ = select.select([master], [], [], 0.05)
                    if master not in r:
                        break
                    try:
                        data = os.read(master, 65536)
                    except OSError:
                        break
                    if not data:
                        break
                    output.extend(data)
                break
        code = proc.wait(timeout=5) if not timed_out else 124
    finally:
        try:
            os.close(master)
        except OSError:
            pass
    return PtyResult(
        command=" ".join(argv),
        exit_code=code,
        output=output.decode(errors="replace"),
        duration_s=time.monotonic() - start,
        timed_out=timed_out,
    )
