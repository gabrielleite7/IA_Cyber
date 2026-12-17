import time
from typing import Iterator

from ultron.venom.realtime import (
    KeywordClassifier,
    Lane,
    Priority,
    Router,
    RouterConfig,
)


class _Handler:
    def __init__(self, result: str = "ok") -> None:
        self.result = result
        self.calls = 0

    def run(self, job) -> str:
        self.calls += 1
        return self.result


def _clock() -> Iterator[float]:
    v = [0.0]
    def tick() -> float:
        v[0] += 0.01
        return v[0]
    return tick  # type: ignore[return-value]


def _router():
    return Router(
        classifier=KeywordClassifier(),
        fast_handler=_Handler("fast-ok"),
        deep_handler=_Handler("deep-ok"),
        clock=_clock(),
    )


def test_keyword_classifier_routes_simple_query_to_fast():
    c = KeywordClassifier()
    assert c.classify("qual é a versão do nmap?") is Lane.FAST
    assert c.classify("mostra o status") is Lane.FAST


def test_keyword_classifier_routes_investigation_to_deep():
    c = KeywordClassifier()
    assert c.classify("investigate the active directory domain") is Lane.DEEP
    assert c.classify("planejar um pentest completo") is Lane.DEEP


def test_router_runs_fast_lane_first():
    router = _router()
    job_fast = router.submit("mostra status")
    job_deep = router.submit("investigate the network")
    done1 = router.step()
    done2 = router.step()
    assert done1.lane is Lane.FAST
    assert done2.lane is Lane.DEEP
    assert done1.first_byte_ms is not None
    assert done1.finish_ms is not None


def test_router_priority_order_within_lane():
    router = _router()
    low = router.submit("mostra status", priority=Priority.LOW)
    high = router.submit("mostra versão", priority=Priority.URGENT)
    first = router.step()
    assert first.jid == high.jid


def test_router_drops_when_backpressure():
    router = Router(
        classifier=KeywordClassifier(),
        fast_handler=_Handler(),
        deep_handler=_Handler(),
        config=RouterConfig(fast_queue_limit=1, deep_queue_limit=1),
    )
    j1 = router.submit("mostra status")
    j2 = router.submit("mostra status de novo")
    from ultron.venom.realtime import JobStatus
    assert j1.status is not JobStatus.DROPPED
    assert j2.status is JobStatus.DROPPED


def test_router_cancel_prevents_run():
    router = _router()
    job = router.submit("mostra status")
    assert router.cancel(job.jid) is True
    router.step()
    from ultron.venom.realtime import JobStatus
    assert job.status is JobStatus.CANCELLED


def test_pressure_reports_queue_fill():
    router = Router(
        classifier=KeywordClassifier(),
        fast_handler=_Handler(),
        deep_handler=_Handler(),
        config=RouterConfig(fast_queue_limit=4, deep_queue_limit=2),
    )
    router.submit("mostra status")
    router.submit("mostra status 2")
    p = router.pressure()
    assert 0.0 < p["fast"] <= 1.0
