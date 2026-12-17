from ultron.venom.kali.tools import (
    Category,
    RiskClass,
    all_tools,
    get_tool,
    known_binaries,
)

REQUIRED = {
    "nmap", "gobuster", "ffuf", "nikto", "wireshark", "tcpdump", "metasploit",
    "hydra", "john", "hashcat", "burpsuite", "suricata", "zeek", "gdb", "ghidra",
}


def test_all_required_tools_present():
    names = {t.name for t in all_tools()}
    assert REQUIRED <= names


def test_aliases_resolve():
    assert get_tool("msfconsole").name == "metasploit"
    assert get_tool("burp").name == "burpsuite"
    assert get_tool("NMAP").name == "nmap"  # case-insensitive


def test_entries_have_teaching_content():
    for t in all_tools():
        assert t.purpose and t.output_meaning and t.limitations
        assert t.common_params, f"{t.name} sem parametros"
        assert isinstance(t.default_risk, RiskClass)
        assert isinstance(t.category, Category)


def test_offensive_tools_are_high_risk():
    assert get_tool("hydra").default_risk == RiskClass.DESTRUCTIVE
    assert get_tool("metasploit").default_risk == RiskClass.DESTRUCTIVE
    assert get_tool("nmap").default_risk == RiskClass.NETWORK_ACTIVE


def test_offline_password_tools_not_network():
    # john/hashcat são offline: não tocam o alvo.
    assert get_tool("john").default_risk == RiskClass.LOW_IMPACT
    assert get_tool("hashcat").authorized_only is False


def test_known_binaries_include_aliases():
    kb = known_binaries()
    assert "msfconsole" in kb and "nmap" in kb
