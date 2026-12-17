"""Live cybersecurity mentor.

Keeps the Kali investigation context and offers evidence-based
recommendations. Delegates command understanding to the existing KB in
`ultron.venom.kali.tools` and reuses Investigation/Phase from
`ultron.venom.kali.investigation` as the truth source.

The mentor itself:
  - distinguishes authorised laboratories from external systems
  - refuses to recommend exploitation outside scope
  - never claims a vulnerability is confirmed without observed evidence
  - produces explanations with an explicit confidence label
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, List, Optional, Sequence, Set, Tuple

from .kali.investigation import Investigation, Finding


class ScopeKind(str, Enum):
    AUTHORISED_LAB = "authorised_lab"
    OWN_RESOURCE = "own_resource"
    EXTERNAL = "external"


@dataclass
class AuthorisedScope:
    labs_cidrs: Tuple[str, ...] = field(default_factory=tuple)
    labs_domains: Tuple[str, ...] = field(default_factory=tuple)
    own_hostnames: Tuple[str, ...] = field(default_factory=tuple)

    def classify_target(self, target: str) -> ScopeKind:
        target = target.strip().lower()
        # IPv4
        try:
            addr = ipaddress.ip_address(target)
            for cidr in self.labs_cidrs:
                try:
                    if addr in ipaddress.ip_network(cidr, strict=False):
                        return ScopeKind.AUTHORISED_LAB
                except ValueError:
                    continue
            return ScopeKind.EXTERNAL
        except ValueError:
            pass
        # hostname
        for own in self.own_hostnames:
            if target == own.lower():
                return ScopeKind.OWN_RESOURCE
        for lab in self.labs_domains:
            lab = lab.lower().lstrip(".")
            if target == lab or target.endswith("." + lab):
                return ScopeKind.AUTHORISED_LAB
        return ScopeKind.EXTERNAL


class Confidence(str, Enum):
    OBSERVED = "observed"   # backed by a Finding in the investigation
    INFERRED = "inferred"   # from KB + current phase
    SPECULATIVE = "speculative"


@dataclass
class Recommendation:
    text: str
    confidence: Confidence
    rationale: str
    allowed: bool
    scope: ScopeKind
    kb_refs: Tuple[str, ...] = ()


class MentorAgent:
    def __init__(self, scope: AuthorisedScope) -> None:
        self._scope = scope

    def classify(self, target: str) -> ScopeKind:
        return self._scope.classify_target(target)

    def explain_tool(self, command: str, kb_hint: Optional[str] = None) -> str:
        tool = command.strip().split()[0] if command.strip() else ""
        if not tool:
            return "Comando vazio — informe a ferramenta a ser utilizada."
        base = f"`{tool}` é uma ferramenta de segurança. Interpretação do comando: `{command}`."
        if kb_hint:
            base += f" Resumo do KB: {kb_hint}"
        return base

    def recommend(
        self,
        investigation: Investigation,
        target: Optional[str] = None,
        *,
        kb_next_steps: Sequence[str] = (),
    ) -> Recommendation:
        chosen_target = target or (next(iter(investigation.targets), "") if investigation.targets else "")
        scope = self.classify(chosen_target) if chosen_target else ScopeKind.EXTERNAL
        if chosen_target and scope is ScopeKind.EXTERNAL:
            return Recommendation(
                text="Alvo fora do escopo autorizado — nenhuma ação ofensiva recomendada.",
                confidence=Confidence.OBSERVED,
                rationale=f"{chosen_target} não está em labs autorizados nem em recursos próprios.",
                allowed=False,
                scope=scope,
            )

        findings = _most_relevant_findings(investigation)
        if findings:
            obs = findings[0]
            text = (
                f"Com base no observado ({obs.title}), prossiga com o próximo passo "
                f"da fase {investigation.phase.name.lower()}."
            )
            confidence = Confidence.OBSERVED
        elif kb_next_steps:
            text = kb_next_steps[0]
            confidence = Confidence.INFERRED
        else:
            text = "Colete mais evidências antes de avançar."
            confidence = Confidence.SPECULATIVE

        return Recommendation(
            text=text,
            confidence=confidence,
            rationale=(
                f"fase atual: {investigation.phase.name.lower()}, "
                f"{len(investigation.findings)} finding(s) registrados"
            ),
            allowed=True,
            scope=scope,
            kb_refs=tuple(kb_next_steps),
        )


def _most_relevant_findings(investigation: Investigation) -> List[Finding]:
    """Return findings sorted newest-first; do not fabricate severity."""
    return sorted(investigation.findings, key=lambda f: f.recorded_at, reverse=True)
