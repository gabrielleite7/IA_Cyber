"""Testing Agent — abstract over the test runner.

The runner callable is injected (so the engineer can swap pytest for
vitest, or inject a fake in tests). ``TestingAgent.run()`` parses the
output into a ``TestOutcome`` and reports what failed; it does not
attempt to re-run selectively on its own — the loop does.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple


@dataclass
class TestOutcome:
    ok: bool
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    duration_s: float = 0.0
    raw: str = ""
    failures: List[Tuple[str, str]] = field(default_factory=list)  # (name, message)


RunnerFn = Callable[[], Tuple[int, str]]  # (exit_code, combined output)


_PYTEST = re.compile(r"(?P<passed>\d+) passed(?:, (?P<failed>\d+) failed)?(?:, (?P<skipped>\d+) skipped)?")
_VITEST = re.compile(r"Tests\s+(?P<failed>\d+) failed(?:\s*\|\s*(?P<passed>\d+) passed)?(?:\s*\|\s*(?P<skipped>\d+) skipped)?")
_FAIL_LINE = re.compile(r"FAILED (?P<name>[\w\./\:\-\[\]]+)(?: - (?P<msg>.+))?")


class TestingAgent:
    __test__ = False  # avoid pytest collection

    def __init__(self, runner: RunnerFn) -> None:
        self._runner = runner

    def run(self) -> TestOutcome:
        import time
        start = time.monotonic()
        code, output = self._runner()
        dur = time.monotonic() - start
        outcome = self._parse(output)
        outcome.duration_s = dur
        outcome.ok = (code == 0) and outcome.failed == 0
        outcome.raw = output
        return outcome

    def _parse(self, text: str) -> TestOutcome:
        passed = failed = skipped = 0
        for m in _PYTEST.finditer(text):
            passed = max(passed, int(m.group("passed") or 0))
            failed = max(failed, int(m.group("failed") or 0))
            skipped = max(skipped, int(m.group("skipped") or 0))
        if not passed and not failed:
            for m in _VITEST.finditer(text):
                passed = max(passed, int(m.group("passed") or 0))
                failed = max(failed, int(m.group("failed") or 0))
                skipped = max(skipped, int(m.group("skipped") or 0))
        failures: List[Tuple[str, str]] = []
        for m in _FAIL_LINE.finditer(text):
            failures.append((m.group("name"), (m.group("msg") or "").strip()))
        return TestOutcome(
            ok=(failed == 0),
            passed=passed, failed=failed, skipped=skipped,
            failures=failures,
        )
