"""FastAPI routes for the VENOM Linux control layer ("JARVIS").

Read endpoints (capabilities, screenshot, read-text, locate) are safe. Any
actuation requires an explicit opt-in: single actions need ``confirmed=true``,
and the autonomous pilot takes an ``autonomy`` dial where SENSITIVE steps
(submit/pay/delete/…) only run under ``act_all`` — never by default.

Everything degrades cleanly when there is no graphical session: the control
backend reports what is missing instead of crashing.
"""

from __future__ import annotations

import base64
import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger("venom.control.routes")


class ActuateRequest(BaseModel):
    kind: str = Field(..., description="move|click|double|right|type|press|scroll|open")
    text: str = ""                 # for type/open/press/scroll
    x: int | None = None
    y: int | None = None
    target: str | None = None      # locate-by-text before clicking
    confirmed: bool = False


class LocateRequest(BaseModel):
    target: str = Field(..., min_length=1)


class PilotRequest(BaseModel):
    goal: str = Field(..., min_length=1)
    max_steps: int = 20
    autonomy: str = "act_non_sensitive"   # observe | act_non_sensitive | act_all
    model: str | None = None


def create_venom_control_router() -> APIRouter:
    router = APIRouter(prefix="/venom/control", tags=["venom-control"])

    @router.get("/capabilities")
    def capabilities() -> dict[str, Any]:
        from ultron.venom.control.backend import capabilities as cap

        c = cap()
        return {
            "session": c.session,
            "screen_backend": c.screen_backend,
            "input_backend": c.input_backend,
            "ocr": c.ocr,
            "can_see": c.can_see,
            "can_act": c.can_act,
            "notes": c.notes,
        }

    @router.post("/screenshot")
    def screenshot() -> dict[str, Any]:
        from ultron.venom.control.backend import ControlUnavailable, grab_screen

        try:
            png, (w, h) = grab_screen()
        except ControlUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"width": w, "height": h, "png_base64": base64.b64encode(png).decode("ascii")}

    @router.get("/read")
    def read_text() -> dict[str, Any]:
        from ultron.venom.control.backend import ControlUnavailable, grab_screen
        from ultron.venom.control.locate import read_screen_text

        try:
            png, _ = grab_screen()
            return {"text": read_screen_text(png)}
        except ControlUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @router.post("/locate")
    def locate(req: LocateRequest) -> dict[str, Any]:
        from ultron.venom.control.backend import ControlUnavailable, grab_screen
        from ultron.venom.control.locate import locate_text

        try:
            png, _ = grab_screen()
            matches = locate_text(png, req.target)
        except ControlUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {
            "matches": [
                {"text": m.text, "center": list(m.center), "conf": m.conf}
                for m in matches[:10]
            ]
        }

    @router.post("/actuate")
    def actuate(req: ActuateRequest) -> dict[str, Any]:
        """Perform ONE low-level action. Requires confirmed=true; sensitive
        text (submit/pay/delete/…) is rejected without confirmation."""
        from ultron.venom.control import backend
        from ultron.venom.control.actions import ActionRisk, classify_action, parse_action
        from ultron.venom.control.backend import ControlUnavailable

        # Risk check on the described action.
        probe = parse_action(f"{req.kind} {req.target or req.text}".strip())
        risk = classify_action(probe) if probe else ActionRisk.STATE_CHANGING
        if not req.confirmed:
            raise HTTPException(
                status_code=428,
                detail=f"Acao '{req.kind}' (risco {risk.value}) exige confirmed=true.",
            )

        try:
            note = _do_actuate(backend, req)
        except ControlUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}") from exc
        return {"ok": True, "risk": risk.value, "note": note}

    @router.post("/pilot")
    def pilot(req: PilotRequest) -> dict[str, Any]:
        """Run the autonomous JARVIS loop. autonomy: observe (no acting),
        act_non_sensitive (default; blocks submit/pay/delete), act_all."""
        from ultron.venom.control.actions import ActionRisk
        from ultron.venom.control.integration import build_pilot_decider
        from ultron.venom.control.pilot import PilotSession, RealActuator

        if req.autonomy not in {"observe", "act_non_sensitive", "act_all"}:
            raise HTTPException(status_code=422, detail="autonomy invalido.")

        if req.autonomy == "observe":
            confirm = lambda a, r: False  # noqa: E731 - nothing actuates
        elif req.autonomy == "act_all":
            confirm = lambda a, r: True   # noqa: E731 - caller takes responsibility
        else:
            confirm = lambda a, r: r is not ActionRisk.SENSITIVE  # noqa: E731

        try:
            decider = build_pilot_decider(model=req.model)
        except Exception as exc:  # engine unavailable
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        session = PilotSession(
            decide=decider,
            confirm=confirm,
            actuator=RealActuator(),
            require_confirmation=True,
            max_steps=max(1, min(req.max_steps, 50)),
        )
        try:
            steps = session.run(req.goal)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=503, detail=f"{type(exc).__name__}: {exc}") from exc
        return {
            "autonomy": req.autonomy,
            "steps": [
                {"index": s.index, "verb": s.verb, "arg": s.arg, "risk": s.risk.value,
                 "status": s.status, "note": s.note}
                for s in steps
            ],
        }

    return router


def _do_actuate(backend, req: "ActuateRequest") -> str:
    kind = req.kind.lower()
    x, y = req.x, req.y
    if req.target and kind in {"click", "double", "right"}:
        from ultron.venom.control.locate import find_best

        png, _ = backend.grab_screen()
        m = find_best(png, req.target)
        if not m:
            return f"alvo '{req.target}' nao encontrado"
        x, y = m.center
    if kind == "move":
        backend.move(x, y)
        return f"movi para {x},{y}"
    if kind in {"click", "double", "right"}:
        backend.click(x, y, button="right" if kind == "right" else "left", clicks=2 if kind == "double" else 1)
        return f"{kind} em {x},{y}"
    if kind == "type":
        backend.type_text(req.text)
        return f"digitei {len(req.text)} caracteres"
    if kind == "press":
        backend.press(req.text)
        return f"pressionei {req.text}"
    if kind == "scroll":
        amt = int(req.text) if req.text.lstrip("-").isdigit() else -5
        backend.scroll(amt)
        return f"scroll {amt}"
    if kind == "open":
        import subprocess

        subprocess.run(["xdg-open", req.text], check=False, timeout=10)
        return f"abri {req.text}"
    raise ValueError(f"kind desconhecido: {kind}")
