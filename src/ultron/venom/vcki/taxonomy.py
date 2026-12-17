"""Cybersecurity taxonomy — topics, their relations, and canonical mappings.

The taxonomy is the backbone of VCKI. Every knowledge item must be classified
into one or more topics so retrieval, cross-linking, and the mentor agent can
reason about what a user is doing. The default taxonomy below is hand-curated
from MITRE ATT&CK pillars, OWASP, NIST SP 800 series, CWE categories, and
operational Kali workflows. It is NOT exhaustive — callers may extend it with
`Taxonomy.add_topic()` without touching stored data.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, FrozenSet, Iterable, List, Optional, Set, Tuple


class Domain(str, Enum):
    NETWORK = "network"
    SYSTEM = "system"
    APPLICATION = "application"
    IDENTITY = "identity"
    CLOUD = "cloud"
    PEOPLE = "people"
    DATA = "data"
    ADVERSARY = "adversary"
    DEFENSE = "defense"
    RESEARCH = "research"
    AUTOMATION = "automation"


class Relation(str, Enum):
    PARENT = "parent"            # topic -> broader topic
    RELATED = "related"          # sibling / cross-ref
    REQUIRES = "requires"        # prerequisite skill
    MITIGATES = "mitigates"      # defense topic mitigates an offensive one
    EXPLOITS = "exploits"        # offensive topic targets a weakness
    IMPLEMENTED_BY = "implemented_by"  # concept -> tool


@dataclass(frozen=True)
class Topic:
    slug: str                    # lowercase-with-dashes, globally unique
    title: str                   # pt-BR friendly, shown in UI
    domain: Domain
    description: str = ""
    aliases: FrozenSet[str] = field(default_factory=frozenset)


@dataclass
class TopicNode:
    topic: Topic
    edges: List[Tuple[Relation, str]] = field(default_factory=list)  # (relation, other-slug)


class Taxonomy:
    """In-memory topic graph. Mutable; thread-unsafe (callers serialize)."""

    def __init__(self) -> None:
        self._nodes: Dict[str, TopicNode] = {}
        self._alias_index: Dict[str, str] = {}

    def add_topic(self, topic: Topic) -> None:
        if topic.slug in self._nodes:
            raise ValueError(f"topic {topic.slug!r} already registered")
        self._nodes[topic.slug] = TopicNode(topic=topic)
        for alias in topic.aliases:
            self._alias_index[alias.lower()] = topic.slug

    def add_edge(self, source: str, relation: Relation, target: str) -> None:
        if source not in self._nodes:
            raise KeyError(f"unknown source {source!r}")
        if target not in self._nodes:
            raise KeyError(f"unknown target {target!r}")
        edge = (relation, target)
        if edge not in self._nodes[source].edges:
            self._nodes[source].edges.append(edge)

    def resolve(self, name_or_alias: str) -> Optional[Topic]:
        key = name_or_alias.strip().lower()
        if key in self._nodes:
            return self._nodes[key].topic
        slug = self._alias_index.get(key)
        if slug is None:
            return None
        return self._nodes[slug].topic

    def neighbours(self, slug: str, relation: Optional[Relation] = None) -> List[Topic]:
        if slug not in self._nodes:
            return []
        out: List[Topic] = []
        for rel, target in self._nodes[slug].edges:
            if relation is not None and rel is not relation:
                continue
            out.append(self._nodes[target].topic)
        return out

    def classify(self, text: str, max_results: int = 5) -> List[Topic]:
        """Lightweight bag-of-aliases classifier. Returns topics sorted by
        number of distinct alias or slug hits, descending."""
        lowered = text.lower()
        hits: Dict[str, int] = {}
        for alias, slug in self._alias_index.items():
            if len(alias) < 3:
                continue
            if alias in lowered:
                hits[slug] = hits.get(slug, 0) + 1
        for slug, node in self._nodes.items():
            token = slug.replace("-", " ")
            if len(token) >= 3 and token in lowered:
                hits[slug] = hits.get(slug, 0) + 1
            title = node.topic.title.lower()
            if title and title in lowered:
                hits[slug] = hits.get(slug, 0) + 1
        ranked = sorted(hits.items(), key=lambda kv: (-kv[1], kv[0]))
        return [self._nodes[slug].topic for slug, _ in ranked[:max_results]]

    def topics(self) -> List[Topic]:
        return [node.topic for node in self._nodes.values()]

    def __len__(self) -> int:
        return len(self._nodes)

    def __contains__(self, slug: str) -> bool:
        return slug in self._nodes


_DEFAULT_TOPICS: Tuple[Topic, ...] = (
    Topic("networking", "Redes de computadores", Domain.NETWORK,
          "TCP/IP, roteamento, switching, firewalls",
          frozenset({"rede", "redes", "tcp/ip", "network"})),
    Topic("dns", "DNS", Domain.NETWORK, "Resolução de nomes, exfiltração via DNS",
          frozenset({"dns", "resolução de nomes"})),
    Topic("dhcp", "DHCP", Domain.NETWORK, "Endereçamento dinâmico",
          frozenset({"dhcp"})),
    Topic("firewalls", "Firewalls", Domain.DEFENSE, "Netfilter, iptables, nftables, nftables",
          frozenset({"firewall", "iptables", "nftables"})),
    Topic("linux-internals", "Linux internals", Domain.SYSTEM,
          "Processos, namespaces, cgroups, systemd",
          frozenset({"linux", "kernel", "systemd", "cgroups"})),
    Topic("windows-internals", "Windows internals", Domain.SYSTEM,
          "Processos, tokens, registry, event log",
          frozenset({"windows", "registry", "winapi"})),
    Topic("kali", "Kali Linux", Domain.SYSTEM,
          "Distribuição ofensiva baseada em Debian",
          frozenset({"kali", "kali linux"})),
    Topic("pentest", "Pentest", Domain.ADVERSARY,
          "Teste de intrusão autorizado",
          frozenset({"pentest", "teste de intrusão", "pen test"})),
    Topic("vuln-assessment", "Vulnerability assessment", Domain.DEFENSE,
          "Varredura e priorização de vulnerabilidades",
          frozenset({"vulnerability assessment", "avaliação de vulnerabilidades"})),
    Topic("red-team", "Red Team", Domain.ADVERSARY,
          "Simulação adversarial de longo prazo",
          frozenset({"red team", "adversary simulation"})),
    Topic("blue-team", "Blue Team", Domain.DEFENSE,
          "Engenharia defensiva, detecção, resposta",
          frozenset({"blue team"})),
    Topic("soc", "Security Operations Center", Domain.DEFENSE,
          "Operações de monitoramento e resposta",
          frozenset({"soc", "security operations"})),
    Topic("siem", "SIEM", Domain.DEFENSE, "Correlação de eventos de segurança",
          frozenset({"siem", "splunk", "elastic siem", "wazuh"})),
    Topic("edr", "EDR", Domain.DEFENSE, "Endpoint detection and response",
          frozenset({"edr", "endpoint detection"})),
    Topic("xdr", "XDR", Domain.DEFENSE, "Extended detection and response",
          frozenset({"xdr"})),
    Topic("threat-intel", "Threat intelligence", Domain.DEFENSE,
          "IOCs, TTPs, feeds, relatórios",
          frozenset({"threat intel", "cti", "inteligência de ameaças"})),
    Topic("osint", "OSINT", Domain.RESEARCH, "Open source intelligence",
          frozenset({"osint", "open source intelligence"})),
    Topic("web-security", "Segurança web", Domain.APPLICATION,
          "Vulnerabilidades em aplicações web",
          frozenset({"web", "owasp top 10", "aplicação web"})),
    Topic("api-security", "Segurança de APIs", Domain.APPLICATION,
          "REST, GraphQL, OWASP API Top 10",
          frozenset({"api", "graphql", "rest api"})),
    Topic("owasp", "OWASP", Domain.APPLICATION, "Projetos e guias OWASP",
          frozenset({"owasp"})),
    Topic("active-directory", "Active Directory", Domain.IDENTITY,
          "Kerberos, NTLM, LDAP, AD CS",
          frozenset({"active directory", "ad", "kerberos", "ntlm"})),
    Topic("cloud-security", "Segurança em nuvem", Domain.CLOUD,
          "AWS, Azure, GCP, IAM, misconfig",
          frozenset({"cloud", "aws", "azure", "gcp"})),
    Topic("k8s-security", "Kubernetes security", Domain.CLOUD,
          "Container e Kubernetes",
          frozenset({"kubernetes", "k8s", "container"})),
    Topic("devsecops", "DevSecOps", Domain.AUTOMATION,
          "Segurança no ciclo de desenvolvimento",
          frozenset({"devsecops", "pipeline security"})),
    Topic("malware-analysis", "Análise de malware", Domain.RESEARCH,
          "Análise estática e dinâmica",
          frozenset({"malware", "análise de malware"})),
    Topic("forensics", "Forense digital", Domain.RESEARCH,
          "DFIR, chain of custody",
          frozenset({"forense", "dfir", "forensics"})),
    Topic("reverse-engineering", "Engenharia reversa", Domain.RESEARCH,
          "Ghidra, IDA, radare2",
          frozenset({"engenharia reversa", "reverse engineering", "ghidra", "radare"})),
    Topic("vuln-research", "Pesquisa de vulnerabilidades", Domain.RESEARCH,
          "Descoberta e análise de bugs",
          frozenset({"vulnerability research"})),
    Topic("exploit-dev", "Desenvolvimento de exploits", Domain.ADVERSARY,
          "Pesquisa controlada em laboratório",
          frozenset({"exploit development", "exploit dev"})),
    Topic("cryptography", "Criptografia", Domain.DATA,
          "Primitivas, protocolos, análise criptográfica",
          frozenset({"cripto", "criptografia", "crypto"})),
    Topic("iam", "IAM", Domain.IDENTITY,
          "Identity and access management",
          frozenset({"iam", "identity management"})),
    Topic("security-architecture", "Arquitetura de segurança", Domain.DEFENSE,
          "Zero trust, defense in depth",
          frozenset({"security architecture", "zero trust"})),
    Topic("incident-response", "Resposta a incidentes", Domain.DEFENSE,
          "NIST IR, playbooks",
          frozenset({"incident response", "resposta a incidentes"})),
    Topic("sec-automation", "Automação de segurança", Domain.AUTOMATION,
          "SOAR, scripting, pipelines",
          frozenset({"soar", "automação de segurança"})),
    Topic("python-sec", "Python para segurança", Domain.AUTOMATION,
          "scapy, requests, pwntools",
          frozenset({"python", "scapy", "pwntools"})),
    Topic("bash-sec", "Bash para segurança", Domain.AUTOMATION,
          "scripts de automação",
          frozenset({"bash", "shell"})),
    Topic("powershell-sec", "PowerShell para segurança", Domain.AUTOMATION,
          "automação Windows",
          frozenset({"powershell"})),
    Topic("academic", "Pesquisa acadêmica em segurança", Domain.RESEARCH,
          "Papers, conferências, CFP",
          frozenset({"academic", "papers", "usenix", "ieee s&p"})),
)


_DEFAULT_EDGES: Tuple[Tuple[str, Relation, str], ...] = (
    ("dns", Relation.PARENT, "networking"),
    ("dhcp", Relation.PARENT, "networking"),
    ("firewalls", Relation.RELATED, "networking"),
    ("kali", Relation.PARENT, "linux-internals"),
    ("pentest", Relation.REQUIRES, "networking"),
    ("pentest", Relation.REQUIRES, "linux-internals"),
    ("red-team", Relation.PARENT, "pentest"),
    ("red-team", Relation.EXPLOITS, "active-directory"),
    ("blue-team", Relation.MITIGATES, "red-team"),
    ("soc", Relation.PARENT, "blue-team"),
    ("siem", Relation.IMPLEMENTED_BY, "soc"),
    ("edr", Relation.PARENT, "blue-team"),
    ("xdr", Relation.PARENT, "blue-team"),
    ("threat-intel", Relation.RELATED, "soc"),
    ("osint", Relation.RELATED, "threat-intel"),
    ("web-security", Relation.PARENT, "pentest"),
    ("api-security", Relation.RELATED, "web-security"),
    ("owasp", Relation.RELATED, "web-security"),
    ("vuln-assessment", Relation.RELATED, "pentest"),
    ("vuln-research", Relation.RELATED, "exploit-dev"),
    ("exploit-dev", Relation.REQUIRES, "reverse-engineering"),
    ("malware-analysis", Relation.REQUIRES, "reverse-engineering"),
    ("forensics", Relation.RELATED, "incident-response"),
    ("incident-response", Relation.PARENT, "blue-team"),
    ("sec-automation", Relation.IMPLEMENTED_BY, "python-sec"),
    ("sec-automation", Relation.IMPLEMENTED_BY, "bash-sec"),
    ("sec-automation", Relation.IMPLEMENTED_BY, "powershell-sec"),
    ("k8s-security", Relation.PARENT, "cloud-security"),
    ("iam", Relation.RELATED, "active-directory"),
    ("security-architecture", Relation.MITIGATES, "red-team"),
    ("cryptography", Relation.RELATED, "data"),
)


def build_default_taxonomy() -> Taxonomy:
    tax = Taxonomy()
    for topic in _DEFAULT_TOPICS:
        tax.add_topic(topic)
    for src, rel, tgt in _DEFAULT_EDGES:
        if src in tax and tgt in tax:
            tax.add_edge(src, rel, tgt)
    return tax
