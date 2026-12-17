"""Tests for the Windows Execution Broker (stdlib-only)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
SRC = HERE.parents[2] / "src"
sys.path.insert(0, str(SRC))

from venom_windows.broker import (  # noqa: E402
    ActionRequest,
    BrokerConfig,
    BrokerDecision,
    RiskClass,
    WindowsActionRegistry,
    WindowsExecutionBroker,
)


def _broker(tmp_path, *, approval=None, dry_run=True, sandbox=None):
    registry = WindowsActionRegistry()
    cfg = BrokerConfig(
        audit_path=tmp_path / "audit.jsonl",
        sandbox_root=sandbox,
        dry_run=dry_run,
    )
    if approval is None:
        return WindowsExecutionBroker(registry, cfg)
    return WindowsExecutionBroker(registry, cfg, approval=approval)


def test_registry_has_expected_actions():
    reg = WindowsActionRegistry()
    names = reg.names()
    for n in ("list_dir", "open_app", "git_status", "service_restart",
              "registry_write", "delete_recursive", "write_file_sandbox",
              "read_file"):
        assert n in names


def test_unknown_action_is_denied(tmp_path):
    b = _broker(tmp_path)
    r = b.submit(ActionRequest(name="does_not_exist", args=()))
    assert r.decision is BrokerDecision.DENY
    assert r.reason == "unknown_action"


def test_shell_metacharacters_are_rejected(tmp_path):
    b = _broker(tmp_path)
    r = b.submit(ActionRequest(name="list_dir", args=("C:\\projects & rm -rf /",)))
    assert r.decision is BrokerDecision.DENY
    assert "invalid_args" in (r.reason or "")


def test_open_app_validates_app_name(tmp_path):
    b = _broker(tmp_path)
    ok = b.submit(ActionRequest(name="open_app", args=("Notepad",)))
    assert ok.decision is BrokerDecision.ALLOW
    bad = b.submit(ActionRequest(name="open_app", args=("Note|pad",)))
    assert bad.decision is BrokerDecision.DENY


def test_sensitive_action_requires_approval(tmp_path):
    b = _broker(tmp_path)  # default: deny_all_approvals
    r = b.submit(ActionRequest(name="service_restart", args=("Spooler",)))
    assert r.decision is BrokerDecision.REQUIRES_APPROVAL


def test_sensitive_action_approved_runs(tmp_path):
    calls = {"approved": 0}

    def approve(_req, _spec):
        calls["approved"] += 1
        return True

    b = _broker(tmp_path, approval=approve, dry_run=True)
    r = b.submit(ActionRequest(name="service_restart", args=("Spooler",)))
    assert r.decision is BrokerDecision.ALLOW
    assert calls["approved"] == 1
    assert r.returncode == 0


def test_destructive_action_denied_without_approval(tmp_path):
    b = _broker(tmp_path)
    r = b.submit(ActionRequest(name="delete_recursive", args=("some_dir",)))
    assert r.decision is BrokerDecision.REQUIRES_APPROVAL


def test_sandbox_rejects_paths_outside_root(tmp_path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    b = _broker(tmp_path, sandbox=sandbox)
    outside = tmp_path / "other" / "file.txt"
    r = b.submit(ActionRequest(name="write_file_sandbox",
                               args=(str(outside.as_posix()), "hi")))
    assert r.decision is BrokerDecision.DENY
    assert "sandbox" in (r.reason or "")


def test_sandbox_rejects_cwd_outside_root(tmp_path):
    """Codex finding P2: cwd fora do sandbox tem que ser rejeitado."""
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    outside = tmp_path / "escape"
    outside.mkdir()
    b = _broker(tmp_path, sandbox=sandbox)
    r = b.submit(ActionRequest(
        name="run_script_sandboxed",
        args=("hello.py",),
        cwd=str(outside),
    ))
    assert r.decision is BrokerDecision.DENY
    assert "cwd" in (r.reason or "")


def test_bare_filename_with_extension_is_resolved_against_sandbox(tmp_path):
    """Codex finding P2: 'script.py' solto deve ser validado contra o sandbox."""
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    b = _broker(tmp_path, sandbox=sandbox)
    # Sem sandbox, antes passava silencioso; agora o validador reconhece
    # extensão e aplica a resolução contra o sandbox_root (ok dentro).
    r = b.submit(ActionRequest(
        name="run_script_sandboxed", args=("hello.py",), cwd=str(sandbox),
    ))
    assert r.decision is BrokerDecision.ALLOW


def test_list_dir_lists_sandbox_entries(tmp_path):
    """Codex finding P2: list_dir não era um programa — precisa Python puro."""
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    (sandbox / "a.txt").write_text("hi")
    (sandbox / "sub").mkdir()
    b = _broker(tmp_path, dry_run=False, sandbox=sandbox)
    r = b.submit(ActionRequest(name="list_dir", args=(".",)))
    assert r.decision is BrokerDecision.ALLOW
    assert r.returncode == 0
    assert "F a.txt" in r.stdout
    assert "D sub" in r.stdout


def test_read_file_returns_contents(tmp_path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    (sandbox / "hello.txt").write_text("olá mundo", encoding="utf-8")
    b = _broker(tmp_path, dry_run=False, sandbox=sandbox)
    r = b.submit(ActionRequest(name="read_file", args=("hello.txt",)))
    assert r.decision is BrokerDecision.ALLOW
    assert r.returncode == 0
    assert "olá mundo" in r.stdout


def test_read_file_refuses_outside_sandbox(tmp_path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("top-secret")
    b = _broker(tmp_path, dry_run=False, sandbox=sandbox)
    r = b.submit(ActionRequest(name="read_file", args=(str(outside),)))
    # arg absoluto fora do sandbox: sandbox-check do handler devolve
    # "fora do sandbox" (handler, não denyer, mas ainda retorna != 0)
    assert "fora do sandbox" in (r.stderr + (r.reason or ""))


def test_write_file_sandbox_requires_two_args(tmp_path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    b = _broker(tmp_path, dry_run=False, sandbox=sandbox)
    r = b.submit(ActionRequest(name="write_file_sandbox", args=("x.txt",)))
    assert r.decision is BrokerDecision.DENY   # validator recusa


def test_write_file_sandbox_writes(tmp_path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    b = _broker(tmp_path, dry_run=False, sandbox=sandbox)
    r = b.submit(ActionRequest(
        name="write_file_sandbox", args=("sub/x.txt", "conteúdo"),
    ))
    assert r.decision is BrokerDecision.ALLOW
    assert r.returncode == 0
    assert (sandbox / "sub" / "x.txt").read_text("utf-8") == "conteúdo"


def test_audit_log_is_appended(tmp_path):
    b = _broker(tmp_path, dry_run=True)
    b.submit(ActionRequest(name="list_dir", args=(".",)))
    b.submit(ActionRequest(name="git_status", args=(".",)))
    entries = b.audit.read_all()
    assert len(entries) == 2
    assert all("decision" in e for e in entries)


def test_dry_run_does_not_call_subprocess(tmp_path):
    b = _broker(tmp_path, dry_run=True)
    r = b.submit(ActionRequest(name="list_dir", args=(".",)))
    assert r.decision is BrokerDecision.ALLOW
    assert r.returncode == 0
    assert "[dry_run]" in r.stdout


def test_risk_classification_is_stable():
    reg = WindowsActionRegistry()
    assert reg.get("list_dir").risk is RiskClass.READ
    assert reg.get("open_app").risk is RiskClass.DEVELOP
    assert reg.get("service_restart").risk is RiskClass.SENSITIVE
    assert reg.get("delete_recursive").risk is RiskClass.DESTRUCTIVE
