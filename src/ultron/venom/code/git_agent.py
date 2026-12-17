"""Git Agent — safe, local-only git operations.

Does NOT push, fetch, or configure the user's git. Executes git
subcommands via an injected runner (defaults to ``subprocess.run``)
so tests can simulate repositories without a real .git directory.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple


class GitOp(str, Enum):
    STATUS = "status"
    DIFF = "diff"
    LOG = "log"
    BRANCH = "branch"
    COMMIT = "commit"
    RESTORE = "restore"


GitRunner = Callable[[Sequence[str], str], Tuple[int, str, str]]  # (argv, cwd) -> (code, stdout, stderr)


def _default_runner(argv: Sequence[str], cwd: str) -> Tuple[int, str, str]:
    proc = subprocess.run(  # noqa: S603 — fully quoted argv; shell=False
        argv, cwd=cwd, capture_output=True, text=True, timeout=30,
    )
    return proc.returncode, proc.stdout, proc.stderr


_FORBIDDEN_PREFIXES = {"push", "fetch", "pull", "remote", "config", "credential", "clone"}


@dataclass
class GitResult:
    op: GitOp
    ok: bool
    output: str = ""
    error: str = ""


class GitAgent:
    def __init__(self, cwd: str, *, runner: Optional[GitRunner] = None) -> None:
        self.cwd = cwd
        self._runner = runner or _default_runner

    def _run(self, op: GitOp, *args: str) -> GitResult:
        argv = ["git", op.value, *args]
        if op.value in _FORBIDDEN_PREFIXES:
            return GitResult(op=op, ok=False, error=f"operation refused: {op.value}")
        code, out, err = self._runner(argv, self.cwd)
        return GitResult(op=op, ok=(code == 0), output=out, error=err)

    def status(self, *, short: bool = True) -> GitResult:
        return self._run(GitOp.STATUS, "--short") if short else self._run(GitOp.STATUS)

    def diff(self, *paths: str) -> GitResult:
        return self._run(GitOp.DIFF, "--", *paths)

    def log(self, *, limit: int = 10) -> GitResult:
        return self._run(GitOp.LOG, f"-n{limit}", "--oneline")

    def branch(self, *, name: Optional[str] = None, create: bool = False) -> GitResult:
        if create and name:
            return self._run(GitOp.BRANCH, name)
        if name:
            return self._run(GitOp.BRANCH, "--show-current")
        return self._run(GitOp.BRANCH, "--list")

    def commit(self, message: str) -> GitResult:
        if not message.strip():
            return GitResult(op=GitOp.COMMIT, ok=False, error="empty commit message")
        if len(message) > 10_000:
            return GitResult(op=GitOp.COMMIT, ok=False, error="commit message too long")
        return self._run(GitOp.COMMIT, "-m", message)

    def restore(self, *paths: str) -> GitResult:
        if not paths:
            return GitResult(op=GitOp.RESTORE, ok=False, error="restore requires paths")
        return self._run(GitOp.RESTORE, "--", *paths)
