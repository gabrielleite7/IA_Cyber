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

import logging
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, HTTPException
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
        try:
            orch = _orchestrator()
        except Exception as exc:  # noqa: BLE001 - surface as clean 503
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        reply = orch.handle(req.message, force=_role_from_str(req.agent))

        mem = _memory()
        if mem.enabled:
            mem.log_message(
                session_id=req.session_id, role="user", agent="", content=req.message
            )
            mem.log_message(
                session_id=req.session_id,
                role="assistant",
                agent=reply.role.value,
                content=reply.text,
            )
        return {
            "agent": reply.role.value,
            "agent_name": reply.agent_name,
            "routed_by": reply.routed_by,
            "content": reply.text,
        }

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
        )

        broker = ExecutionBroker(require_confirmation=True)
        try:
            # Never execute unless the human explicitly confirmed this command.
            result = broker.run(
                req.command, confirmed=req.confirmed, dry_run=not req.confirmed
            )
        except CommandRejected as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except AuthorizationRequired as exc:
            raise HTTPException(status_code=428, detail=str(exc)) from exc

        mem = _memory()
        if mem.enabled and req.confirmed:
            from ultron.venom.kali.broker import _redact  # noqa: PLC0415

            mem.log_command(
                session_id=req.session_id,
                command=_redact(req.command),
                risk="",
                event="exec_done",
                exit_code=result.exit_code,
            )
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
        return {"markdown": rpt.to_markdown()}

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

    return router
