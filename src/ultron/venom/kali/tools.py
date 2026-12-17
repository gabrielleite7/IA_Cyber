"""Knowledge base of security tools (pt-BR facing content).

Each entry describes a tool's *purpose*, typical *parameters*, what its *output*
means, its *limitations*, its *risk class*, and sensible *next steps*. VENOM uses
this to recognise commands in the terminal, explain them, and suggest what to do
next — teaching the reasoning, not just memorising flags.

The content is standard library data only (no external deps), so it is trivially
testable and usable offline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class RiskClass(str, Enum):
    """How consequential running a tool/command is (used by the broker)."""

    READ_ONLY = "read_only"          # observes, no side effects (e.g. `cat`, `nmap -sL`)
    LOW_IMPACT = "low_impact"        # local, reversible (e.g. `mkdir`, `nmap -sV` on lab)
    STATE_CHANGING = "state_changing"  # modifies local state (e.g. `apt install`)
    NETWORK_ACTIVE = "network_active"  # sends packets to a target (scans/attacks)
    DESTRUCTIVE = "destructive"      # may damage/erase/exploit (e.g. `hydra`, `msfconsole` exploit)


class Category(str, Enum):
    RECON = "reconhecimento"
    SCANNING = "varredura"
    WEB = "aplicacao_web"
    EXPLOIT = "exploracao"
    PASSWORD = "senhas"
    SNIFFING = "captura_de_rede"
    DEFENSE = "defesa_deteccao"
    REVERSING = "engenharia_reversa"


@dataclass(frozen=True)
class ToolInfo:
    name: str
    category: Category
    default_risk: RiskClass
    purpose: str                      # pt-BR: o que a ferramenta faz
    common_params: dict[str, str]     # flag -> explicacao (pt-BR)
    output_meaning: str               # pt-BR: como ler a saida
    limitations: str                  # pt-BR: limites e cuidados
    next_steps: list[str] = field(default_factory=list)  # pt-BR: proximos passos
    authorized_only: bool = True      # exige alvo autorizado


# ---------------------------------------------------------------------------
# Knowledge base
# ---------------------------------------------------------------------------
_TOOLS: dict[str, ToolInfo] = {
    "nmap": ToolInfo(
        name="nmap",
        category=Category.SCANNING,
        default_risk=RiskClass.NETWORK_ACTIVE,
        purpose=(
            "Mapeia hosts e portas na rede, identifica servicos e versoes, e pode "
            "rodar scripts (NSE) para deteccao e enumeracao."
        ),
        common_params={
            "-sS": "SYN scan (stealth) — rapido, nao completa o handshake TCP",
            "-sT": "TCP connect scan — completa o handshake (quando sem privilegio root)",
            "-sV": "Deteccao de versao dos servicos",
            "-O": "Deteccao de sistema operacional (fingerprinting)",
            "-p": "Especifica portas (ex.: -p 1-1000 ou -p-)",
            "-sC": "Scripts padrao do NSE",
            "-A": "Agressivo: -sV -O -sC + traceroute",
            "-Pn": "Pula descoberta de host (assume que esta ativo)",
            "-T4": "Timing mais rapido (0=lento/furtivo, 5=insano)",
            "-oN/-oX/-oG": "Salva saida em formato normal/XML/grepavel",
        },
        output_meaning=(
            "Cada porta aparece como open/closed/filtered. 'open' = servico aceitando "
            "conexoes; 'filtered' = firewall/filtro bloqueando a resposta. Com -sV, a "
            "coluna VERSION indica o software e a versao — ponto de partida para buscar CVEs."
        ),
        limitations=(
            "SYN scan (-sS) exige root. -T5 e barulhento e pode derrubar servicos fracos. "
            "Resultados 'filtered' nao significam ausencia de servico. Nunca escaneie alvos "
            "sem autorizacao explicita."
        ),
        next_steps=[
            "Em portas web (80/443/8080), seguir com gobuster/ffuf e nikto",
            "Em servicos com versao conhecida, pesquisar CVEs (searchsploit)",
            "Rodar -sC/--script para enumeracao especifica do servico",
        ],
    ),
    "gobuster": ToolInfo(
        name="gobuster",
        category=Category.WEB,
        default_risk=RiskClass.NETWORK_ACTIVE,
        purpose="Descoberta por forca-bruta de diretorios, arquivos, subdominios (DNS) e vhosts.",
        common_params={
            "dir": "Modo de enumeracao de diretorios/arquivos",
            "dns": "Modo de enumeracao de subdominios",
            "-u": "URL alvo",
            "-w": "Wordlist (ex.: /usr/share/wordlists/dirb/common.txt)",
            "-x": "Extensoes a testar (ex.: php,html,txt)",
            "-t": "Numero de threads",
            "-k": "Ignora erros de certificado TLS",
        },
        output_meaning=(
            "Cada linha e um caminho encontrado com o Status HTTP (200 ok, 301/302 "
            "redirecionamento, 401/403 restrito, 500 erro). 403 costuma indicar que o recurso "
            "existe mas e protegido."
        ),
        limitations=(
            "A qualidade depende da wordlist. Gera muito trafego e logs no alvo. Pode disparar "
            "WAF/rate-limit. Nao executa conteudo — so descobre caminhos."
        ),
        next_steps=[
            "Investigar manualmente caminhos 200/301/403 no navegador ou curl",
            "Fuzzar parametros com ffuf nos endpoints encontrados",
            "Rodar nikto para checagens de configuracao conhecidas",
        ],
    ),
    "ffuf": ToolInfo(
        name="ffuf",
        category=Category.WEB,
        default_risk=RiskClass.NETWORK_ACTIVE,
        purpose="Fuzzer web rapido para diretorios, parametros, valores e vhosts (marcador FUZZ).",
        common_params={
            "-u": "URL com o marcador FUZZ (ex.: http://alvo/FUZZ)",
            "-w": "Wordlist",
            "-mc": "Match por codigo HTTP (ex.: -mc 200,301)",
            "-fc": "Filtra por codigo HTTP (ex.: -fc 404)",
            "-fs": "Filtra por tamanho da resposta",
            "-H": "Cabecalho HTTP (ex.: para fuzzar vhosts/Host)",
        },
        output_meaning=(
            "Lista as entradas da wordlist que casaram com os criterios, com Status, Size, "
            "Words e Lines. Tamanhos anomalos frequentemente revelam respostas interessantes."
        ),
        limitations="Requer calibrar filtros (-fs/-fc) para reduzir falso-positivos. Barulhento.",
        next_steps=[
            "Refinar com -fs quando houver muitas respostas de mesmo tamanho",
            "Fuzzar parametros GET/POST em endpoints dinamicos",
        ],
    ),
    "nikto": ToolInfo(
        name="nikto",
        category=Category.WEB,
        default_risk=RiskClass.NETWORK_ACTIVE,
        purpose="Scanner de servidores web para configuracoes inseguras, arquivos e CVEs conhecidos.",
        common_params={
            "-h": "Host/URL alvo",
            "-p": "Porta",
            "-ssl": "Forca TLS",
            "-Tuning": "Ajusta categorias de teste",
        },
        output_meaning=(
            "Cada linha '+ ' e um achado: cabecalho ausente, arquivo exposto, versao vulneravel. "
            "Prioriza por severidade e confirme manualmente — Nikto gera falso-positivos."
        ),
        limitations="Muito barulhento; facilmente detectado. Checagens baseadas em assinaturas desatualizaveis.",
        next_steps=["Confirmar achados manualmente", "Correlacionar versoes com searchsploit/CVE"],
    ),
    "wireshark": ToolInfo(
        name="wireshark",
        category=Category.SNIFFING,
        default_risk=RiskClass.READ_ONLY,
        purpose="Analisador grafico de pacotes para inspecionar trafego de rede em profundidade.",
        common_params={
            "-i": "Interface de captura",
            "-f": "Filtro de captura (BPF)",
            "-Y": "Filtro de exibicao (display filter)",
        },
        output_meaning=(
            "Cada linha e um pacote: tempo, origem, destino, protocolo, info. Use 'Follow Stream' "
            "para reconstruir conversas TCP/HTTP. Filtros de exibicao (ex.: http, tcp.port==80) focam a analise."
        ),
        limitations="Captura exige privilegio. Trafego cifrado (TLS) so e legivel com as chaves. Alto volume satura a tela.",
        next_steps=["Aplicar filtros de exibicao", "Seguir streams suspeitos", "Exportar objetos HTTP"],
    ),
    "tcpdump": ToolInfo(
        name="tcpdump",
        category=Category.SNIFFING,
        default_risk=RiskClass.READ_ONLY,
        purpose="Captura de pacotes em linha de comando, util em servidores e para automacao.",
        common_params={
            "-i": "Interface (ex.: eth0, any)",
            "-w": "Grava em arquivo .pcap",
            "-r": "Le de um arquivo .pcap",
            "-n": "Nao resolve nomes (mais rapido)",
            "port/host": "Expressao BPF (ex.: 'tcp port 443 and host 10.0.0.5')",
        },
        output_meaning="Cada linha resume um pacote. Grave com -w e analise depois no Wireshark para detalhe.",
        limitations="Sem decodificacao profunda como o Wireshark. Exige privilegio de captura.",
        next_steps=["Abrir o .pcap no Wireshark", "Filtrar por host/porta de interesse"],
    ),
    "metasploit": ToolInfo(
        name="metasploit",
        category=Category.EXPLOIT,
        default_risk=RiskClass.DESTRUCTIVE,
        purpose="Framework de exploracao: modulos de exploit, payloads, post-exploitation e auxiliares.",
        common_params={
            "msfconsole": "Inicia o console interativo",
            "search": "Procura modulos (ex.: search type:exploit smb)",
            "use": "Seleciona um modulo",
            "set RHOSTS/LHOST": "Define alvo/listener",
            "exploit/run": "Executa o modulo",
        },
        output_meaning=(
            "'[+]' sucesso, '[*]' informativo, '[-]' falha. Uma sessao aberta (Meterpreter/shell) "
            "indica exploracao bem-sucedida."
        ),
        limitations=(
            "Exploits podem travar servicos. Use SOMENTE em alvos autorizados/laboratorio. "
            "Payloads reais sao detectados por EDR/AV."
        ),
        next_steps=[
            "Em sessao aberta: enumerar privilegios e coletar evidencia",
            "Documentar o modulo/CVE usado para o relatorio",
        ],
    ),
    "hydra": ToolInfo(
        name="hydra",
        category=Category.PASSWORD,
        default_risk=RiskClass.DESTRUCTIVE,
        purpose="Forca-bruta/spraying de credenciais em servicos de rede (SSH, FTP, HTTP, etc.).",
        common_params={
            "-l/-L": "Usuario unico / lista de usuarios",
            "-p/-P": "Senha unica / lista de senhas",
            "-s": "Porta",
            "service://host": "Alvo e protocolo (ex.: ssh://10.0.0.5)",
            "-t": "Tarefas paralelas",
        },
        output_meaning="Linhas '[porta][servico] host: ... login: ... password: ...' indicam credencial valida.",
        limitations=(
            "Pode bloquear contas e disparar alarmes. Muito barulhento. Taxa alta derruba servicos. "
            "SOMENTE com autorizacao explicita."
        ),
        next_steps=["Validar o acesso obtido manualmente", "Evitar lockout: reduzir -t e usar listas focadas"],
    ),
    "john": ToolInfo(
        name="john",
        category=Category.PASSWORD,
        default_risk=RiskClass.LOW_IMPACT,
        purpose="John the Ripper: quebra de hashes de senha offline.",
        common_params={
            "--wordlist": "Ataque por dicionario",
            "--format": "Formato do hash (ex.: --format=sha512crypt)",
            "--rules": "Aplica regras de mutacao",
            "--show": "Mostra senhas ja quebradas",
        },
        output_meaning="Senhas quebradas aparecem ao lado do usuario; use --show para rever o pot.",
        limitations="Offline (nao toca o alvo). Depende da forca da wordlist/regras e do custo do hash.",
        next_steps=["Usar hashcat com GPU para hashes caros", "Identificar o formato antes (hashid)"],
        authorized_only=False,
    ),
    "hashcat": ToolInfo(
        name="hashcat",
        category=Category.PASSWORD,
        default_risk=RiskClass.LOW_IMPACT,
        purpose="Quebra de hashes acelerada por GPU, com muitos modos de ataque.",
        common_params={
            "-m": "Modo/tipo de hash (ex.: -m 1000 NTLM, -m 22000 WPA)",
            "-a": "Modo de ataque (0=dicionario, 3=mascara)",
            "-w": "Workload (1..4)",
            "--show": "Mostra hashes ja quebrados",
        },
        output_meaning="Status mostra Recovered X/Y; hashes quebrados saem como hash:senha.",
        limitations="Offline. Exige GPU para desempenho. Mascaras mal dimensionadas levam tempo inviavel.",
        next_steps=["Começar por dicionario+regras antes de mascara", "Estimar tempo com --keyspace"],
        authorized_only=False,
    ),
    "burpsuite": ToolInfo(
        name="burpsuite",
        category=Category.WEB,
        default_risk=RiskClass.NETWORK_ACTIVE,
        purpose="Proxy de interceptacao para testar aplicacoes web (Repeater, Intruder, Scanner).",
        common_params={
            "Proxy": "Intercepta e edita requisicoes (configure o navegador no 8080)",
            "Repeater": "Reenvia e modifica requisicoes manualmente",
            "Intruder": "Automatiza payloads em posicoes marcadas",
        },
        output_meaning="O historico mostra requisicoes/respostas; diferencas de status/tamanho revelam comportamento.",
        limitations="Edicao de muitas requisicoes e manual. Intruder no CE e limitado (throttle).",
        next_steps=["Mapear a superficie no sitemap", "Testar OWASP Top 10 por endpoint"],
    ),
    "suricata": ToolInfo(
        name="suricata",
        category=Category.DEFENSE,
        default_risk=RiskClass.READ_ONLY,
        purpose="IDS/IPS baseado em assinaturas e analise de protocolo (defensivo).",
        common_params={
            "-i": "Interface a monitorar",
            "-r": "Analisa um .pcap",
            "-S": "Arquivo de regras",
            "-c": "Arquivo de configuracao",
        },
        output_meaning="Alertas em eve.json/fast.log com assinatura, severidade e fluxo envolvido.",
        limitations="Deteccao por assinatura nao cobre zero-days. Requer regras atualizadas e tuning.",
        next_steps=["Correlacionar alertas no SIEM", "Ajustar regras para reduzir falso-positivo"],
        authorized_only=False,
    ),
    "zeek": ToolInfo(
        name="zeek",
        category=Category.DEFENSE,
        default_risk=RiskClass.READ_ONLY,
        purpose="Monitor de rede que gera logs ricos por protocolo (conn, dns, http, ssl) para analise.",
        common_params={
            "-i": "Interface",
            "-r": "Le um .pcap",
            "local": "Carrega scripts/policies locais",
        },
        output_meaning="Gera logs (conn.log, dns.log, http.log...). conn.log resume cada fluxo; otimo para hunting.",
        limitations="Nao bloqueia (so observa). Curva de aprendizado da linguagem de scripts Zeek.",
        next_steps=["Analisar conn.log por volume/duracao", "Cruzar dns.log com indicadores (IoCs)"],
        authorized_only=False,
    ),
    "gdb": ToolInfo(
        name="gdb",
        category=Category.REVERSING,
        default_risk=RiskClass.LOW_IMPACT,
        purpose="Depurador para analise dinamica de binarios (breakpoints, registradores, memoria).",
        common_params={
            "break": "Define breakpoint (ex.: break main)",
            "run": "Executa o programa",
            "info registers": "Mostra registradores",
            "x/": "Examina memoria (ex.: x/20x $rsp)",
        },
        output_meaning="Mostra estado do processo: registradores, pilha, instrucoes. Use com pwndbg/gef para conforto.",
        limitations="Analise dinamica so cobre caminhos executados. Binarios com anti-debug exigem cuidado.",
        next_steps=["Combinar com analise estatica (Ghidra)", "Mapear o fluxo ate a vulnerabilidade"],
        authorized_only=False,
    ),
    "ghidra": ToolInfo(
        name="ghidra",
        category=Category.REVERSING,
        default_risk=RiskClass.READ_ONLY,
        purpose="Suite de engenharia reversa (NSA) com descompilador para analise estatica de binarios.",
        common_params={
            "CodeBrowser": "Navega disassembly + decompile",
            "Decompile": "Pseudo-C do codigo analisado",
            "Symbol Tree": "Funcoes, imports e strings",
        },
        output_meaning="O painel Decompiler mostra pseudo-C; renomeie variaveis/funcoes para entender a logica.",
        limitations="Descompilacao e aproximada. Binarios ofuscados/strip dificultam. Pesado em RAM.",
        next_steps=["Confirmar hipoteses no gdb (dinamico)", "Localizar funcoes de validacao/criptografia"],
        authorized_only=False,
    ),
}

# Aliases comuns (nomes de binarios reais no Kali -> chave do KB)
_ALIASES: dict[str, str] = {
    "msfconsole": "metasploit",
    "msfvenom": "metasploit",
    "burp": "burpsuite",
    "john-the-ripper": "john",
    "tshark": "wireshark",
}


def get_tool(name: str) -> ToolInfo | None:
    """Return KB entry for a tool binary name (handles common aliases)."""
    key = name.strip().lower()
    key = _ALIASES.get(key, key)
    return _TOOLS.get(key)


def all_tools() -> list[ToolInfo]:
    return list(_TOOLS.values())


def known_binaries() -> set[str]:
    """Every recognised binary name, including aliases."""
    return set(_TOOLS.keys()) | set(_ALIASES.keys())
