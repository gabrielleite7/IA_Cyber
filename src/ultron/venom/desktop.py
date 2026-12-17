"""Desktop awareness and permission-aware execution broker.

The LLM never interacts with the OS directly. Every desktop action goes
through this broker, which:

  1. Normalises the action into an Action dataclass.
  2. Classifies it (safe / confirm / high-risk / forbidden).
  3. Calls PermissionOracle if above the auto-threshold.
  4. Dispatches to the backend only on approval.

Backends (AT-SPI, D-Bus, xdotool, Wayland input) are injected via the
DesktopBackend Protocol. This module runs headless.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Dict, List, Optional, Protocol, Sequence, Tuple


class ActionKind(str, Enum):
    FOCUS_WINDOW = "focus_window"
    MOVE_WINDOW = "move_window"
    TYPE_TEXT = "type_text"
    PRESS_KEY = "press_key"
    CLICK = "click"
    OPEN_APP = "open_app"
    CLOSE_APP = "close_app"
    FILE_READ = "file_read"
    FILE_WRITE = "file_write"
    FILE_DELETE = "file_delete"
    NAVIGATE_URL = "navigate_url"
    TERMINAL_RUN = "terminal_run"


class Risk(str, Enum):
    SAFE = "safe"
    CONFIRM = "confirm"
    HIGH = "high"
    FORBIDDEN = "forbidden"


@dataclass
class Action:
    kind: ActionKind
    target: str
    args: Dict[str, object] = field(default_factory=dict)
    risk: Optional[Risk] = None
    reason: Optional[str] = None


@dataclass
class Outcome:
    ok: bool
    detail: str
    at: datetime


class DesktopBackend(Protocol):
    def execute(self, action: Action) -> Outcome: ...


class PermissionOracle(Protocol):
    def allows(self, action: Action) -> bool: ...


_HIGH_PATHS: Tuple[str, ...] = (
    "/etc/", "/boot/", "/root/", "/var/lib/", "/usr/bin/",
    "/.ssh/", "/.gnupg/", "/snap/", "/var/log/auth",
)
_FORBIDDEN_COMMANDS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\brm\s+-rf\s+/(?:\s|$)"),
    re.compile(r"\bmkfs\."),
    re.compile(r"\bdd\s+.*of=/dev/"),
    re.compile(r":\(\)\s*\{"),  # fork bomb skeleton
    re.compile(r"\bchmod\s+-R\s+777\s+/\b"),
    re.compile(r"\bshutdown\b"),
    re.compile(r"\breboot\b"),
)
_HIGH_COMMANDS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsudo\b"),
    re.compile(r"\bapt(-get)?\s+(install|remove|purge)\b"),
    re.compile(r"\bpacman\s+-S(y|u|R)"),
    re.compile(r"\bsystemctl\s+(start|stop|restart|disable|enable)"),
    re.compile(r"\bufw\s+(enable|disable|allow|deny)\b"),
    re.compile(r"\biptables\b"),
    re.compile(r"\bnmap\b"),
    re.compile(r"\bmetasploit\b|\bmsfconsole\b"),
    re.compile(r"\bhydra\b|\bjohn\b|\bhashcat\b"),
)


def classify_action(action: Action) -> Risk:
    if action.risk is not None:
        return action.risk

    if action.kind is ActionKind.FILE_DELETE:
        path = str(action.args.get("path", action.target))
        if any(path.startswith(p) for p in _HIGH_PATHS):
            return Risk.FORBIDDEN
        return Risk.HIGH

    if action.kind is ActionKind.FILE_WRITE:
        path = str(action.args.get("path", action.target))
        if any(path.startswith(p) for p in _HIGH_PATHS):
            return Risk.HIGH
        return Risk.CONFIRM

    if action.kind is ActionKind.FILE_READ:
        path = str(action.args.get("path", action.target))
        if any(path.startswith(p) for p in _HIGH_PATHS):
            return Risk.CONFIRM
        return Risk.SAFE

    if action.kind is ActionKind.TERMINAL_RUN:
        cmd = str(action.args.get("command", action.target))
        for pat in _FORBIDDEN_COMMANDS:
            if pat.search(cmd):
                return Risk.FORBIDDEN
        for pat in _HIGH_COMMANDS:
            if pat.search(cmd):
                return Risk.HIGH
        return Risk.CONFIRM

    if action.kind in (ActionKind.CLOSE_APP, ActionKind.NAVIGATE_URL):
        return Risk.CONFIRM

    if action.kind in (
        ActionKind.FOCUS_WINDOW,
        ActionKind.MOVE_WINDOW,
        ActionKind.OPEN_APP,
        ActionKind.PRESS_KEY,
        ActionKind.CLICK,
        ActionKind.TYPE_TEXT,
    ):
        # typing passwords is deliberately blocked — the pattern lives in args
        if action.kind is ActionKind.TYPE_TEXT:
            text = str(action.args.get("text", ""))
            if re.search(r"(?i)(password|senha|token|secret)", text):
                return Risk.HIGH
        return Risk.SAFE

    return Risk.CONFIRM


@dataclass
class BrokerConfig:
    auto_threshold: Risk = Risk.SAFE   # anything stricter than this needs oracle


class DesktopBroker:
    def __init__(
        self,
        backend: DesktopBackend,
        oracle: PermissionOracle,
        *,
        config: BrokerConfig = BrokerConfig(),
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._backend = backend
        self._oracle = oracle
        self._config = config
        self._now = now
        self._audit: List[Tuple[Action, Risk, Outcome]] = []

    def submit(self, action: Action) -> Outcome:
        risk = classify_action(action)
        if risk is Risk.FORBIDDEN:
            outcome = Outcome(False, f"forbidden action rejected: {action.kind.value}", self._now())
            self._audit.append((action, risk, outcome))
            return outcome

        needs_approval = _RISK_ORDER[risk] > _RISK_ORDER[self._config.auto_threshold]
        if needs_approval and not self._oracle.allows(action):
            outcome = Outcome(False, f"permission denied for {action.kind.value}", self._now())
            self._audit.append((action, risk, outcome))
            return outcome

        outcome = self._backend.execute(action)
        self._audit.append((action, risk, outcome))
        return outcome

    def audit(self) -> List[Tuple[Action, Risk, Outcome]]:
        return list(self._audit)


_RISK_ORDER = {Risk.SAFE: 0, Risk.CONFIRM: 1, Risk.HIGH: 2, Risk.FORBIDDEN: 3}
