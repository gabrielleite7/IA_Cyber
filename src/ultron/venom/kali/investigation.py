"""Live investigation context for the VENOM terminal intelligence layer.

An :class:`Investigation` is the per-session state that spans multiple
terminal windows and multiple observed commands. It is intentionally light
(stdlib only) and lives next to the shell observer so the two can be wired
together without a heavy framework.

What it gives VENOM:

* an explicit **objective** and authorized **scope** (plain strings the UI
  shows back to the user — credentials and secrets stay out of here);
* the current **phase** of the engagement (recon \u2192 enumeration \u2192
  vuln-analysis \u2192 exploitation \u2192 post-exploitation \u2192 reporting;
  or defensive triage \u2192 containment \u2192 remediation \u2192 reporting);
* a running list of **tools used**, **findings** and a **timeline** of the
  commands the observer has seen succeed or fail;
* a deterministic **recommendation** of what to do next, based on evidence
  the observer actually captured rather than invented suggestions.

The recommendation engine here is intentionally *not* an LLM call: it is
derived from the observed tool's own ``next_steps`` catalogue (``kali.tools``)
plus a small, auditable set of phase-transition rules. The VCOS cognitive
layer can still enrich this output through the model.
"""

from __future__ import annotations

import re
import shlex
import time
from dataclasses import dataclass, field
from enum import Enum

from .observer import CommandState, ObservedCommand
from .tools import ToolInfo, get_tool


class Phase(str, Enum):
    """Phases of an authorized security engagement."""

    # Offensive flow.
    RECON = "recon"
    ENUMERATION = "enumeration"
    VULN_ANALYSIS = "vuln_analysis"
    EXPLOITATION = "exploitation"
    POST_EXPLOITATION = "post_exploitation"
    # Defensive flow.
    TRIAGE = "triage"
    CONTAINMENT = "containment"
    REMEDIATION = "remediation"
    # Shared.
    REPORTING = "reporting"


# Which Category.value pushes the investigation into which phase.
# Keep these aligned with ``kali.tools.Category`` values (pt-BR labels).
_CATEGORY_PHASE: dict[str, Phase] = {
    "reconhecimento": Phase.RECON,
    "varredura": Phase.ENUMERATION,
    "aplicacao_web": Phase.ENUMERATION,
    "senhas": Phase.EXPLOITATION,
    "exploracao": Phase.EXPLOITATION,
    "captura_de_rede": Phase.TRIAGE,
    "defesa_deteccao": Phase.TRIAGE,
    "engenharia_reversa": Phase.VULN_ANALYSIS,
}


@dataclass
class Finding:
    """A single piece of evidence recorded in the investigation."""

    title: str
    severity: str = "Informativa"         # pt-BR label (Baixa/Media/Alta/Critica)
    verified: bool = False
    evidence: str = ""
    recorded_at: float = field(default_factory=time.time)


@dataclass
class TimelineEntry:
    """One observed command as it was closed out by the observer."""

    command: str
    tool_name: str
    state: str
    exit_code: int | None
    recorded_at: float


# ---------------------------------------------------------------------------
# Secret redaction (defensive, best-effort).
#
# The observer captures stdout / command lines verbatim; anything saved on the
# investigation must not leak credentials into UI logs or the Supabase
# "venom_commands" / "venom_findings" tables.
# ---------------------------------------------------------------------------
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Long-form credential flags: --password foo | --token foo | --api-key foo
    (re.compile(r"(--?(?:password|passwd|pass|token|api[-_]?key|secret)\b[=\s])(\S+)", re.I),
     r"\1***"),
    # Short credential flags that MySQL/psql/hydra use: -p <secret>, -w <secret>.
    # Only redact when a value follows on the same line.
    (re.compile(r"(\s-[pPwW])(\s+)(\S+)"), r"\1\2***"),
    # KEY=secret style env assignments
    (re.compile(r"\b(PASSWORD|PASSWD|TOKEN|API[_-]?KEY|SECRET|AUTH)=([^\s]+)", re.I),
     r"\1=***"),
    # Authorization: Bearer <token>
    (re.compile(r"(Authorization:\s*Bearer\s+)\S+", re.I), r"\1***"),
    # Long bare hex / base64-ish blobs (>=32 chars).
    (re.compile(r"\b[A-Fa-f0-9]{32,}\b"), "***"),
    (re.compile(r"\b[A-Za-z0-9+/_-]{40,}={0,2}\b"), "***"),
)


def redact_secrets(text: str) -> str:
    """Scrub common credential shapes from a string. Best-effort, safe on empty."""
    if not text:
        return text
    out = text
    for pattern, replacement in _SECRET_PATTERNS:
        out = pattern.sub(replacement, out)
    return out


@dataclass
class Investigation:
    """Live investigation context, updated as the observer sees commands finish."""

    objective: str = ""
    scope: str = ""                 # autorized targets, free-form pt-BR
    operator: str = ""
    phase: Phase = Phase.RECON
    targets: set[str] = field(default_factory=set)
    tools_used: set[str] = field(default_factory=set)
    findings: list[Finding] = field(default_factory=list)
    timeline: list[TimelineEntry] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)

    # -- intake ------------------------------------------------------------
    def record_command(self, cmd: ObservedCommand) -> TimelineEntry | None:
        """Register a finished command (success *or* failure).

        Returns the timeline entry or ``None`` if the command hasn't reached a
        terminal state yet (still TYPING/SUBMITTED/RUNNING).
        """
        if cmd.state not in (CommandState.COMPLETED, CommandState.FAILED):
            return None

        tool = cmd.tool
        tool_name = tool.name if tool else _first_token(cmd.command) or "(desconhecido)"
        entry = TimelineEntry(
            command=redact_secrets(cmd.command),
            tool_name=tool_name,
            state=cmd.state.value,
            exit_code=cmd.exit_code,
            recorded_at=cmd.finished_at or time.time(),
        )
        self.timeline.append(entry)
        if tool:
            self.tools_used.add(tool.name)
            new_phase = _CATEGORY_PHASE.get(tool.category.value)
            if new_phase and _phase_rank(new_phase) > _phase_rank(self.phase):
                self.phase = new_phase
        for target in _extract_targets(cmd.command):
            self.targets.add(target)
        return entry

    def add_finding(self, finding: Finding) -> Finding:
        """Store a finding, scrubbing obvious credentials from its evidence."""
        finding.evidence = redact_secrets(finding.evidence)
        self.findings.append(finding)
        return finding

    # -- recommendation ----------------------------------------------------
    def recommend_next(self, limit: int = 3) -> list[str]:
        """Return deterministic next-step suggestions grounded in evidence.

        Priority order:

        1. If the last observed command is a known tool, its own ``next_steps``
           (from the KB) win — they are the ones that match the *exact*
           evidence just collected.
        2. Otherwise, fall back to phase-driven generic prompts so the user
           still has a direction even without a known tool.

        Suggestions are deduplicated while preserving order.
        """
        out: list[str] = []
        last_tool: ToolInfo | None = None
        for entry in reversed(self.timeline):
            last_tool = get_tool(entry.tool_name)
            if last_tool is not None:
                break
        if last_tool is not None:
            out.extend(last_tool.next_steps)
        out.extend(_PHASE_SUGGESTIONS.get(self.phase, ()))
        # Dedup, cap.
        seen: set[str] = set()
        unique: list[str] = []
        for s in out:
            if s and s not in seen:
                seen.add(s)
                unique.append(s)
            if len(unique) >= limit:
                break
        return unique

    # -- summary -----------------------------------------------------------
    def summary(self) -> dict[str, object]:
        """Return a UI-friendly snapshot; safe to log (secrets already redacted)."""
        return {
            "objective": self.objective,
            "scope": self.scope,
            "operator": self.operator,
            "phase": self.phase.value,
            "targets": sorted(self.targets),
            "tools_used": sorted(self.tools_used),
            "findings": [
                {
                    "title": f.title,
                    "severity": f.severity,
                    "verified": f.verified,
                    "evidence": f.evidence,
                }
                for f in self.findings
            ],
            "timeline": [
                {
                    "command": t.command,
                    "tool": t.tool_name,
                    "state": t.state,
                    "exit_code": t.exit_code,
                }
                for t in self.timeline
            ],
            "next_steps": self.recommend_next(),
            "open_questions": list(self.open_questions),
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
# Rough order used only to decide whether a newly observed tool should push
# the investigation forward (never backward).
_PHASE_ORDER: tuple[Phase, ...] = (
    Phase.RECON,
    Phase.TRIAGE,
    Phase.ENUMERATION,
    Phase.VULN_ANALYSIS,
    Phase.CONTAINMENT,
    Phase.EXPLOITATION,
    Phase.POST_EXPLOITATION,
    Phase.REMEDIATION,
    Phase.REPORTING,
)


def _phase_rank(phase: Phase) -> int:
    return _PHASE_ORDER.index(phase) if phase in _PHASE_ORDER else 0


_PHASE_SUGGESTIONS: dict[Phase, tuple[str, ...]] = {
    Phase.RECON: (
        "Mapear faixa/dominio com nmap -sn e dig/host para enumerar hosts ativos.",
        "Registrar o escopo autorizado antes de passar para enumeracao.",
    ),
    Phase.ENUMERATION: (
        "Enumerar servicos e versoes com nmap -sV -sC nos hosts encontrados.",
        "Enumerar diretorios/arquivos de aplicacoes web com gobuster/ffuf.",
    ),
    Phase.VULN_ANALYSIS: (
        "Cruzar os servicos/versoes observados com NVD e Exploit-DB.",
        "Validar manualmente qualquer finding antes de considera-lo confirmado.",
    ),
    Phase.EXPLOITATION: (
        "Testar exploits apenas em alvos autorizados e documentar impacto.",
        "Capturar evidencias (output, screenshot) para o relatorio.",
    ),
    Phase.POST_EXPLOITATION: (
        "Enumerar privilegios e caminhos de persistencia APENAS se autorizado.",
        "Encerrar sessoes abertas e registrar o estado final do alvo.",
    ),
    Phase.TRIAGE: (
        "Correlacionar os eventos observados com logs do host (journalctl / /var/log).",
        "Classificar severidade preliminar e definir contencao.",
    ),
    Phase.CONTAINMENT: (
        "Isolar o host/servico afetado da rede sem apagar evidencia.",
        "Preservar artefatos (memoria/disco) antes de qualquer remediacao.",
    ),
    Phase.REMEDIATION: (
        "Aplicar patches e endurecer configuracoes afetadas.",
        "Validar a remediacao com uma nova varredura.",
    ),
    Phase.REPORTING: (
        "Consolidar achados, evidencias e remediacoes no motor de relatorios.",
    ),
}


def _first_token(command: str) -> str:
    if not command:
        return ""
    try:
        parts = shlex.split(command)
    except ValueError:
        parts = command.split()
    for part in parts:
        if "=" in part and not part.startswith("-"):
            continue
        return part.rsplit("/", 1)[-1]
    return ""


# Very conservative target extractor: IPv4 addresses and bare hostnames that
# look like FQDNs. Anything else is left to the human to confirm.
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?\b")
_FQDN = re.compile(r"\b(?=[a-z0-9-]{1,63}\.)[a-z0-9-]+(?:\.[a-z0-9-]+)+\b", re.I)


def _extract_targets(command: str) -> list[str]:
    if not command:
        return []
    found: list[str] = []
    found.extend(_IPV4.findall(command))
    for match in _FQDN.findall(command):
        # Skip option-looking matches like "-sC" or "--help".
        if match.startswith("-"):
            continue
        found.append(match)
    return found


__all__ = [
    "Finding",
    "Investigation",
    "Phase",
    "TimelineEntry",
    "redact_secrets",
]
