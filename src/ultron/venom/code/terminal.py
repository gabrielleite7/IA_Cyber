"""Terminal tools for VENOM CODE.

Every tool routes through ``venom.kali.broker.ExecutionBroker`` so the
same risk classification, allowlist, and audit log cover the CODE
agent and the Kali layer. No command reaches the shell without passing
the broker's gates.
"""
from __future__ import annotations

import shlex
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from ..kali.broker import (
    AuthorizationRequired,
    CommandRejected,
    ExecutionBroker,
    ExecutionResult,
)
from .tools import PermissionLevel, Tool, ToolRegistry


def _sh_quote(args: Dict[str, Any], *keys: str) -> str:
    return " ".join(shlex.quote(str(args[k])) for k in keys if k in args and args[k] is not None)


def register_terminal_tools(
    registry: ToolRegistry,
    broker: ExecutionBroker,
    *,
    confirm_destructive: bool = True,
) -> List[Tool]:
    """Register the terminal-oriented tools on ``registry``.

    Returns the list of registered Tools (for discoverability).
    """

    def _run(cmd: str, *, confirmed: bool = False) -> Dict[str, Any]:
        try:
            result: ExecutionResult = broker.run(cmd, confirmed=confirmed)
        except AuthorizationRequired as exc:
            return {"ok": False, "status": "needs_confirmation", "message": str(exc)}
        except CommandRejected as exc:
            return {"ok": False, "status": "rejected", "message": str(exc)}
        return {
            "ok": result.exit_code == 0 and not result.timed_out,
            "status": "ok" if result.exit_code == 0 else "failed",
            "exit_code": result.exit_code,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "duration_s": result.duration_s,
            "timed_out": result.timed_out,
        }

    def execute_command(command: str, confirmed: bool = False) -> Dict[str, Any]:
        return _run(command, confirmed=confirmed)

    def execute_script(path: str, args: str = "", confirmed: bool = False) -> Dict[str, Any]:
        cmd = f"bash {shlex.quote(path)} {args}".strip()
        return _run(cmd, confirmed=confirmed)

    def install_dependency(manager: str, package: str, confirmed: bool = False) -> Dict[str, Any]:
        manager = str(manager).strip()
        if manager not in {"pip", "pip3", "npm", "yarn", "pnpm", "apt", "apt-get", "cargo"}:
            return {"ok": False, "status": "rejected", "message": f"manager not allowed: {manager}"}
        cmd = f"{manager} install {shlex.quote(package)}"
        return _run(cmd, confirmed=confirmed)

    def inspect_process(pattern: str = "") -> Dict[str, Any]:
        cmd = "ps -ef" if not pattern else f"ps -ef | grep -F {shlex.quote(pattern)}"
        return _run(cmd)

    def inspect_logs(path: str, lines: int = 200) -> Dict[str, Any]:
        n = max(1, min(int(lines), 5000))
        cmd = f"tail -n {n} {shlex.quote(path)}"
        return _run(cmd)

    def start_dev_server(command: str, confirmed: bool = False) -> Dict[str, Any]:
        # a dev server is a long-running command; the broker uses timeout
        # so callers typically run this in a sidecar process. Here we
        # just classify + record intent.
        return _run(command, confirmed=confirmed)

    def stop_dev_server(pid: int, confirmed: bool = False) -> Dict[str, Any]:
        cmd = f"kill {int(pid)}"
        return _run(cmd, confirmed=confirmed)

    tools = [
        Tool(name="execute_command", permission=PermissionLevel.SENSITIVE,
             handler=execute_command, params={"command": "str"},
             description="Run a shell command via ExecutionBroker"),
        Tool(name="execute_script", permission=PermissionLevel.SENSITIVE,
             handler=execute_script, params={"path": "str"}),
        Tool(name="install_dependency", permission=PermissionLevel.DEVELOP,
             handler=install_dependency, params={"manager": "str", "package": "str"}),
        Tool(name="inspect_process", permission=PermissionLevel.READ,
             handler=inspect_process),
        Tool(name="inspect_logs", permission=PermissionLevel.READ,
             handler=inspect_logs, params={"path": "str"}),
        Tool(name="start_development_server", permission=PermissionLevel.SENSITIVE,
             handler=start_dev_server, params={"command": "str"}),
        Tool(name="stop_development_server", permission=PermissionLevel.SENSITIVE,
             handler=stop_dev_server, params={"pid": "int"}),
    ]
    for t in tools:
        registry.register(t)
    return tools


def register_file_tools(registry: ToolRegistry, files, *, project_ctx=None) -> List[Tool]:
    """Register file-oriented tools backed by ``SandboxedFiles``."""
    from .filetools import SandboxedFiles  # noqa: F401 (type hint)

    tools = [
        Tool(name="read_file", permission=PermissionLevel.READ,
             handler=lambda path: files.read_file(path),
             params={"path": "str"}),
        Tool(name="write_file", permission=PermissionLevel.DEVELOP,
             handler=lambda path, content: files.write_file(path, content),
             params={"path": "str", "content": "str"}),
        Tool(name="edit_file", permission=PermissionLevel.DEVELOP,
             handler=lambda path, old, new, count=1: files.edit_file(path, old, new, count=count),
             params={"path": "str", "old": "str", "new": "str"}),
        Tool(name="delete_file", permission=PermissionLevel.SENSITIVE,
             handler=lambda path: files.delete_file(path) or True,
             params={"path": "str"}),
        Tool(name="list_directory", permission=PermissionLevel.READ,
             handler=lambda path=".": files.list_directory(path)),
        Tool(name="search_files", permission=PermissionLevel.READ,
             handler=lambda pattern, start=".": files.search_files(pattern, start=start),
             params={"pattern": "str"}),
        Tool(name="search_content", permission=PermissionLevel.READ,
             handler=lambda regex, start=".": files.search_content(regex, start=start),
             params={"regex": "str"}),
        Tool(name="create_directory", permission=PermissionLevel.DEVELOP,
             handler=lambda path: files.create_directory(path) or True,
             params={"path": "str"}),
        Tool(name="move_file", permission=PermissionLevel.DEVELOP,
             handler=lambda src, dst: files.move_file(src, dst) or True,
             params={"src": "str", "dst": "str"}),
        Tool(name="copy_file", permission=PermissionLevel.DEVELOP,
             handler=lambda src, dst: files.copy_file(src, dst) or True,
             params={"src": "str", "dst": "str"}),
    ]
    for t in tools:
        registry.register(t)
    return tools
