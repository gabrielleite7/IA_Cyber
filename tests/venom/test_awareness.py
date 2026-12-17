from datetime import datetime, timezone

from ultron.venom.awareness import AwarenessEngine, Event, EventSource


def _event(source, kind, payload=None, at=None):
    return Event(
        source=source,
        at=at or datetime(2026, 12, 17, 15, tzinfo=timezone.utc),
        kind=kind,
        payload=payload or {},
    )


def test_terminal_event_updates_snapshot():
    eng = AwarenessEngine()
    eng.push(_event(EventSource.TERMINAL, "cwd", {"cwd": "/home/user/proj"}))
    eng.push(_event(EventSource.TERMINAL, "command", {"command": "nmap -sV host"}))
    eng.push(_event(EventSource.TERMINAL, "exit", {"code": 0}))
    snap = eng.snapshot()
    assert snap.terminal.cwd == "/home/user/proj"
    assert snap.terminal.last_command == "nmap -sV host"
    assert snap.terminal.last_exit == 0
    assert snap.terminal.commands == 1


def test_voice_event_toggles_user_active():
    eng = AwarenessEngine()
    eng.push(_event(EventSource.VOICE, "wake"))
    assert eng.snapshot().user_active is True
    eng.push(_event(EventSource.VOICE, "silence"))
    assert eng.snapshot().user_active is False


def test_investigation_target_deduplicates():
    eng = AwarenessEngine()
    eng.push(_event(EventSource.INVESTIGATION, "target", {"target": "10.0.0.5"}))
    eng.push(_event(EventSource.INVESTIGATION, "target", {"target": "10.0.0.5"}))
    assert eng.snapshot().investigation.targets == ("10.0.0.5",)


def test_agent_lifecycle_tracks_active_set():
    eng = AwarenessEngine()
    eng.push(_event(EventSource.AGENT, "started", {"name": "pentest"}))
    eng.push(_event(EventSource.AGENT, "started", {"name": "network"}))
    eng.push(_event(EventSource.AGENT, "finished", {"name": "pentest"}))
    snap = eng.snapshot()
    assert "network" in snap.agents.active
    assert "pentest" not in snap.agents.active
    assert snap.agents.last_finished == "pentest"


def test_dirty_flag_consumed():
    eng = AwarenessEngine()
    eng.push(_event(EventSource.VOICE, "wake"))
    assert eng.consume_dirty() is True
    assert eng.consume_dirty() is False


def test_snapshot_as_dict_is_serializable():
    eng = AwarenessEngine()
    eng.push(_event(EventSource.DESKTOP, "focus", {"app": "nmap"}))
    data = eng.snapshot().as_dict()
    assert data["current_app"] == "nmap"
    import json
    json.dumps(data)  # does not raise
