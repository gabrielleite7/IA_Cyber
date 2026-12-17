from datetime import datetime, timezone

from ultron.venom.desktop import (
    Action,
    ActionKind,
    BrokerConfig,
    DesktopBroker,
    Outcome,
    Risk,
    classify_action,
)


class _Backend:
    def __init__(self) -> None:
        self.calls = 0

    def execute(self, action: Action) -> Outcome:
        self.calls += 1
        return Outcome(True, f"ran {action.kind.value}", datetime(2026, 12, 17, tzinfo=timezone.utc))


class _Oracle:
    def __init__(self, allow: bool) -> None:
        self.allow = allow
        self.asks = 0

    def allows(self, action: Action) -> bool:
        self.asks += 1
        return self.allow


def test_safe_action_runs_without_oracle():
    backend, oracle = _Backend(), _Oracle(False)
    broker = DesktopBroker(backend, oracle)
    outcome = broker.submit(Action(ActionKind.FOCUS_WINDOW, "Firefox"))
    assert outcome.ok is True
    assert oracle.asks == 0
    assert backend.calls == 1


def test_high_risk_requires_oracle_approval():
    backend, oracle = _Backend(), _Oracle(True)
    broker = DesktopBroker(backend, oracle)
    action = Action(ActionKind.FILE_DELETE, "/home/user/scratch.txt")
    outcome = broker.submit(action)
    assert outcome.ok is True
    assert oracle.asks == 1


def test_forbidden_action_never_dispatched():
    backend, oracle = _Backend(), _Oracle(True)
    broker = DesktopBroker(backend, oracle)
    action = Action(
        ActionKind.TERMINAL_RUN,
        "shutdown-now",
        args={"command": "shutdown -h now"},
    )
    outcome = broker.submit(action)
    assert outcome.ok is False
    assert backend.calls == 0


def test_forbidden_rm_root_rejected():
    backend, oracle = _Backend(), _Oracle(True)
    broker = DesktopBroker(backend, oracle)
    outcome = broker.submit(Action(
        ActionKind.TERMINAL_RUN, "rm", args={"command": "rm -rf / "}
    ))
    assert outcome.ok is False
    assert backend.calls == 0


def test_type_text_with_password_pattern_treated_as_high():
    action = Action(ActionKind.TYPE_TEXT, "input", args={"text": "password=hunter2"})
    assert classify_action(action) is Risk.HIGH


def test_file_read_sensitive_path_needs_confirm():
    action = Action(ActionKind.FILE_READ, "/etc/shadow", args={"path": "/etc/shadow"})
    assert classify_action(action) is Risk.CONFIRM


def test_audit_log_records_every_submission():
    backend, oracle = _Backend(), _Oracle(True)
    broker = DesktopBroker(backend, oracle)
    broker.submit(Action(ActionKind.FOCUS_WINDOW, "x"))
    broker.submit(Action(ActionKind.FILE_DELETE, "/etc/hosts"))  # forbidden
    audit = broker.audit()
    assert len(audit) == 2
    risks = [r for (_a, r, _o) in audit]
    assert Risk.FORBIDDEN in risks
