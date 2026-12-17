"""Contextual interpretation of observed commands (pt-BR output).

Turns an :class:`ObservedCommand` into an explanation a learner can use: what the
tool does, how to read the result, whether it failed and likely why, and what to
do next. Pure data/string logic — no model call required (the model layer can
enrich this, but VENOM degrades gracefully to these deterministic explanations).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .observer import CommandState, ObservedCommand

# Common shell exit codes -> pt-BR meaning.
_EXIT_HINTS: dict[int, str] = {
    0: "Sucesso.",
    1: "Erro generico (verifique a mensagem de erro).",
    2: "Uso incorreto do comando (argumentos/sintaxe).",
    126: "Permissao negada ou comando nao executavel.",
    127: "Comando nao encontrado (nao instalado ou fora do PATH).",
    124: "Tempo limite atingido (timeout).",
    130: "Interrompido pelo usuario (Ctrl+C).",
}

# Substrings frequentes em erros -> diagnostico/sugestao (pt-BR).
_ERROR_SIGNATURES: list[tuple[str, str]] = [
    ("command not found", "Ferramenta nao instalada. Instale via apt (ex.: sudo apt install <pacote>)."),
    ("permission denied", "Sem permissao. Tente com sudo ou ajuste as permissoes do arquivo/porta."),
    ("connection refused", "O servico nao esta aceitando conexoes nessa porta — confirme host/porta/estado."),
    ("no route to host", "Sem rota ate o alvo — verifique rede, VPN e se o host esta ativo."),
    ("could not resolve", "Falha de DNS — confirme o nome do host ou use o IP."),
    ("timed out", "Sem resposta no tempo esperado — firewall, filtro ou host inativo."),
    ("you requested a scan type which requires root", "nmap SYN/OS scan exige root. Use sudo ou troque para -sT."),
    ("failed to open device", "Interface de captura indisponivel — confira o nome (ip link) e permissao."),
]


@dataclass
class CommandAnalysis:
    summary: str                          # frase curta pt-BR do que aconteceu
    tool_explanation: str = ""            # o que a ferramenta faz
    output_reading: str = ""              # como ler a saida
    error_diagnosis: str = ""             # diagnostico quando falhou
    next_steps: list[str] = field(default_factory=list)


def analyze(cmd: ObservedCommand) -> CommandAnalysis:
    """Produce a learner-facing analysis of an observed command."""
    tool = cmd.tool

    # --- states before completion ---
    if cmd.state in (CommandState.PROMPT_SHOWN, CommandState.TYPING):
        return CommandAnalysis(
            summary="Aguardando: o comando ainda esta sendo digitado, nao foi executado."
        )
    if cmd.state == CommandState.SUBMITTED:
        base = f"Comando enviado: `{cmd.command}`."
        return CommandAnalysis(
            summary=base,
            tool_explanation=(tool.purpose if tool else ""),
        )
    if cmd.state == CommandState.RUNNING:
        return CommandAnalysis(
            summary=f"Em execucao: `{cmd.command}`…",
            tool_explanation=(tool.purpose if tool else ""),
        )

    # --- completed / failed ---
    ok = cmd.state == CommandState.COMPLETED
    exit_hint = _EXIT_HINTS.get(cmd.exit_code or 0, f"Codigo de saida {cmd.exit_code}.")
    summary = (
        f"`{cmd.command}` concluiu com sucesso (exit {cmd.exit_code})."
        if ok
        else f"`{cmd.command}` falhou (exit {cmd.exit_code}). {exit_hint}"
    )

    analysis = CommandAnalysis(summary=summary)
    if tool:
        analysis.tool_explanation = tool.purpose
        analysis.output_reading = tool.output_meaning
        analysis.next_steps = list(tool.next_steps)

    if not ok:
        analysis.error_diagnosis = _diagnose_error(cmd, exit_hint)
        # On failure, the first next step is always to fix the error.
        analysis.next_steps = ["Corrigir o erro acima antes de prosseguir", *analysis.next_steps]

    return analysis


def _diagnose_error(cmd: ObservedCommand, exit_hint: str) -> str:
    text = (cmd.output or "").lower()
    for sig, advice in _ERROR_SIGNATURES:
        if sig in text:
            return advice
    return exit_hint
