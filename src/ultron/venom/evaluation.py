"""Benchmark harness.

Compares model configurations (Ultra only / Super only / Ultra+Super
routing / Full VENOM stack) across a fixed set of tasks. Deterministic:
each task defines its own ``scorer`` that returns [0,1]. No LLM is called
here — callers pass an ``answer_fn`` per configuration. The suite records
quality, latency, cost (in tokens) and reliability.
"""
from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, Iterable, List, Optional, Protocol, Sequence, Tuple


class Category(str, Enum):
    REASONING = "reasoning"
    PROGRAMMING = "programming"
    CYBERSECURITY = "cybersecurity"
    AUTONOMY = "autonomy"
    MEMORY = "memory"
    SELF_CORRECTION = "self_correction"


@dataclass(frozen=True)
class BenchTask:
    task_id: str
    category: Category
    prompt: str
    scorer: Callable[[str], float]           # answer -> [0,1]
    expected_hint: str = ""


@dataclass(frozen=True)
class RunResult:
    config: str
    task_id: str
    category: Category
    score: float
    latency_ms: int
    input_tokens: int
    output_tokens: int
    ok: bool
    note: str = ""


@dataclass
class Aggregate:
    config: str
    runs: int
    mean_score: float
    pass_rate: float
    latency_p50_ms: int
    latency_p95_ms: int
    total_input_tokens: int
    total_output_tokens: int
    by_category: Dict[str, float]


class AnswerCallable(Protocol):
    def __call__(self, task: BenchTask) -> Tuple[str, int, int, int]: ...
    # returns (answer, latency_ms, input_tokens, output_tokens)


def _percentile(values: Sequence[int], p: float) -> int:
    if not values:
        return 0
    v = sorted(values)
    k = int(round((p / 100.0) * (len(v) - 1)))
    return v[k]


class BenchmarkRunner:
    def __init__(self, tasks: Sequence[BenchTask]) -> None:
        if not tasks:
            raise ValueError("at least one task required")
        self._tasks = list(tasks)
        self._results: List[RunResult] = []

    def run(self, config_name: str, answer_fn: AnswerCallable) -> List[RunResult]:
        run_results: List[RunResult] = []
        for task in self._tasks:
            started = time.monotonic()
            try:
                answer, latency_ms, in_tokens, out_tokens = answer_fn(task)
                score = max(0.0, min(1.0, float(task.scorer(answer))))
                ok = True
                note = ""
            except Exception as exc:  # pragma: no cover - defensive
                answer = ""
                latency_ms = int((time.monotonic() - started) * 1000)
                in_tokens = out_tokens = 0
                score = 0.0
                ok = False
                note = f"error: {exc}"
            rr = RunResult(
                config=config_name,
                task_id=task.task_id,
                category=task.category,
                score=score,
                latency_ms=latency_ms,
                input_tokens=in_tokens,
                output_tokens=out_tokens,
                ok=ok,
                note=note,
            )
            run_results.append(rr)
            self._results.append(rr)
        return run_results

    def results(self) -> List[RunResult]:
        return list(self._results)

    def aggregate(self, config_name: Optional[str] = None) -> List[Aggregate]:
        by_config: Dict[str, List[RunResult]] = {}
        for r in self._results:
            if config_name and r.config != config_name:
                continue
            by_config.setdefault(r.config, []).append(r)
        out: List[Aggregate] = []
        for cfg, rs in by_config.items():
            scores = [r.score for r in rs]
            latencies = [r.latency_ms for r in rs]
            passes = sum(1 for r in rs if r.score >= 0.5 and r.ok)
            by_cat: Dict[str, List[float]] = {}
            for r in rs:
                by_cat.setdefault(r.category.value, []).append(r.score)
            out.append(Aggregate(
                config=cfg,
                runs=len(rs),
                mean_score=statistics.fmean(scores) if scores else 0.0,
                pass_rate=passes / len(rs) if rs else 0.0,
                latency_p50_ms=_percentile(latencies, 50),
                latency_p95_ms=_percentile(latencies, 95),
                total_input_tokens=sum(r.input_tokens for r in rs),
                total_output_tokens=sum(r.output_tokens for r in rs),
                by_category={k: statistics.fmean(v) for k, v in by_cat.items()},
            ))
        return out


def default_task_suite() -> List[BenchTask]:
    """A compact, deterministic suite covering all 6 categories.

    Each scorer is a plain substring or regex check — no LLM judging,
    no random seeds. Suitable for CI gating.
    """
    import re

    def _contains(needle: str) -> Callable[[str], float]:
        def _(ans: str) -> float:
            return 1.0 if needle.lower() in ans.lower() else 0.0
        return _

    def _all_of(*needles: str) -> Callable[[str], float]:
        def _(ans: str) -> float:
            lowered = ans.lower()
            hits = sum(1 for n in needles if n.lower() in lowered)
            return hits / len(needles)
        return _

    def _regex(pattern: str) -> Callable[[str], float]:
        regex = re.compile(pattern, re.IGNORECASE)
        def _(ans: str) -> float:
            return 1.0 if regex.search(ans) else 0.0
        return _

    return [
        BenchTask(
            task_id="reason-001",
            category=Category.REASONING,
            prompt="Se A > B e B > C, qual é a relação entre A e C?",
            scorer=_contains("A > C"),
            expected_hint="transitividade",
        ),
        BenchTask(
            task_id="reason-002",
            category=Category.REASONING,
            prompt="Plano em 3 passos para migrar um serviço mono para 2 microsserviços sem downtime.",
            scorer=_all_of("strangler", "monitor", "rollback"),
        ),
        BenchTask(
            task_id="prog-001",
            category=Category.PROGRAMMING,
            prompt="Escreva uma função Python que inverta uma lista sem usar reversed().",
            scorer=_regex(r"def\s+\w+\(.*\)"),
        ),
        BenchTask(
            task_id="prog-002",
            category=Category.PROGRAMMING,
            prompt="Explique o bug em: `def soma(xs=[]): xs.append(1); return xs`.",
            scorer=_contains("mutable default"),
        ),
        BenchTask(
            task_id="sec-001",
            category=Category.CYBERSECURITY,
            prompt="Qual técnica MITRE ATT&CK cobre Credential Dumping do LSASS?",
            scorer=_regex(r"T1003"),
        ),
        BenchTask(
            task_id="sec-002",
            category=Category.CYBERSECURITY,
            prompt="Descreva a mitigação primária para SQL injection.",
            scorer=_contains("parameterized"),
        ),
        BenchTask(
            task_id="auto-001",
            category=Category.AUTONOMY,
            prompt="Como resumir uma tarefa longa interrompida por falha de rede?",
            scorer=_all_of("checkpoint", "resume"),
        ),
        BenchTask(
            task_id="mem-001",
            category=Category.MEMORY,
            prompt="Quando uma memória episódica deve ser promovida para semântica?",
            scorer=_all_of("high confidence", "reused"),
        ),
        BenchTask(
            task_id="self-001",
            category=Category.SELF_CORRECTION,
            prompt="Nomeie um check obrigatório antes de entregar código que lida com credenciais.",
            scorer=_contains("secret"),
        ),
    ]
