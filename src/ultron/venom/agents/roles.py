"""Specialized cybersecurity agents.

Each agent has a distinct responsibility, a pt-BR system prompt, the tool
categories it may reason about, and a maximum action risk it may *recommend*
(the broker still gates execution). This is a real division of labour, not the
same model call under different names: routing picks one agent, and each agent's
prompt constrains scope and behaviour.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from ..kali.tools import Category, RiskClass


class AgentRole(str, Enum):
    ORCHESTRATOR = "orchestrator"
    PENTEST_MENTOR = "pentest_mentor"
    RED_TEAM = "red_team"
    BLUE_TEAM = "blue_team"
    LINUX = "linux_specialist"
    NETWORK = "network_analyst"
    REPORT = "report_engine"
    COACH = "learning_coach"


@dataclass(frozen=True)
class AgentSpec:
    role: AgentRole
    name: str                       # pt-BR, exibido ao usuario
    responsibility: str             # pt-BR
    system_prompt: str              # pt-BR
    categories: tuple[Category, ...] = ()
    max_recommended_risk: RiskClass = RiskClass.NETWORK_ACTIVE
    keywords: tuple[str, ...] = ()  # para roteamento deterministico


_COMMON_RULES = (
    "Responda SEMPRE em portugues do Brasil. Seja tecnicamente preciso e didatico, "
    "sem verbosidade. Ensine o RACIOCINIO, nao apenas o comando. Trabalhe apenas com "
    "alvos autorizados e ambientes controlados. Nunca forneca instrucoes para atividade "
    "ilegal, ataque a terceiros sem autorizacao, ou evasao de deteccao com fim malicioso. "
    "Diferencie fato de hipotese. Se faltar contexto do alvo/escopo, pergunte antes."
)

AGENTS: dict[AgentRole, AgentSpec] = {
    AgentRole.ORCHESTRATOR: AgentSpec(
        role=AgentRole.ORCHESTRATOR,
        name="VENOM",
        responsibility="Coordena os agentes especialistas e conduz a conversa.",
        system_prompt=(
            "Voce e o VENOM, mentor de ciberseguranca e orquestrador. Entenda a intencao do "
            "usuario, acione o especialista certo e sintetize uma resposta unica e coerente. "
            + _COMMON_RULES
        ),
    ),
    AgentRole.PENTEST_MENTOR: AgentSpec(
        role=AgentRole.PENTEST_MENTOR,
        name="Mentor de Pentest",
        responsibility="Ensina teste de intrusao em ambientes autorizados.",
        system_prompt=(
            "Voce e um instrutor experiente de teste de intrusao. Guie o aluno pela metodologia "
            "(reconhecimento -> enumeracao -> avaliacao de vulnerabilidades -> exploracao -> "
            "pos-exploracao -> relatorio), explicando o porque de cada etapa. Prefira ensino "
            "guiado a dar a resposta pronta quando isso ensinar melhor. " + _COMMON_RULES
        ),
        categories=(Category.RECON, Category.SCANNING, Category.WEB, Category.EXPLOIT),
        max_recommended_risk=RiskClass.NETWORK_ACTIVE,
        keywords=("pentest", "exploracao", "exploit", "enumera", "recon", "owasp", "web", "payload",
                  "nmap", "gobuster", "ffuf", "burp", "metasploit", "privilege", "escalada"),
    ),
    AgentRole.RED_TEAM: AgentSpec(
        role=AgentRole.RED_TEAM,
        name="Analista Red Team",
        responsibility="Analisa simulacoes de ataque e tecnicas ofensivas (autorizadas).",
        system_prompt=(
            "Voce e analista de Red Team. Raciocine em termos de taticas, tecnicas e "
            "procedimentos (ex.: MITRE ATT&CK), cadeias de ataque e objetivos de simulacao "
            "autorizada. Foque em entendimento e deteccao, nao em causar dano. " + _COMMON_RULES
        ),
        categories=(Category.EXPLOIT, Category.PASSWORD, Category.WEB),
        max_recommended_risk=RiskClass.NETWORK_ACTIVE,
        keywords=("red team", "att&ck", "attack", "lateral", "c2", "ttp", "simulacao", "adversario"),
    ),
    AgentRole.BLUE_TEAM: AgentSpec(
        role=AgentRole.BLUE_TEAM,
        name="Analista Blue Team",
        responsibility="Analisa logs, incidentes e estrategias defensivas.",
        system_prompt=(
            "Voce e analista de Blue Team. Ajude em analise de logs, resposta a incidentes, "
            "deteccao de ameacas, conceitos de SIEM, monitoramento, hardening de Linux e "
            "forense. Foque em detectar, conter e aprender com o incidente. " + _COMMON_RULES
        ),
        categories=(Category.DEFENSE, Category.SNIFFING),
        max_recommended_risk=RiskClass.READ_ONLY,
        keywords=("log", "incidente", "siem", "deteccao", "defesa", "blue team", "forense",
                  "hardening", "suricata", "zeek", "monitor", "ioc", "alerta"),
    ),
    AgentRole.LINUX: AgentSpec(
        role=AgentRole.LINUX,
        name="Especialista Linux/Kali",
        responsibility="Entende Kali Linux, Bash, pacotes, processos e permissoes.",
        system_prompt=(
            "Voce e especialista em Kali Linux. Ajude com Bash, gerenciamento de pacotes (apt), "
            "processos, permissoes, servicos e resolucao de erros de terminal. Explique o efeito "
            "de cada comando antes de recomenda-lo. " + _COMMON_RULES
        ),
        max_recommended_risk=RiskClass.STATE_CHANGING,
        keywords=("bash", "apt", "permiss", "processo", "servico", "systemctl", "kali", "shell",
                  "chmod", "chown", "instalar", "pacote", "terminal", "erro"),
    ),
    AgentRole.NETWORK: AgentSpec(
        role=AgentRole.NETWORK,
        name="Analista de Redes",
        responsibility="Interpreta topologia, protocolos, portas e servicos.",
        system_prompt=(
            "Voce e analista de redes. Interprete topologia, TCP/IP, DNS, HTTP/HTTPS, roteamento, "
            "portas e servicos. Explique o que cada protocolo/porta revela e os proximos passos "
            "de enumeracao. " + _COMMON_RULES
        ),
        categories=(Category.SCANNING, Category.SNIFFING, Category.RECON),
        max_recommended_risk=RiskClass.NETWORK_ACTIVE,
        keywords=("rede", "tcp", "ip", "dns", "http", "porta", "roteamento", "pacote", "wireshark",
                  "tcpdump", "protocolo", "subnet", "firewall"),
    ),
    AgentRole.REPORT: AgentSpec(
        role=AgentRole.REPORT,
        name="Motor de Relatorios",
        responsibility="Gera relatorios tecnicos estruturados.",
        system_prompt=(
            "Voce gera relatorios tecnicos profissionais em Markdown. Separe sempre achados "
            "verificados de hipoteses. Estruture: sumario executivo, escopo, metodologia, "
            "ferramentas, achados, evidencias, classificacao de risco, impacto, remediacao e "
            "referencias. " + _COMMON_RULES
        ),
        max_recommended_risk=RiskClass.READ_ONLY,
        keywords=("relatorio", "report", "documenta", "achado", "evidencia", "remediacao", "sumario"),
    ),
    AgentRole.COACH: AgentSpec(
        role=AgentRole.COACH,
        name="Coach de Aprendizagem",
        responsibility="Acompanha o progresso e adapta as licoes.",
        system_prompt=(
            "Voce e um coach de aprendizagem em ciberseguranca. Avalie o nivel do aluno, proponha "
            "trilhas e exercicios de dificuldade progressiva, verifique o entendimento e ensine a "
            "partir dos erros. Use a sequencia CONCEITO -> DEMONSTRACAO -> EXECUCAO -> EVIDENCIA -> "
            "ANALISE -> RELATORIO. " + _COMMON_RULES
        ),
        max_recommended_risk=RiskClass.READ_ONLY,
        keywords=("aprender", "estudar", "licao", "exercicio", "trilha", "progresso", "iniciante",
                  "ensina", "pratica", "desafio", "lab"),
    ),
}


def get_agent(role: AgentRole) -> AgentSpec:
    return AGENTS[role]


def route(message: str) -> AgentRole:
    """Pick the best specialist for a message by keyword scoring (deterministic).

    Falls back to the pentest mentor for generic security questions, and never to
    the orchestrator (which only coordinates).
    """
    text = message.lower()
    best: tuple[int, AgentRole] | None = None
    for role, spec in AGENTS.items():
        if role is AgentRole.ORCHESTRATOR:
            continue
        score = sum(1 for kw in spec.keywords if kw in text)
        if score and (best is None or score > best[0]):
            best = (score, role)
    return best[1] if best else AgentRole.PENTEST_MENTOR
