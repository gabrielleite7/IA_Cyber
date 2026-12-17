"""FastAPI server para a edição Windows.

Expõe endpoints consumidos pela UI Tauri:

  GET  /venom/health     — ping / versão / estado de conexão com Nemotron
  POST /venom/chat       — conversa síncrona
  GET  /venom/health/system — system health + janela ativa
  POST /venom/action     — submete ação ao broker
  GET  /venom/prefs      — preferências atuais
  POST /venom/secret     — armazena chave da API (Credential Manager / DPAPI)

FastAPI e pydantic são importados em tempo de módulo mas o *arquivo* não é
importado pelos testes stdlib-only. O workflow do Windows instala essas
dependências antes de empacotar.

Run: ``python -m venom_windows.server --port 8787``
"""
from __future__ import annotations

import argparse
import logging
import os
from typing import Any, Dict, Optional

try:
    from fastapi import FastAPI, HTTPException
    from fastapi.middleware.cors import CORSMiddleware
    from pydantic import BaseModel
    import uvicorn
except ImportError as exc:    # pragma: no cover — reportado ao usuário no runtime
    raise SystemExit(
        "dependências ausentes: instale 'fastapi', 'uvicorn' e 'pydantic'."
    ) from exc

from .broker import ActionRequest
from .config import VenomWindowsConfig
from .credentials import default_store
from .orchestrator import VenomWindowsOrchestrator

log = logging.getLogger("venom.windows")


class ChatIn(BaseModel):
    session_id: str
    text: str


class ActionIn(BaseModel):
    name: str
    args: list[str] = []
    cwd: Optional[str] = None
    reason: Optional[str] = None


class SecretIn(BaseModel):
    name: str
    value: str


def build_app(config: Optional[VenomWindowsConfig] = None) -> FastAPI:
    config = config or VenomWindowsConfig.load()
    config.ensure_dirs()
    orch = VenomWindowsOrchestrator(config=config, model_caller=_make_caller(config))
    store = default_store(local_dir=config.root)

    app = FastAPI(title="VENOM AI — Windows", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:1420", "http://localhost:1420", "tauri://localhost"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/venom/health")
    def health() -> Dict[str, Any]:
        return {
            "ok": True,
            "edition": "windows",
            "version": "0.1.0",
            "nemotron_configured": bool(store.get("nemotron_api_key")),
        }

    @app.post("/venom/chat")
    def chat(req: ChatIn) -> Dict[str, Any]:
        r = orch.chat(req.session_id, req.text)
        return {"text": r.text, "turn_id": r.turn_id, "state": r.state}

    @app.get("/venom/health/system")
    def system() -> Dict[str, Any]:
        return {
            "active_window": orch._safe_active_window(),
            "health": orch._safe_health(),
        }

    @app.post("/venom/action")
    def action(req: ActionIn) -> Dict[str, Any]:
        result = orch.submit_action(ActionRequest(
            name=req.name, args=tuple(req.args), cwd=req.cwd, reason=req.reason,
        ))
        if result.decision.value != "allow":
            return {
                "decision": result.decision.value,
                "reason": result.reason,
                "name": result.name,
            }
        return {
            "decision": result.decision.value,
            "returncode": result.returncode,
            "stdout": result.stdout[:4000],
            "stderr": result.stderr[:4000],
            "duration_ms": result.duration_ms,
        }

    @app.get("/venom/prefs")
    def prefs() -> Dict[str, Any]:
        return orch.preferences()

    @app.post("/venom/secret")
    def secret(req: SecretIn) -> Dict[str, Any]:
        if req.name not in ("nemotron_api_key",):
            raise HTTPException(status_code=400, detail="secret não suportado")
        store.set(req.name, req.value)
        return {"ok": True}

    return app


def _make_caller(config: VenomWindowsConfig):
    """Retorna callable(messages) → str usando ``ultron.venom.models.router``.

    Importa preguiçosamente para não exigir dependências pesadas em testes.
    """
    api_key = default_store(local_dir=config.root).get("nemotron_api_key")
    if not api_key:
        return None
    try:
        from ultron.venom.models import router as venom_router  # type: ignore
    except Exception as exc:
        log.warning("router do venom indisponível: %s", exc)
        return None

    try:
        provider = venom_router.build_default_provider(
            base_url=config.nemotron.base_url,
            api_key=api_key,
            ultra_model=config.nemotron.ultra_model,
            super_model=config.nemotron.super_model,
            timeout_s=config.nemotron.timeout_s,
        )
    except AttributeError:
        # implementation detail may differ — fall back to None.
        return None

    r = venom_router.ModelRouter(provider)   # type: ignore[attr-defined]

    def call(messages):
        resp = r.complete(messages=messages)
        return getattr(resp, "text", str(resp))

    return call


def main() -> None:
    parser = argparse.ArgumentParser(description="VENOM AI — Windows backend")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--log-level", default="info")
    args = parser.parse_args()

    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s %(message)s")
    app = build_app()
    uvicorn.run(app, host=args.host, port=args.port, log_level=args.log_level)


if __name__ == "__main__":
    main()
