"""Tool registry for VENOM CODE.

A ``Tool`` wraps a callable with:

  * permission level (READ / DEVELOP / SENSITIVE)
  * parameter validation
  * timeout (soft; enforced by the caller if runtime policy applies)
  * structured result (ToolResult)
  * audit entry

The registry does NOT execute arbitrary shell. Sensitive-level tools
must delegate to the ExecutionBroker (``venom.kali.broker``).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Sequence


class PermissionLevel(int, Enum):
    READ = 1
    DEVELOP = 2
    SENSITIVE = 3


@dataclass
class ToolResult:
    tool: str
    ok: bool
    output: Any = None
    error: Optional[str] = None
    duration_s: float = 0.0
    permission: PermissionLevel = PermissionLevel.READ


@dataclass
class Tool:
    name: str
    permission: PermissionLevel
    handler: Callable[..., Any]
    description: str = ""
    params: Dict[str, str] = field(default_factory=dict)  # name -> type hint
    timeout_s: Optional[float] = None


class ToolRegistry:
    """Lightweight registry; the caller owns the policy for level 3."""

    def __init__(self) -> None:
        self._tools: Dict[str, Tool] = {}
        self._audit: List[Dict[str, Any]] = []
        self._approvers: Dict[str, str] = {}  # tool -> approver when sensitive

    def register(self, tool: Tool) -> Tool:
        if tool.name in self._tools:
            raise ValueError(f"tool already registered: {tool.name}")
        self._tools[tool.name] = tool
        return tool

    def get(self, name: str) -> Tool:
        if name not in self._tools:
            raise KeyError(f"unknown tool: {name}")
        return self._tools[name]

    def list(self, *, permission: Optional[PermissionLevel] = None) -> List[Tool]:
        if permission is None:
            return list(self._tools.values())
        return [t for t in self._tools.values() if t.permission == permission]

    def approve(self, tool_name: str, approver: str) -> None:
        """Pre-approve a sensitive tool once."""
        self._approvers[tool_name] = approver

    def call(
        self,
        name: str,
        /,
        *,
        confirmed: bool = False,
        **kwargs: Any,
    ) -> ToolResult:
        tool = self.get(name)
        if tool.permission is PermissionLevel.SENSITIVE and not confirmed and name not in self._approvers:
            return ToolResult(
                tool=name,
                ok=False,
                error="sensitive tool requires explicit confirmation",
                permission=tool.permission,
            )

        missing = [p for p in tool.params if p not in kwargs]
        if missing:
            return ToolResult(
                tool=name,
                ok=False,
                error=f"missing params: {','.join(missing)}",
                permission=tool.permission,
            )

        start = time.monotonic()
        try:
            output = tool.handler(**kwargs)
            dur = time.monotonic() - start
            result = ToolResult(
                tool=name,
                ok=True,
                output=output,
                duration_s=dur,
                permission=tool.permission,
            )
        except Exception as exc:  # noqa: BLE001 - we want to surface all failures
            dur = time.monotonic() - start
            result = ToolResult(
                tool=name,
                ok=False,
                error=f"{type(exc).__name__}: {exc}",
                duration_s=dur,
                permission=tool.permission,
            )
        self._audit.append({
            "tool": name,
            "ok": result.ok,
            "at": time.time(),
            "duration_s": result.duration_s,
            "permission": tool.permission.value,
        })
        return result

    @property
    def audit(self) -> List[Dict[str, Any]]:
        return list(self._audit)
