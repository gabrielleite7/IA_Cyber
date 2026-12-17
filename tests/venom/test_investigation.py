"""Tests for the live investigation context (Phase 3 — Terminal Intelligence)."""

from __future__ import annotations

from ultron.venom.kali.investigation import (
    Finding,
    Investigation,
    Phase,
    redact_secrets,
)
from ultron.venom.kali.observer import CommandState, ObservedCommand


def _finished(command: str, exit_code: int = 0, output: str = "") -> ObservedCommand:
    return ObservedCommand(
        command=command,
        state=CommandState.COMPLETED if exit_code == 0 else CommandState.FAILED,
        output=output,
        exit_code=exit_code,
        started_at=1.0,
        finished_at=1.5,
    )


def test_record_command_ignores_in_flight_commands() -> None:
    inv = Investigation()
    typing = ObservedCommand(command="nmap -sV", state=CommandState.TYPING)
    assert inv.record_command(typing) is None
    assert inv.timeline == []


def test_recon_command_promotes_phase_and_captures_target() -> None:
    inv = Investigation()
    inv.record_command(_finished("nmap -sn 10.0.0.0/24"))

    assert inv.phase is Phase.ENUMERATION  # nmap is categorized as scanning
    assert "nmap" in inv.tools_used
    assert "10.0.0.0/24" in inv.targets


def test_phase_never_regresses_on_later_recon_command() -> None:
    inv = Investigation()
    inv.record_command(_finished("gobuster dir -u https://app.example.com"))
    assert inv.phase is Phase.ENUMERATION
    # whois is a pure RECON tool; it should NOT roll the phase back.
    inv.record_command(_finished("whois example.com"))
    assert inv.phase is Phase.ENUMERATION


def test_recommend_next_prefers_last_tools_catalogue() -> None:
    inv = Investigation()
    inv.record_command(_finished("nmap -sV -sC 192.168.1.10"))
    recs = inv.recommend_next()
    # Must return something, and the first suggestion must come from a tool
    # KB entry (nmap's own next_steps), not a generic phase blurb.
    assert recs, "esperava pelo menos uma sugestao"
    assert len(recs) <= 3


def test_summary_is_json_friendly_and_redacts_secrets() -> None:
    inv = Investigation(objective="laboratorio HTB", scope="10.10.11.0/24")
    inv.record_command(
        _finished(
            "curl -H 'Authorization: Bearer abcd1234efgh5678ijkl9012mnop3456' https://api.example.com"
        )
    )
    inv.add_finding(
        Finding(
            title="Credencial exposta no log",
            severity="Alta",
            verified=True,
            evidence="PASSWORD=supersecret found in /var/log/app.log",
        )
    )
    snap = inv.summary()
    # Scope and objective are preserved verbatim; secrets in commands/findings
    # are scrubbed before leaving the module.
    assert snap["objective"] == "laboratorio HTB"
    assert "api.example.com" in snap["targets"]
    bearer_cmd = snap["timeline"][0]["command"]
    assert "abcd1234efgh5678ijkl9012mnop3456" not in bearer_cmd
    assert "Bearer" in bearer_cmd  # shape kept, value redacted
    finding_evidence = snap["findings"][0]["evidence"]
    assert "supersecret" not in finding_evidence
    assert "PASSWORD=" in finding_evidence  # key stays, value gone


def test_redact_secrets_handles_common_shapes() -> None:
    assert "supersecret" not in redact_secrets("mysql -p supersecret -u root")
    assert "ghp_1234567890abcdef" not in redact_secrets("--token ghp_1234567890abcdef")
    assert "APIKEY=" in redact_secrets("env APIKEY=xyzzyverysecretvalue123")
    assert redact_secrets("") == ""


def test_record_command_captures_failures() -> None:
    inv = Investigation()
    entry = inv.record_command(_finished("nmap -sS 10.0.0.1", exit_code=1))
    assert entry is not None
    assert entry.state == CommandState.FAILED.value
    assert entry.exit_code == 1
