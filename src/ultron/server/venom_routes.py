"""FastAPI routes for the VENOM cybersecurity layer.

Everything here is additive and defensive: the VENOM package is stdlib-only
and imported lazily, the Nemotron engine is built on demand and returns a
clean 503 (pt-BR) when the backend/key is missing, and the execution broker
NEVER runs a command from an HTTP call unless the caller explicitly sets
``confirmed=true`` — anything requiring confirmation is otherwise only
classified, never executed.

Mounted by :func:`ultron.server.api_routes.include_all_routes`.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

logger = logging.getLogger("venom.routes")


# --------------------------------------------------------------------------
# Request models
# --------------------------------------------------------------------------
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    agent: str | None = None          # force an agent role, e.g. "blue_team"
    session_id: str | None = None


class CommandRequest(BaseModel):
    command: str = Field(..., min_length=1)
    confirmed: bool = False
    session_id: str | None = None


class AnalyzeRequest(BaseModel):
    command: str = Field(..., min_length=1)
    output: str = ""
    exit_code: int | None = None


class FindingIn(BaseModel):
    title: str
    severity: str = "Informativa"
    verified: bool = False
    description: str = ""
    evidence: str = ""
    technical_impact: str = ""
    remediation: str = ""


class ReportRequest(BaseModel):
    title: str
    scope: str
    tools: list[str] = Field(default_factory=list)
    findings: list[FindingIn] = Field(default_factory=list)
    session_id: str | None = None   # when set + memory on, findings are persisted


class SessionRequest(BaseModel):
    title: str = ""
    operator: str = ""
    scope: str = ""


# --------------------------------------------------------------------------
# Lazy singletons
# --------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _orchestrator() -> Any:
    """Build the Nemotron-backed orchestrator once. Raises on unavailability."""
    from ultron.venom.integration import build_orchestrator

    return build_orchestrator()


@lru_cache(maxsize=1)
def _memory() -> Any:
    from ultron.venom.memory import load_memory

    return load_memory()


@lru_cache(maxsize=1)
def _vcos() -> Any:
    """Build the VCOS coordinator once (VENOM Cognitive Operating System).

    Reuses the shared orchestrator and memory singletons so routes and VCOS
    see the same state. Raises if the engine is unavailable; the ``/chat``
    route surfaces that as a clean 503.
    """
    from ultron.venom.vcos import VenomCore

    return VenomCore(orchestrator=_orchestrator(), memory=_memory())


# Holds the process-wide fallback session id, created lazily on first use so
# chats/commands without an explicit session_id still group under one session.
_DEFAULT_SESSION: dict[str, str | None] = {"id": None}


def _ensure_session(explicit: str | None) -> str | None:
    """Return the session id to attach memory rows to.

    Uses the caller's explicit id when given; otherwise lazily creates (once)
    a default session. Returns None when memory is disabled.
    """
    if explicit:
        return explicit
    mem = _memory()
    if not mem.enabled:
        return None
    if _DEFAULT_SESSION["id"] is None:
        _DEFAULT_SESSION["id"] = mem.start_session(
            title="Sessao VENOM (automatica)", scope="default"
        )
    return _DEFAULT_SESSION["id"]


def _role_from_str(name: str | None):
    if not name:
        return None
    from ultron.venom.agents.roles import AgentRole

    try:
        return AgentRole(name)
    except ValueError:
        # accept names too (e.g. "Blue Team")
        for role in AgentRole:
            if role.name.lower() == name.strip().lower().replace(" ", "_"):
                return role
    return None


# --------------------------------------------------------------------------
# Router
# --------------------------------------------------------------------------
def create_venom_router() -> APIRouter:
    router = APIRouter(prefix="/venom", tags=["venom"])

    @router.get("/health")
    def health() -> dict[str, Any]:
        from ultron.venom.kali.tools import all_tools

        engine_ok = True
        engine_detail = "pronto"
        try:
            _orchestrator()
        except Exception as exc:  # noqa: BLE001
            engine_ok = False
            engine_detail = str(exc)
        return {
            "status": "ok",
            "product": "VENOM AI",
            "language": "pt-BR",
            "engine_available": engine_ok,
            "engine_detail": engine_detail,
            "memory_enabled": _memory().enabled,
            "tools_known": len(all_tools()),
        }

    @router.get("/orb/states")
    def orb_states() -> dict[str, Any]:
        """Return the catalogue of orb visual states keyed by VCOS EmotionalState.

        The frontend reads this so backend and renderer agree on a single
        source of truth for rotation/deformation/tentacles/hue/pulse per
        state. Defined in ``ultron.venom.orb_states``.
        """
        from ultron.venom.orb_states import orb_catalogue

        return {"states": orb_catalogue()}

    @router.get("/agents")
    def agents() -> dict[str, Any]:
        from ultron.venom.agents.roles import AGENTS, AgentRole

        return {
            "agents": [
                {"role": role.value, "name": spec.name, "description": spec.description}
                for role, spec in AGENTS.items()
                if role is not AgentRole.ORCHESTRATOR
            ]
        }

    @router.get("/tools")
    def tools() -> dict[str, Any]:
        from ultron.venom.kali.tools import all_tools

        return {
            "tools": [
                {
                    "name": t.name,
                    "category": t.category.value,
                    "risk": t.default_risk.value,
                    "purpose": t.purpose,
                    "authorized_only": t.authorized_only,
                }
                for t in all_tools()
            ]
        }

    @router.get("/tools/{name}")
    def tool_detail(name: str) -> dict[str, Any]:
        from ultron.venom.kali.tools import get_tool

        t = get_tool(name)
        if t is None:
            raise HTTPException(status_code=404, detail=f"Ferramenta '{name}' desconhecida.")
        return {
            "name": t.name,
            "category": t.category.value,
            "risk": t.default_risk.value,
            "purpose": t.purpose,
            "common_params": t.common_params,
            "output_meaning": t.output_meaning,
            "limitations": t.limitations,
            "next_steps": t.next_steps,
            "authorized_only": t.authorized_only,
        }

    @router.post("/chat")
    def chat(req: ChatRequest) -> dict[str, Any]:
        """Converse with VENOM through VCOS (recall-aware, memory-persisted).

        VCOS handles recall, agent routing, prompt composition and memory
        persistence in one place; the legacy orchestrator-only response
        fields (``agent``, ``agent_name``, ``routed_by``, ``content``,
        ``session_id``) are preserved, and new fields (``state``,
        ``recalled_turns``, ``memory_used``) describe the cognitive layer.
        """
        try:
            core = _vcos()
        except Exception as exc:  # noqa: BLE001 - surface as clean 503
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        turn = core.chat(
            req.message,
            session_id=req.session_id,
            force=_role_from_str(req.agent),
        )
        return {
            "agent": turn.reply.role.value,
            "agent_name": turn.reply.agent_name,
            "routed_by": turn.reply.routed_by,
            "content": turn.reply.text,
            "session_id": turn.session_id,
            "state": turn.state.value,
            "recalled_turns": turn.recalled_turns,
            "memory_used": turn.memory_used,
        }

    @router.post("/chat/stream")
    async def chat_stream(req: ChatRequest) -> StreamingResponse:
        """Stream the reply token-by-token as Server-Sent Events.

        First SSE frame carries routing metadata (``{"meta": {...}}``), then
        one ``{"delta": "..."}`` frame per token, and a final ``{"done": ...}``
        frame. The user message and the full assembled reply are persisted to
        memory once the stream completes. First token typically arrives in
        well under a second (vs the whole answer for ``/venom/chat``).
        """
        try:
            orch = _orchestrator()
        except Exception as exc:  # noqa: BLE001 - surface as clean 503
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        routed = orch.route_only(req.message, force=_role_from_str(req.agent))
        mem = _memory()
        session_id = _ensure_session(req.session_id)
        if mem.enabled:
            mem.log_message(
                session_id=session_id, role="user", agent="", content=req.message
            )

        async def _events() -> Any:
            meta = {
                "agent": routed.role.value,
                "agent_name": routed.agent_name,
                "session_id": session_id,
            }
            yield f"data: {json.dumps({'meta': meta})}\n\n"
            chunks: list[str] = []
            try:
                async for delta in orch.stream_handle(
                    req.message, force=_role_from_str(req.agent)
                ):
                    chunks.append(delta)
                    yield f"data: {json.dumps({'delta': delta})}\n\n"
            except Exception as exc:  # noqa: BLE001 - report mid-stream, keep SSE valid
                logger.warning("venom chat stream failed: %s", exc)
                yield f"data: {json.dumps({'error': str(exc)})}\n\n"
            full = "".join(chunks)
            if mem.enabled and full:
                mem.log_message(
                    session_id=session_id,
                    role="assistant",
                    agent=routed.role.value,
                    content=full,
                )
            yield f"data: {json.dumps({'done': True})}\n\n"

        return StreamingResponse(
            _events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @router.post("/broker/check")
    def broker_check(req: CommandRequest) -> dict[str, Any]:
        from ultron.venom.kali.broker import classify

        cls = classify(req.command)
        return {
            "command": cls.command,
            "binary": cls.binary,
            "risk": cls.risk.value,
            "requires_confirmation": cls.requires_confirmation,
            "tool_known": cls.tool_known,
            "reasons": cls.reasons,
        }

    @router.post("/broker/run")
    def broker_run(req: CommandRequest) -> dict[str, Any]:
        """Gate and (only when explicitly confirmed) execute a command.

        Safety: when ``confirmed`` is false this performs a policy check only
        (dry run) and executes nothing. AI-generated commands must never reach
        this endpoint with ``confirmed=true`` without a human saying so.
        """
        from ultron.venom.kali.broker import (
            AuthorizationRequired,
            CommandRejected,
            ExecutionBroker,
            _redact,
            classify,
        )

        mem = _memory()
        session_id = _ensure_session(req.session_id)
        cls = classify(req.command)
        redacted = _redact(req.command)

        def _log(event: str, exit_code: int | None = None) -> None:
            if mem.enabled:
                mem.log_command(
                    session_id=session_id,
                    command=redacted,
                    risk=cls.risk.value,
                    event=event,
                    exit_code=exit_code,
                )

        broker = ExecutionBroker(require_confirmation=True)
        try:
            # Never execute unless the human explicitly confirmed this command.
            result = broker.run(
                req.command, confirmed=req.confirmed, dry_run=not req.confirmed
            )
        except CommandRejected as exc:
            _log("rejected")
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except AuthorizationRequired as exc:
            _log("needs_confirmation")
            raise HTTPException(status_code=428, detail=str(exc)) from exc

        _log("exec_done" if req.confirmed else "dry_run", exit_code=result.exit_code)
        return {
            "executed": req.confirmed,
            "command": result.command,
            "exit_code": result.exit_code,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "duration_s": result.duration_s,
            "timed_out": result.timed_out,
        }

    @router.post("/analyze")
    def analyze(req: AnalyzeRequest) -> dict[str, Any]:
        from ultron.venom.kali.analysis import analyze as run_analyze
        from ultron.venom.kali.observer import CommandState, ObservedCommand

        state = CommandState.COMPLETED if req.exit_code == 0 else CommandState.FAILED
        if req.exit_code is None:
            state = CommandState.COMPLETED
        cmd = ObservedCommand(
            command=req.command,
            state=state,
            output=req.output,
            exit_code=req.exit_code,
        )
        a = run_analyze(cmd)
        return {
            "summary": a.summary,
            "tool_explanation": a.tool_explanation,
            "output_reading": a.output_reading,
            "error_diagnosis": a.error_diagnosis,
            "next_steps": a.next_steps,
        }

    @router.post("/report")
    def report(req: ReportRequest) -> dict[str, Any]:
        from ultron.venom.reports.engine import Finding, Report, Severity

        def _sev(name: str) -> Severity:
            for s in Severity:
                if s.value.lower() == name.strip().lower():
                    return s
            return Severity.INFORMATIVA

        rpt = Report(title=req.title, scope=req.scope, tools=list(req.tools))
        mem = _memory()
        session_id = _ensure_session(req.session_id) if req.session_id else None
        persisted = 0
        for f in req.findings:
            rpt.add_finding(
                Finding(
                    title=f.title,
                    severity=_sev(f.severity),
                    verified=f.verified,
                    description=f.description,
                    evidence=f.evidence,
                    technical_impact=f.technical_impact,
                    remediation=f.remediation,
                )
            )
            if mem.enabled and session_id:
                mem.log_finding(
                    session_id=session_id,
                    title=f.title,
                    severity=_sev(f.severity).value,
                    verified=f.verified,
                    description=f.description,
                    evidence=f.evidence,
                )
                persisted += 1
        return {"markdown": rpt.to_markdown(), "session_id": session_id, "persisted_findings": persisted}

    @router.get("/sessions")
    def list_sessions() -> dict[str, Any]:
        mem = _memory()
        if not mem.enabled:
            return {"enabled": False, "sessions": []}
        return {"enabled": True, "sessions": mem.recent_sessions()}

    @router.post("/sessions")
    def create_session(req: SessionRequest) -> dict[str, Any]:
        mem = _memory()
        if not mem.enabled:
            raise HTTPException(
                status_code=503,
                detail="Memoria Supabase nao configurada (VENOM_SUPABASE_URL/KEY).",
            )
        sid = mem.start_session(title=req.title, operator=req.operator, scope=req.scope)
        return {"session_id": sid}

    @router.get("/sessions/{session_id}/messages")
    def session_messages(session_id: str) -> dict[str, Any]:
        mem = _memory()
        if not mem.enabled:
            return {"enabled": False, "messages": []}
        return {"enabled": True, "messages": mem.session_messages(session_id)}

    @router.get("/sessions/{session_id}/findings")
    def session_findings(session_id: str) -> dict[str, Any]:
        mem = _memory()
        if not mem.enabled:
            return {"enabled": False, "findings": []}
        return {"enabled": True, "findings": mem.session_findings(session_id)}

    return router
