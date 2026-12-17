import json

import pytest

from ultron.venom.kali.broker import (
    AuthorizationRequired,
    CommandRejected,
    ExecutionBroker,
    RiskClass,
    classify,
)


def test_classify_read_only():
    c = classify("ls -la /etc")
    assert c.binary == "ls"
    assert c.risk == RiskClass.READ_ONLY
    assert c.requires_confirmation is False


def test_classify_network_active_tool():
    c = classify("nmap -sV 10.0.0.5")
    assert c.binary == "nmap"
    assert c.risk == RiskClass.NETWORK_ACTIVE
    assert c.requires_confirmation is True
    assert c.tool_known is True


def test_classify_destructive_pattern():
    c = classify("rm -rf /")
    assert c.risk == RiskClass.DESTRUCTIVE
    assert c.requires_confirmation is True


def test_classify_unknown_binary_is_conservative():
    c = classify("frobnicate --yolo")
    assert c.risk == RiskClass.STATE_CHANGING


def test_classify_skips_env_prefix():
    c = classify("LHOST=10.0.0.1 nmap -sS target")
    assert c.binary == "nmap"


def test_broker_blocks_destructive_without_confirmation(tmp_path):
    b = ExecutionBroker(audit_path=tmp_path / "audit.jsonl")
    with pytest.raises(CommandRejected):
        b.check("rm -rf /")


def test_broker_requires_confirmation_for_network(tmp_path):
    b = ExecutionBroker(audit_path=tmp_path / "audit.jsonl")
    with pytest.raises(AuthorizationRequired):
        b.check("nmap -sS 10.0.0.5")
    # com confirmacao, passa
    c = b.check("nmap -sS 10.0.0.5", confirmed=True)
    assert c.risk == RiskClass.NETWORK_ACTIVE


def test_broker_allowlist_enforced():
    b = ExecutionBroker(require_confirmation=False, allowlist={"ls", "cat"})
    b.check("ls /")  # ok
    with pytest.raises(CommandRejected):
        b.check("nmap target", confirmed=True)


def test_broker_runs_readonly_command(tmp_path):
    b = ExecutionBroker(audit_path=tmp_path / "audit.jsonl")
    res = b.run("echo venom-ok")
    assert res.exit_code == 0
    assert "venom-ok" in res.stdout


def test_broker_dry_run_passes_gate_without_executing():
    b = ExecutionBroker()
    res = b.run("nmap -sS x", confirmed=True, dry_run=True)
    assert res.stdout == "" and res.exit_code == 0


def test_audit_log_redacts_secret(tmp_path):
    audit = tmp_path / "audit.jsonl"
    b = ExecutionBroker(audit_path=audit, require_confirmation=False)
    with pytest.raises(CommandRejected):
        # destructive wins, but the audit line must redact the key
        b.check("rm -rf / # api_key=nvapi-ABCDEF1234567890")
    line = audit.read_text().strip().splitlines()[-1]
    rec = json.loads(line)
    assert "nvapi-ABCDEF1234567890" not in rec["command"]
    assert "[REDACTED]" in rec["command"]


def test_broker_timeout(tmp_path):
    b = ExecutionBroker(require_confirmation=False, timeout=1)
    res = b.run("sleep 5")
    assert res.timed_out is True
    assert res.exit_code == 124
