#!/usr/bin/env python3
"""VENOM AI — demonstração end-to-end da camada de cibersegurança.

Roda **offline**: se não houver chave NVIDIA/NIM, usa um completion stub para
exercitar todo o fluxo (roteamento de agentes → broker de execução → análise
didática → relatório). Com a chave configurada, troque o stub por
``build_nemotron_completion()``.

Uso:
    PYTHONPATH=src python scripts/demo_venom.py
"""

from __future__ import annotations

import os
import sys

# Permite rodar direto do repo sem instalar o pacote.
_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from ultron.venom.agents.orchestrator import Orchestrator
from ultron.venom.agents.roles import route
from ultron.venom.kali.analysis import analyze
from ultron.venom.kali.broker import (
    AuthorizationRequired,
    CommandRejected,
    ExecutionBroker,
    classify,
)
from ultron.venom.kali.observer import CommandState, ObservedCommand
from ultron.venom.memory import load_memory
from ultron.venom.persona import load_persona
from ultron.venom.reports.engine import Finding, Report, Severity


def _rule(title: str) -> None:
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)


def _build_completion():
    """Nemotron real se houver chave; senão, stub offline."""
    try:
        from ultron.venom.integration import build_nemotron_completion

        fn = build_nemotron_completion()
        print("[engine] Nemotron (NIM) disponível — usando modelo real.")
        return fn
    except Exception as exc:  # noqa: BLE001
        print(f"[engine] Nemotron indisponível ({type(exc).__name__}); usando stub offline.")

        def stub(system: str, user: str) -> str:
            persona = "VENOM" if "VENOM" in system else "assistente"
            return (
                f"[{persona} • resposta simulada]\n"
                f"Pergunta: {user}\n"
                "Com a chave NVIDIA configurada, aqui viria a resposta do Nemotron."
            )

        return stub


def main() -> int:
    _rule("VENOM AI — Demo end-to-end")
    print("Persona carregada:", (load_persona()[:80] + "...") if load_persona() else "(fallback)")

    completion = _build_completion()
    orch = Orchestrator(complete=completion, persona_prefix=load_persona())
    mem = load_memory()
    print(f"[memory] Supabase {'ATIVO' if mem.enabled else 'desativado (no-op)'}")
    session_id = mem.start_session(title="Demo VENOM", scope="lab autorizado") if mem.enabled else None

    # 1) Roteamento multi-agente -------------------------------------------
    _rule("1) Roteamento de agentes")
    for msg in [
        "Como faço um scan de portas no 10.0.0.5?",
        "Detectei tráfego suspeito nos logs, como investigo?",
        "Explique como escalar privilégio nesse Linux (lab autorizado).",
        "Gere um relatório do pentest.",
    ]:
        role = route(msg)
        print(f"  • {msg!r}\n      → agente: {role.value}")

    # 2) Chat através do orquestrador --------------------------------------
    _rule("2) Chat (orquestrador → agente → engine)")
    reply = orch.handle("Como enumero serviços web em um alvo autorizado?")
    print(f"  agente: {reply.agent_name} ({reply.role.value})")
    print("  resposta:\n   ", reply.text.replace("\n", "\n    "))

    # 3) Broker de execução -------------------------------------------------
    _rule("3) Broker de execução (nunca roda comando da IA sem confirmação)")
    broker = ExecutionBroker(require_confirmation=True)

    safe = "nmap -sV -p 80,443 scanme.nmap.org"
    cls = classify(safe)  # classificação não executa nada
    print(f"  classify {safe!r} → risco={cls.risk.value}, confirma?={cls.requires_confirmation}")

    print("  tentando rodar sem confirmação:")
    try:
        broker.run(safe, confirmed=False)
    except AuthorizationRequired as exc:
        print(f"    bloqueado (correto): {exc}")

    destructive = "rm -rf /"
    print(f"  check {destructive!r}:")
    try:
        broker.check(destructive)
    except CommandRejected as exc:
        print(f"    rejeitado (correto): {exc}")

    readonly = "whoami"
    res = broker.run(readonly, confirmed=False, dry_run=True)
    print(f"  dry-run {readonly!r} → exit={res.exit_code} (policy OK, nada executado)")

    # 4) Análise didática de um comando observado --------------------------
    _rule("4) Análise didática de saída de comando")
    observed = ObservedCommand(
        command="nmap -sV scanme.nmap.org",
        state=CommandState.COMPLETED,
        output="22/tcp open ssh OpenSSH 6.6\n80/tcp open http Apache 2.4",
        exit_code=0,
    )
    a = analyze(observed)
    print("  resumo:", a.summary)
    if a.output_reading:
        print("  leitura:", a.output_reading)
    if a.next_steps:
        print("  próximos passos:", "; ".join(a.next_steps))

    # 5) Relatório (verificado vs hipótese) --------------------------------
    _rule("5) Relatório")
    rpt = Report(title="Pentest — Demo", scope="lab autorizado (10.0.0.0/24)", tools=["nmap", "nikto"])
    rpt.add_finding(Finding(
        title="SSH exposto com versão antiga",
        severity=Severity.MEDIA,
        verified=True,
        description="OpenSSH 6.6 detectado na porta 22.",
        evidence="22/tcp open ssh OpenSSH 6.6",
        remediation="Atualizar o OpenSSH e restringir acesso por firewall.",
    ))
    rpt.add_finding(Finding(
        title="Possível painel administrativo exposto",
        severity=Severity.ALTA,
        verified=False,
        description="Hipótese a confirmar com enumeração adicional.",
    ))
    md = rpt.to_markdown()
    print(md[:600] + ("\n  ...[relatório completo omitido]" if len(md) > 600 else ""))

    if mem.enabled and session_id:
        mem.log_finding(
            session_id=session_id, title="SSH exposto", severity="Media",
            verified=True, description="OpenSSH 6.6",
        )
        print(f"\n[memory] gravado em Supabase (session {session_id}).")

    _rule("Demo concluída")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
