import pytest

from ultron.venom.tasks import (
    CognitiveOrchestrator,
    RetryPolicy,
    Task,
    TaskState,
)


def _clock():
    t = [1000.0]
    def tick():
        t[0] += 1
        return t[0]
    return tick, t


def test_lifecycle_happy_path():
    tick, _ = _clock()
    orch = CognitiveOrchestrator(clock=tick)
    task = orch.create("obj")
    orch.transition(task.tid, TaskState.UNDERSTANDING)
    orch.transition(task.tid, TaskState.PLANNING)
    orch.transition(task.tid, TaskState.EXECUTING)
    orch.transition(task.tid, TaskState.VALIDATING)
    orch.complete(task.tid, result={"out": 1})
    assert orch.is_terminal(task.tid)
    assert orch.task(task.tid).result == {"out": 1}


def test_illegal_transition_raises():
    orch = CognitiveOrchestrator()
    task = orch.create("obj")
    with pytest.raises(ValueError):
        orch.transition(task.tid, TaskState.COMPLETED)


def test_cancel_flows_to_cancelled():
    orch = CognitiveOrchestrator()
    task = orch.create("obj")
    orch.cancel(task.tid, reason="user_pressed_stop")
    assert orch.task(task.tid).state is TaskState.CANCELLED
    assert orch.is_terminal(task.tid)


def test_retry_budget_fails_after_cap():
    orch = CognitiveOrchestrator(policy=RetryPolicy(max_attempts_per_state=2))
    task = orch.create("obj")
    orch.transition(task.tid, TaskState.UNDERSTANDING)
    orch.transition(task.tid, TaskState.PLANNING)
    orch.transition(task.tid, TaskState.EXECUTING)      # attempt 1
    orch.transition(task.tid, TaskState.RECOVERING)     # attempt 1
    orch.transition(task.tid, TaskState.EXECUTING)      # attempt 2
    orch.transition(task.tid, TaskState.RECOVERING)     # attempt 2
    orch.transition(task.tid, TaskState.EXECUTING)      # attempt 3 — budget exceeded
    assert orch.task(task.tid).state is TaskState.FAILED


def test_deadline_exceeded_fails_at_next_transition():
    tick, t = _clock()
    orch = CognitiveOrchestrator(clock=tick)
    task = orch.create("obj", deadline_in_s=2.0)
    t[0] += 100.0  # jump past the deadline
    orch.transition(task.tid, TaskState.UNDERSTANDING)
    assert orch.task(task.tid).state is TaskState.FAILED
    assert "deadline" in orch.task(task.tid).error


def test_to_from_json_roundtrips():
    orch = CognitiveOrchestrator()
    task = orch.create("obj")
    orch.transition(task.tid, TaskState.UNDERSTANDING, payload={"note": "inicial"})
    blob = task.to_json()
    restored = Task.from_json(blob)
    assert restored.tid == task.tid
    assert restored.state is TaskState.UNDERSTANDING
    assert restored.checkpoints[-1].payload == {"note": "inicial"}


def test_restore_puts_task_back_in_orchestrator():
    orch = CognitiveOrchestrator()
    task = orch.create("obj")
    orch.transition(task.tid, TaskState.UNDERSTANDING)
    snapshot = task.to_dict()
    orch2 = CognitiveOrchestrator()
    restored = orch2.restore(snapshot)
    assert orch2.task(restored.tid).state is TaskState.UNDERSTANDING
