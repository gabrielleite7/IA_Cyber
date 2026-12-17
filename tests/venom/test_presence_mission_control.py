from datetime import datetime, timezone

from ultron.venom.awareness import AwarenessEngine, Event, EventSource
from ultron.venom.presence import (
    EventBus,
    MissionControlBoard,
    TakeoverCoordinator,
    TakeoverPhase,
)


def _awareness():
    eng = AwarenessEngine()
    eng.set_objective("audit AD")
    eng.push(Event(
        source=EventSource.AGENT, at=datetime(2026, 12, 17, tzinfo=timezone.utc),
        kind="started", payload={"name": "pentest"},
    ))
    eng.push(Event(
        source=EventSource.INVESTIGATION, at=datetime(2026, 12, 17, tzinfo=timezone.utc),
        kind="target", payload={"target": "10.0.0.5"},
    ))
    eng.push(Event(
        source=EventSource.TASK, at=datetime(2026, 12, 17, tzinfo=timezone.utc),
        kind="started", payload={"name": "scan-smb"},
    ))
    return eng


def test_render_aggregates_snapshot_and_sessions():
    board = MissionControlBoard()
    aw = _awareness()
    coord = TakeoverCoordinator(EventBus())
    s = coord.plan("scan", ["a"])
    coord.transition(s.session_id, TakeoverPhase.RUNNING)
    done = coord.plan("report", ["x"])
    coord.transition(done.session_id, TakeoverPhase.RUNNING)
    coord.transition(done.session_id, TakeoverPhase.VALIDATING)
    coord.transition(done.session_id, TakeoverPhase.COMPLETED)

    out = board.render(aw.snapshot(), coord.sessions(), recent_notes=["ok"])
    assert out.objective == "audit AD"
    assert "pentest" in out.active_agents
    assert "10.0.0.5" in out.targets
    assert any(x["phase"] == "running" for x in out.running_sessions)
    assert any(x["phase"] == "completed" for x in out.completed_sessions)


def test_snapshot_is_json_serialisable():
    import json
    board = MissionControlBoard()
    aw = _awareness()
    out = board.render(aw.snapshot(), [])
    json.dumps(out.as_dict())
