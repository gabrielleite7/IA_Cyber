"""Prompt optimization harness.

Pattern inspired by DSPy: treat a prompt as a program, define a
``Signature`` (what the prompt expects as input and produces as output),
and optimize instructions / few-shot example selection against a measurable
metric. No DSPy dependency — the harness is stdlib-only and works with any
LLM behind a callable.

The optimizer does NOT train model weights. It picks:
  * the best instruction variant from a candidate pool
  * the best K demonstrations from a labelled set
  * the best temperature / max_tokens inside a fixed budget

against a metric function the caller provides.
"""
from __future__ import annotations

import hashlib
import itertools
import random
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence, Tuple


@dataclass(frozen=True)
class Signature:
    name: str
    inputs: Tuple[str, ...]
    outputs: Tuple[str, ...]
    description: str = ""


@dataclass(frozen=True)
class Demo:
    inputs: Dict[str, str]
    outputs: Dict[str, str]
    label: str = ""


@dataclass
class PromptProgram:
    signature: Signature
    instruction: str
    demos: Tuple[Demo, ...] = ()
    temperature: float = 0.2
    max_tokens: int = 512

    def render(self, **inputs: str) -> str:
        parts: List[str] = [self.instruction.strip()]
        if self.demos:
            parts.append("\n--- exemplos ---")
            for demo in self.demos:
                for k in self.signature.inputs:
                    parts.append(f"{k}: {demo.inputs.get(k, '')}")
                for k in self.signature.outputs:
                    parts.append(f"{k}: {demo.outputs.get(k, '')}")
                parts.append("---")
        parts.append("\n--- entrada ---")
        for k in self.signature.inputs:
            parts.append(f"{k}: {inputs.get(k, '')}")
        for k in self.signature.outputs:
            parts.append(f"{k}:")
        return "\n".join(parts)


class RunnerFn(Protocol):
    def __call__(self, prompt: str, *, temperature: float, max_tokens: int) -> str: ...


MetricFn = Callable[[Dict[str, str], str], float]  # (expected, actual) -> [0,1]


@dataclass
class EvalResult:
    program_hash: str
    mean_score: float
    pass_rate: float
    sample_count: int


def _program_hash(program: PromptProgram) -> str:
    body = (
        program.signature.name + "|" + program.instruction +
        "|" + repr(program.temperature) + "|" + repr(program.max_tokens) +
        "|" + repr([(d.inputs, d.outputs) for d in program.demos])
    )
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def evaluate(
    program: PromptProgram,
    dataset: Sequence[Demo],
    runner: RunnerFn,
    metric: MetricFn,
) -> EvalResult:
    scores: List[float] = []
    for row in dataset:
        rendered = program.render(**row.inputs)
        actual = runner(rendered, temperature=program.temperature, max_tokens=program.max_tokens)
        scores.append(max(0.0, min(1.0, float(metric(row.outputs, actual)))))
    mean = sum(scores) / len(scores) if scores else 0.0
    pass_rate = sum(1 for s in scores if s >= 0.5) / len(scores) if scores else 0.0
    return EvalResult(
        program_hash=_program_hash(program),
        mean_score=mean,
        pass_rate=pass_rate,
        sample_count=len(scores),
    )


class Optimizer:
    """Deterministic search over instruction / demo / sampling variants."""

    def __init__(
        self,
        runner: RunnerFn,
        metric: MetricFn,
        *,
        rng_seed: int = 7,
    ) -> None:
        self._runner = runner
        self._metric = metric
        self._rng = random.Random(rng_seed)
        self._log: List[Tuple[PromptProgram, EvalResult]] = []

    def optimize(
        self,
        signature: Signature,
        instructions: Sequence[str],
        pool: Sequence[Demo],
        dataset: Sequence[Demo],
        *,
        k_demos: int = 2,
        temperatures: Sequence[float] = (0.0, 0.2, 0.5),
        max_tokens: Sequence[int] = (256, 512),
        max_candidates: int = 48,
    ) -> Tuple[PromptProgram, EvalResult]:
        if not instructions:
            raise ValueError("at least one instruction required")
        if not dataset:
            raise ValueError("dataset required")

        candidates: List[PromptProgram] = []
        demo_choices = list(itertools.combinations(range(len(pool)), min(k_demos, len(pool))))
        if not demo_choices:
            demo_choices = [()]
        for inst in instructions:
            for temp in temperatures:
                for mt in max_tokens:
                    for picks in demo_choices:
                        demos = tuple(pool[i] for i in picks)
                        candidates.append(PromptProgram(
                            signature=signature,
                            instruction=inst,
                            demos=demos,
                            temperature=temp,
                            max_tokens=mt,
                        ))
        if len(candidates) > max_candidates:
            # Deterministic subsample — rng is seeded.
            self._rng.shuffle(candidates)
            candidates = candidates[:max_candidates]

        best: Optional[Tuple[PromptProgram, EvalResult]] = None
        for program in candidates:
            result = evaluate(program, dataset, self._runner, self._metric)
            self._log.append((program, result))
            if best is None or result.mean_score > best[1].mean_score or (
                result.mean_score == best[1].mean_score
                and result.pass_rate > best[1].pass_rate
            ):
                best = (program, result)
        assert best is not None
        return best

    def log(self) -> List[Tuple[PromptProgram, EvalResult]]:
        return list(self._log)
