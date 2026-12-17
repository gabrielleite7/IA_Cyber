"""Professional Markdown report generation (pt-BR).

Produces a structured technical report that clearly separates *verified* findings
from *hypotheses* and classifies risk. Standard library only.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class Severity(str, Enum):
    CRITICA = "Critica"
    ALTA = "Alta"
    MEDIA = "Media"
    BAIXA = "Baixa"
    INFORMATIVA = "Informativa"


_SEV_ORDER = {
    Severity.CRITICA: 0, Severity.ALTA: 1, Severity.MEDIA: 2,
    Severity.BAIXA: 3, Severity.INFORMATIVA: 4,
}
_SEV_BADGE = {
    Severity.CRITICA: "🔴", Severity.ALTA: "🟠", Severity.MEDIA: "🟡",
    Severity.BAIXA: "🔵", Severity.INFORMATIVA: "⚪",
}


@dataclass
class Finding:
    title: str
    severity: Severity
    verified: bool                     # True = verificado; False = hipotese
    description: str = ""
    evidence: str = ""                 # saida de ferramenta, trecho de log, etc.
    technical_impact: str = ""
    remediation: str = ""
    references: list[str] = field(default_factory=list)
    reproduction: list[str] = field(default_factory=list)  # passos (lab autorizado)


@dataclass
class Report:
    title: str
    scope: str
    methodology: str = (
        "Reconhecimento -> Enumeracao -> Avaliacao de vulnerabilidades -> "
        "Exploracao (autorizada) -> Pos-exploracao -> Relatorio."
    )
    tools: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    author: str = "VENOM AI"
    date: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%d"))

    # -- helpers -----------------------------------------------------------
    def add_finding(self, finding: Finding) -> None:
        self.findings.append(finding)

    def _sorted_findings(self) -> list[Finding]:
        return sorted(self.findings, key=lambda f: (_SEV_ORDER[f.severity], not f.verified))

    def _summary_counts(self) -> dict[Severity, int]:
        counts = {s: 0 for s in Severity}
        for f in self.findings:
            counts[f.severity] += 1
        return counts

    def executive_summary(self) -> str:
        verified = sum(1 for f in self.findings if f.verified)
        hyp = len(self.findings) - verified
        counts = self._summary_counts()
        dist = ", ".join(
            f"{counts[s]} {s.value.lower()}" for s in Severity if counts[s]
        ) or "nenhum achado"
        return (
            f"Foram registrados {len(self.findings)} achados ({verified} verificados, "
            f"{hyp} hipoteses). Distribuicao por severidade: {dist}."
        )

    # -- rendering ---------------------------------------------------------
    def to_markdown(self) -> str:
        lines: list[str] = []
        a = lines.append
        a(f"# {self.title}")
        a("")
        a(f"**Autor:** {self.author}  ")
        a(f"**Data:** {self.date}  ")
        a(f"**Escopo:** {self.scope}")
        a("")
        a("> AVISO: Relatorio destinado a teste autorizado. Achados marcados como "
          "*hipotese* nao foram confirmados e exigem validacao.")
        a("")
        a("## 1. Sumario executivo")
        a("")
        a(self.executive_summary())
        a("")
        a("## 2. Escopo")
        a("")
        a(self.scope)
        a("")
        a("## 3. Metodologia")
        a("")
        a(self.methodology)
        a("")
        a("## 4. Ferramentas")
        a("")
        if self.tools:
            for t in self.tools:
                a(f"- {t}")
        else:
            a("- (nao informado)")
        a("")
        a("## 5. Achados")
        a("")
        if not self.findings:
            a("Nenhum achado registrado.")
        else:
            a("| # | Severidade | Status | Titulo |")
            a("|---|------------|--------|--------|")
            for i, f in enumerate(self._sorted_findings(), 1):
                status = "Verificado" if f.verified else "Hipotese"
                a(f"| {i} | {_SEV_BADGE[f.severity]} {f.severity.value} | {status} | {f.title} |")
            a("")
            for i, f in enumerate(self._sorted_findings(), 1):
                a(self._render_finding(i, f))
        a("")
        a("## 6. Referencias")
        a("")
        refs = sorted({r for f in self.findings for r in f.references})
        if refs:
            for r in refs:
                a(f"- {r}")
        else:
            a("- (nenhuma)")
        a("")
        a("---")
        a("_Gerado por VENOM AI — separe sempre achados verificados de hipoteses._")
        return "\n".join(lines)

    def _render_finding(self, idx: int, f: Finding) -> str:
        status = "✅ Verificado" if f.verified else "⚠️ Hipotese (nao confirmado)"
        out: list[str] = []
        a = out.append
        a(f"### 5.{idx} {_SEV_BADGE[f.severity]} [{f.severity.value}] {f.title}")
        a("")
        a(f"**Status:** {status}")
        a("")
        if f.description:
            a(f"**Descricao:** {f.description}")
            a("")
        if f.evidence:
            a("**Evidencia:**")
            a("")
            a("```")
            a(f.evidence.rstrip())
            a("```")
            a("")
        if f.technical_impact:
            a(f"**Impacto tecnico:** {f.technical_impact}")
            a("")
        if f.reproduction:
            a("**Passos de reproducao (ambiente autorizado):**")
            a("")
            for n, step in enumerate(f.reproduction, 1):
                a(f"{n}. {step}")
            a("")
        if f.remediation:
            a(f"**Remediacao:** {f.remediation}")
            a("")
        if f.references:
            a("**Referencias:**")
            for r in f.references:
                a(f"- {r}")
            a("")
        return "\n".join(out)
