"""Situational awareness engine.

Maintains a snapshot of the current operating context. Event-driven:
callers push events; the snapshot updates in place without invoking the LLM.

Inputs it accepts:
  - voice events       (wake, speech start/end)
  - terminal events    (cwd, command, exit code)
  - desktop events     (focused app, window title)
  - investigation events (phase, target)
  - agent events       (started, finished)
  - knowledge events   (newly indexed doc)
  - task events        (started, blocked, finished)

Outputs:
  - Snapshot (dataclass) with structured fields
  - dirty flag: True when a watcher should re-render / push to UI

Thread-unsafe. Callers serialize via asyncio lock or dedicated thread.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Deque, Dict, Iterable, List, Optional, Sequence, Tuple


class EventSource(str, Enum):
    VOICE = "voice"
    TERMINAL = "terminal"
    DESKTOP = "desktop"
    INVESTIGATION = "investigation"
    AGENT = "agent"
    KNOWLEDGE = "knowledge"
    TASK = "task"


@dataclass(frozen=True)
class Event:
    source: EventSource
    at: datetime
    kind: str
    payload: Dict[str, object]


@dataclass
class TerminalState:
    cwd: Optional[str] = None
    last_command: Optional[str] = None
    last_exit: Optional[int] = None
    commands: int = 0


@dataclass
class InvestigationState:
    phase: Optional[str] = None
    targets: Tuple[str, ...] = ()
    scope_authorised: bool = False


@dataclass
class AgentState:
    active: Tuple[str, ...] = ()
    last_finished: Optional[str] = None


@dataclass
class Snapshot:
    at: datetime
    objective: Optional[str] = None
    user_active: bool = False
    current_app: Optional[str] = None
    terminal: TerminalState = field(default_factory=TerminalState)
    investigation: InvestigationState = field(default_factory=InvestigationState)
    agents: AgentState = field(default_factory=AgentState)
    knowledge_ingested: int = 0
    pending_tasks: Tuple[str, ...] = ()
    last_event_source: Optional[EventSource] = None

    def as_dict(self) -> Dict[str, object]:
        return {
            "at": self.at.isoformat(),
            "objective": self.objective,
            "user_active": self.user_active,
            "current_app": self.current_app,
            "terminal": {
                "cwd": self.terminal.cwd,
                "last_command": self.terminal.last_command,
                "last_exit": self.terminal.last_exit,
                "commands": self.terminal.commands,
            },
            "investigation": {
                "phase": self.investigation.phase,
                "targets": list(self.investigation.targets),
                "scope_authorised": self.investigation.scope_authorised,
            },
            "agents": {
                "active": list(self.agents.active),
                "last_finished": self.agents.last_finished,
            },
            "knowledge_ingested": self.knowledge_ingested,
            "pending_tasks": list(self.pending_tasks),
            "last_event_source": self.last_event_source.value if self.last_event_source else None,
        }


class AwarenessEngine:
    def __init__(
        self,
        *,
        max_log: int = 512,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._now = now
        self._snapshot = Snapshot(at=now())
        self._log: Deque[Event] = deque(maxlen=max_log)
        self._dirty = False
        self._pending: List[str] = []

    # ---- ingest --------------------------------------------------------

    def push(self, event: Event) -> Snapshot:
        self._log.append(event)
        self._snapshot.at = event.at
        self._snapshot.last_event_source = event.source

        if event.source is EventSource.VOICE:
            self._apply_voice(event)
        elif event.source is EventSource.TERMINAL:
            self._apply_terminal(event)
        elif event.source is EventSource.DESKTOP:
            self._apply_desktop(event)
        elif event.source is EventSource.INVESTIGATION:
            self._apply_investigation(event)
        elif event.source is EventSource.AGENT:
            self._apply_agent(event)
        elif event.source is EventSource.KNOWLEDGE:
            self._snapshot.knowledge_ingested += 1
        elif event.source is EventSource.TASK:
            self._apply_task(event)

        self._dirty = True
        return self._snapshot

    def set_objective(self, text: Optional[str]) -> None:
        self._snapshot.objective = text
        self._dirty = True

    # ---- reads ---------------------------------------------------------

    def snapshot(self) -> Snapshot:
        return self._snapshot

    def is_dirty(self) -> bool:
        return self._dirty

    def consume_dirty(self) -> bool:
        was = self._dirty
        self._dirty = False
        return was

    def log(self) -> List[Event]:
        return list(self._log)

    # ---- per-source handlers ------------------------------------------

    def _apply_voice(self, event: Event) -> None:
        kind = event.kind
        if kind in ("speech_start", "wake"):
            self._snapshot.user_active = True
        elif kind in ("speech_end", "silence"):
            self._snapshot.user_active = False

    def _apply_terminal(self, event: Event) -> None:
        payload = event.payload
        term = self._snapshot.terminal
        if event.kind == "cwd":
            cwd = payload.get("cwd")
            if isinstance(cwd, str):
                term.cwd = cwd
        elif event.kind == "command":
            cmd = payload.get("command")
            if isinstance(cmd, str):
                term.last_command = cmd
                term.commands += 1
        elif event.kind == "exit":
            code = payload.get("code")
            if isinstance(code, int):
                term.last_exit = code

    def _apply_desktop(self, event: Event) -> None:
        if event.kind == "focus":
            app = event.payload.get("app")
            if isinstance(app, str):
                self._snapshot.current_app = app

    def _apply_investigation(self, event: Event) -> None:
        inv = self._snapshot.investigation
        payload = event.payload
        if event.kind == "phase":
            phase = payload.get("phase")
            if isinstance(phase, str):
                inv.phase = phase
        elif event.kind == "target":
            target = payload.get("target")
            if isinstance(target, str):
                inv.targets = tuple(dict.fromkeys(list(inv.targets) + [target]))
        elif event.kind == "scope":
            scope = payload.get("authorised")
            if isinstance(scope, bool):
                inv.scope_authorised = scope

    def _apply_agent(self, event: Event) -> None:
        agents = self._snapshot.agents
        name = event.payload.get("name")
        if not isinstance(name, str):
            return
        if event.kind == "started":
            if name not in agents.active:
                agents.active = tuple(list(agents.active) + [name])
        elif event.kind == "finished":
            agents.active = tuple(n for n in agents.active if n != name)
            agents.last_finished = name

    def _apply_task(self, event: Event) -> None:
        name = event.payload.get("name")
        if not isinstance(name, str):
            return
        if event.kind == "started":
            if name not in self._snapshot.pending_tasks:
                self._snapshot.pending_tasks = tuple(
                    list(self._snapshot.pending_tasks) + [name]
                )
        elif event.kind in ("finished", "blocked"):
            self._snapshot.pending_tasks = tuple(
                n for n in self._snapshot.pending_tasks if n != name
            )
