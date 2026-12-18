"""FastAPI routes for the VENOM CODE agent.

Registers under the main router. Keeps a process-local orchestrator
registry keyed by ``project_root`` so concurrent sessions don't share
state. All execution still goes through the CODE sandbox and the Kali
Permission Broker.

Mount via :func:`ultron.server.api_routes.include_all_routes`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from ..venom.code import (
    AutonomyLoop,
    CodeEngineer,
    CodeOrchestrator,
    DebuggerAgent,
    EventBus,
    EventKind,
    LoopLimits,
    LoopState,
    PermissionLevel,
    ProjectContext,
    ProjectPlanner,
    Request,
    SandboxedFiles,
    Tool,
    ToolRegistry,
)
from ..venom.code.terminal import register_file_tools


logger = logging.getLogger("venom.code.routes")


router = APIRouter(prefix="/venom/code", tags=["venom-code"])


# --- process-wide session store ------------------------------------------


class _Session:
    """Everything a single code project needs."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.files = SandboxedFiles(root=root)
        self.context = ProjectContext(self.files)
        self.bus = EventBus()
        self.registry = ToolRegistry()
        self.planner = ProjectPlanner()
        self.engineer = CodeEngineer(self.registry)
        self.orchestrator = CodeOrchestrator(
            self.context, self.planner, self.engineer, self.bus,
        )
        self.loop: Optional[AutonomyLoop] = None
        # bootstrap: file tools always available
        register_file_tools(self.registry, self.files)
        # minimal stubs for planner-emitted tool names that have no
        # backing yet; integrators can override via /tool/register
        self._install_stubs()

    def _install_stubs(self) -> None:
        stubs = {
            "inspect_project": lambda: {"ok": True, "fingerprint": self.context.fingerprint().to_dict()},
            "scaffold_python": lambda: {"ok": True},
            "scaffold_ts": lambda: {"ok": True},
            "scaffold_generic": lambda: {"ok": True},
            "write_module": lambda module, content="": {"ok": True, "module": module, "bytes": len(content)},
            "run_tests": lambda: {"ok": True, "note": "stub"},
            "run_app": lambda: {"ok": True, "note": "stub"},
            "install_deps": lambda package="": {"ok": True, "package": package, "note": "stub"},
            "noop": lambda **kw: {"ok": True},
        }
        for name, fn in stubs.items():
            try:
                self.registry.register(Tool(
                    name=name,
                    permission=PermissionLevel.DEVELOP,
                    handler=fn,
                ))
            except ValueError:
                pass


_SESSIONS: Dict[str, _Session] = {}
_LOCK = threading.Lock()


def _get_session(project_root: str) -> _Session:
    root = Path(project_root).resolve()
    key = str(root)
    with _LOCK:
        sess = _SESSIONS.get(key)
        if sess is None:
            sess = _Session(root=root)
            _SESSIONS[key] = sess
    return sess


# ---- request/response models --------------------------------------------


class PlanReqBody(BaseModel):
    project_root: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    run_id: Optional[str] = None


class RunReqBody(BaseModel):
    project_root: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    run_id: Optional[str] = None
    max_iterations: int = 5
    max_wall_clock_s: float = 600.0


class CancelReqBody(BaseModel):
    project_root: str = Field(..., min_length=1)


# ---- endpoints ----------------------------------------------------------


@router.post("/plan")
def plan(body: PlanReqBody) -> Dict[str, Any]:
    try:
        sess = _get_session(body.project_root)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid project_root: {exc!r}")
    plan = sess.orchestrator.plan(Request(text=body.text, run_id=body.run_id or ""))
    return {"plan": plan.to_dict()}


@router.post("/run")
def run(body: RunReqBody) -> Dict[str, Any]:
    try:
        sess = _get_session(body.project_root)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid project_root: {exc!r}")
    loop = AutonomyLoop(
        sess.orchestrator,
        DebuggerAgent(),
        sess.bus,
        limits=LoopLimits(
            max_iterations=body.max_iterations,
            max_wall_clock_s=body.max_wall_clock_s,
        ),
    )
    sess.loop = loop
    report = loop.run(Request(text=body.text, run_id=body.run_id or ""))
    return {
        "run_id": report.run_id,
        "state": loop.state.value,
        "ok": report.ok,
        "aborted": report.aborted,
        "message": report.message,
        "plan": report.plan.to_dict(),
        "completed_steps": report.completed_steps,
        "failed_steps": report.failed_steps,
    }


@router.post("/cancel")
def cancel(body: CancelReqBody) -> Dict[str, Any]:
    sess = _SESSIONS.get(str(Path(body.project_root).resolve()))
    if sess is None or sess.loop is None:
        raise HTTPException(status_code=404, detail="no active loop for project")
    sess.loop.cancel()
    return {"ok": True, "state": sess.loop.state.value}


@router.get("/events")
def events(project_root: str, run_id: Optional[str] = None) -> Dict[str, Any]:
    sess = _SESSIONS.get(str(Path(project_root).resolve()))
    if sess is None:
        return {"events": []}
    history = sess.bus.history(run_id=run_id)
    return {
        "events": [
            {"kind": e.kind.value, "at": e.at, "payload": e.payload, "run_id": e.run_id}
            for e in history
        ],
    }


# ---- websocket -----------------------------------------------------------


@router.websocket("/ws")
async def events_ws(websocket: WebSocket, project_root: str) -> None:
    await websocket.accept()
    try:
        sess = _get_session(project_root)
    except Exception as exc:
        await websocket.close(code=1008)
        logger.warning("ws rejected: %r", exc)
        return

    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_event_loop()

    def push(event) -> None:
        # called from any thread; marshal into the asyncio loop
        loop.call_soon_threadsafe(queue.put_nowait, event)

    unsubscribe = sess.bus.subscribe(push)
    try:
        while True:
            event = await queue.get()
            await websocket.send_text(json.dumps({
                "kind": event.kind.value,
                "at": event.at,
                "payload": event.payload,
                "run_id": event.run_id,
            }))
    except WebSocketDisconnect:
        pass
    finally:
        unsubscribe()
