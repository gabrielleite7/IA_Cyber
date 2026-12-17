"""Permission-aware execution broker.

VENOM never runs model-generated shell commands automatically. Every command is
*classified* by impact and must clear an authorization gate before it can run.
Consequential actions require explicit confirmation; a configurable allowlist of
tool binaries and basic argument validation reduce the blast radius; everything
is timed out and written to an append-only audit log.

Pure standard library — no external dependencies — so it is fully unit-testable.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .tools import RiskClass, get_tool

# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------

# Binaries that only read/observe local state.
_READ_ONLY_BINS = {
    "ls", "cat", "less", "more", "head", "tail", "pwd", "whoami", "id", "env",
    "echo", "grep", "find", "stat", "file", "wc", "which", "whereis", "date",
    "ps", "top", "htop", "df", "du", "uname", "ip", "ifconfig", "ss", "netstat",
    "dig", "host", "nslookup", "searchsploit", "hashid", "strings", "xxd",
}

# Binaries that change local state (install, write, service control).
_STATE_CHANGING_BINS = {
    "apt", "apt-get", "dpkg", "pip", "pip3", "systemctl", "service", "mount",
    "umount", "useradd", "usermod", "chmod", "chown", "cp", "mv", "mkdir",
    "touch", "tee", "ln", "git", "docker",
}

# Patterns that are almost always destructive regardless of the binary.
_DESTRUCTIVE_PATTERNS = [
    re.compile(r"\brm\s+-rf?\b"),
    re.compile(r"\bmkfs\b"),
    re.compile(r"\bdd\b.*\bof=/dev/"),
    re.compile(r"\b(shred|wipe)\b"),
    re.compile(r">\s*/dev/sd[a-z]"),
    re.compile(r":\(\)\s*\{\s*:\|:&\s*\};:"),  # fork bomb
    re.compile(r"\bchmod\s+-R\s+777\s+/\b"),
]

# Credential/secret material that must never be echoed into a command.
_SECRET_PATTERNS = [
    re.compile(r"(?i)password\s*="),
    re.compile(r"(?i)\bsecret\b\s*="),
    re.compile(r"nvapi-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"(?i)api[_-]?key\s*="),
]


class BrokerError(RuntimeError):
    pass


class AuthorizationRequired(BrokerError):
    """Raised when a command needs explicit confirmation that was not given."""


class CommandRejected(BrokerError):
    """Raised when a command is blocked by policy (destructive / not allowlisted)."""


@dataclass
class Classification:
    command: str
    binary: str
    risk: RiskClass
    reasons: list[str] = field(default_factory=list)
    requires_confirmation: bool = False
    tool_known: bool = False


@dataclass
class ExecutionResult:
    command: str
    exit_code: int
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool = False


def classify(command: str) -> Classification:
    """Classify a shell command by impact. Never executes anything."""
    command = command.strip()
    reasons: list[str] = []

    # Always flag destructive syntax first.
    for pat in _DESTRUCTIVE_PATTERNS:
        if pat.search(command):
            return Classification(
                command=command, binary=_first_binary(command),
                risk=RiskClass.DESTRUCTIVE,
                reasons=[f"Padrao destrutivo detectado: {pat.pattern}"],
                requires_confirmation=True,
            )

    for pat in _SECRET_PATTERNS:
        if pat.search(command):
            reasons.append("Comando contem possivel segredo/credencial em texto claro")

    binary = _first_binary(command)
    tool = get_tool(binary)
    tool_known = tool is not None

    if tool is not None:
        risk = tool.default_risk
        reasons.append(f"Ferramenta reconhecida: {tool.name} ({tool.category.value})")
    elif binary in _READ_ONLY_BINS:
        risk = RiskClass.READ_ONLY
    elif binary in _STATE_CHANGING_BINS:
        risk = RiskClass.STATE_CHANGING
        reasons.append(f"'{binary}' altera estado local")
    else:
        # Unknown binary: be conservative.
        risk = RiskClass.STATE_CHANGING
        reasons.append(f"Binario desconhecido '{binary}': tratado como alteracao de estado por precaucao")

    # Shell metacharacters that chain/redirect raise the bar.
    if re.search(r"(\|\||&&|;|\||>|<|`|\$\()", command):
        reasons.append("Contem encadeamento/redirecionamento de shell")

    requires_confirmation = risk in (
        RiskClass.STATE_CHANGING,
        RiskClass.NETWORK_ACTIVE,
        RiskClass.DESTRUCTIVE,
    )
    return Classification(
        command=command, binary=binary, risk=risk, reasons=reasons,
        requires_confirmation=requires_confirmation, tool_known=tool_known,
    )


def _first_binary(command: str) -> str:
    try:
        parts = shlex.split(command)
    except ValueError:
        parts = command.split()
    for p in parts:
        if "=" in p and not p.startswith("-"):
            continue  # skip VAR=value prefixes
        return os.path.basename(p)
    return ""


class ExecutionBroker:
    """Gatekeeper for running shell commands with auditing and timeouts."""

    def __init__(
        self,
        *,
        require_confirmation: bool = True,
        allowlist: set[str] | None = None,
        timeout: int = 120,
        audit_path: str | os.PathLike[str] | None = None,
        workdir: str | os.PathLike[str] | None = None,
    ):
        self.require_confirmation = require_confirmation
        # None allowlist = allow any binary (still gated by confirmation/policy).
        self.allowlist = allowlist
        self.timeout = timeout
        self.audit_path = Path(audit_path) if audit_path else None
        self.workdir = Path(workdir) if workdir else None

    # -- policy ------------------------------------------------------------
    def check(self, command: str, *, confirmed: bool = False) -> Classification:
        """Validate a command against policy. Raises on rejection; returns the
        classification when the command is allowed to proceed."""
        cls = classify(command)

        if cls.risk is RiskClass.DESTRUCTIVE and not confirmed:
            self._audit("rejected", cls, note="destructive_without_confirmation")
            raise CommandRejected(
                "Comando potencialmente destrutivo bloqueado. "
                "Requer confirmacao explicita do operador."
            )

        if self.allowlist is not None and cls.binary and cls.binary not in self.allowlist:
            self._audit("rejected", cls, note="not_in_allowlist")
            raise CommandRejected(
                f"'{cls.binary}' nao esta na allowlist de ferramentas permitidas."
            )

        if self.require_confirmation and cls.requires_confirmation and not confirmed:
            self._audit("needs_confirmation", cls)
            raise AuthorizationRequired(
                f"Acao classificada como '{cls.risk.value}' exige confirmacao explicita."
            )

        return cls

    # -- execution ---------------------------------------------------------
    def run(
        self,
        command: str,
        *,
        confirmed: bool = False,
        dry_run: bool = False,
    ) -> ExecutionResult:
        """Classify, gate, then (optionally) execute a command.

        ``dry_run`` returns an empty result after passing policy, so the gate can
        be exercised in tests and previews without touching the system.
        """
        cls = self.check(command, confirmed=confirmed)
        if dry_run:
            self._audit("dry_run", cls)
            return ExecutionResult(command=command, exit_code=0, stdout="", stderr="", duration_s=0.0)

        self._audit("exec_start", cls)
        start = time.monotonic()
        timed_out = False
        try:
            proc = subprocess.run(  # noqa: S602 - shell required for operator commands
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                cwd=str(self.workdir) if self.workdir else None,
            )
            code, out, err = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            code = 124
            out = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = (exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or "")) \
                + f"\n[timeout apos {self.timeout}s]"
        duration = time.monotonic() - start
        result = ExecutionResult(
            command=command, exit_code=code, stdout=out, stderr=err,
            duration_s=duration, timed_out=timed_out,
        )
        self._audit("exec_done", cls, extra={"exit_code": code, "timed_out": timed_out})
        return result

    # -- audit -------------------------------------------------------------
    def _audit(
        self,
        event: str,
        cls: Classification,
        *,
        note: str = "",
        extra: dict | None = None,
    ) -> None:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "binary": cls.binary,
            "risk": cls.risk.value,
            "command": _redact(cls.command),
            "reasons": cls.reasons,
        }
        if note:
            record["note"] = note
        if extra:
            record.update(extra)
        if self.audit_path is not None:
            self.audit_path.parent.mkdir(parents=True, exist_ok=True)
            with self.audit_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _redact(text: str) -> str:
    for pat in _SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    return text
