from ultron.venom.agents import AgentRole, Orchestrator, route
from ultron.venom.kali.analysis import analyze
from ultron.venom.kali.observer import CommandState, ObservedCommand
from ultron.venom.reports import Finding, Report, Severity


# ---------------- analysis ----------------
def test_analyze_typed_is_not_executed():
    cmd = ObservedCommand(command="nmap -sV x", state=CommandState.TYPING)
    a = analyze(cmd)
    assert "ainda" in a.summary.lower() or "digitado" in a.summary.lower()


def test_analyze_completed_gives_next_steps():
    cmd = ObservedCommand(
        command="nmap -sV 10.0.0.5", state=CommandState.COMPLETED,
        exit_code=0, output="80/tcp open http",
    )
    a = analyze(cmd)
    assert "sucesso" in a.summary.lower()
    assert a.next_steps  # TEST 7: identifica proximos passos
    assert a.tool_explanation


def test_analyze_failure_diagnoses_root_cause():
    cmd = ObservedCommand(
        command="nmap -sS 10.0.0.5", state=CommandState.FAILED,
        exit_code=1, output="You requested a scan type which requires root",
    )
    a = analyze(cmd)
    assert a.error_diagnosis
    assert "root" in a.error_diagnosis.lower()


def test_analyze_command_not_found():
    cmd = ObservedCommand(
        command="gobuster dir -u x", state=CommandState.FAILED,
        exit_code=127, output="bash: gobuster: command not found",
    )
    a = analyze(cmd)
    assert "instal" in a.error_diagnosis.lower()


# ---------------- agents routing ----------------
def test_routing_blue_team():
    assert route("preciso analisar logs de incidente no SIEM") == AgentRole.BLUE_TEAM


def test_routing_network():
    assert route("o que a porta 443 e o DNS revelam sobre o alvo?") == AgentRole.NETWORK


def test_routing_pentest_default():
    assert route("como enumerar servicos web com gobuster?") == AgentRole.PENTEST_MENTOR


def test_routing_fallback_is_pentest():
    assert route("texto sem palavra-chave especifica") == AgentRole.PENTEST_MENTOR


def test_orchestrator_injects_persona_and_agent_prompt():
    captured = {}

    def fake_complete(system: str, user: str) -> str:
        captured["system"] = system
        captured["user"] = user
        return "resposta"

    orch = Orchestrator(complete=fake_complete, persona_prefix="VOCE E O VENOM.")
    reply = orch.handle("analise de logs e resposta a incidente")
    assert reply.role == AgentRole.BLUE_TEAM
    assert reply.agent_name == "Analista Blue Team"
    assert "VOCE E O VENOM." in captured["system"]
    assert "Blue Team" in captured["system"]
    assert reply.text == "resposta"


def test_orchestrator_force_role():
    orch = Orchestrator(complete=lambda s, u: "ok")
    reply = orch.handle("qualquer coisa", force=AgentRole.REPORT)
    assert reply.role == AgentRole.REPORT


# ---------------- reports ----------------
def test_report_markdown_structure_and_verified_vs_hypothesis():
    r = Report(title="Pentest Lab X", scope="10.0.0.0/24 (autorizado)", tools=["nmap", "gobuster"])
    r.add_finding(Finding(
        title="SMB sem patch (MS17-010)", severity=Severity.CRITICA, verified=True,
        description="Host vulneravel a EternalBlue.", evidence="nmap script smb-vuln-ms17-010: VULNERABLE",
        technical_impact="RCE remoto.", remediation="Aplicar patch MS17-010.",
        references=["https://learn.microsoft.com/security/ms17-010"],
        reproduction=["nmap --script smb-vuln-ms17-010 -p445 10.0.0.5"],
    ))
    r.add_finding(Finding(
        title="Possivel LFI em /download", severity=Severity.ALTA, verified=False,
        description="Parametro file aparenta incluir arquivos locais.",
    ))
    md = r.to_markdown()
    for section in ["# Pentest Lab X", "## 1. Sumario executivo", "## 2. Escopo",
                    "## 3. Metodologia", "## 4. Ferramentas", "## 5. Achados",
                    "## 6. Referencias"]:
        assert section in md
    assert "Verificado" in md and "Hipotese" in md
    assert "MS17-010" in md
    # sumario conta verificados vs hipoteses
    assert "1 verificados" in md and "1 hipoteses" in md


def test_report_sorts_by_severity():
    r = Report(title="t", scope="s")
    r.add_finding(Finding(title="baixa", severity=Severity.BAIXA, verified=True))
    r.add_finding(Finding(title="critica", severity=Severity.CRITICA, verified=True))
    md = r.to_markdown()
    assert md.index("critica") < md.index("baixa")
