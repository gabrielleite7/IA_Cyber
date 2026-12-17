"""Orquestrador da edição Windows.

Faz a cola entre as peças Windows-locais (memória SQLite, broker, voz,
contexto) e os módulos compartilhados do ``ultron.venom`` (modelos,
VCOS, código, frontier). Esse orquestrador é o *ponto único* onde a
edição Windows difere da edição Kali:

  - sem agentes kali (pentest/red/blue team removidos do roteamento)
  - memória sempre local (SQLite) com Supabase como opcional
  - broker Windows (não o broker Linux)

Importações dos módulos compartilhados são LAZY: o módulo carrega mesmo
sem as dependências pesadas instaladas (FastAPI/requests), para que o
teste stdlib-only passe em qualquer OS.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .broker import (
    ActionRequest,
    ActionResult,
    BrokerConfig,
    WindowsActionRegistry,
    WindowsExecutionBroker,
)
from .config import VenomWindowsConfig
from .context import ActiveWindow, SystemHealth, get_active_window, system_health
from .storage import LocalMemory


@dataclass
class ChatTurn:
    role: str
    content: str
    at: float = field(default_factory=time.time)


@dataclass
class ChatResponse:
    text: str
    turn_id: str
    state: Dict[str, Any] = field(default_factory=dict)


class VenomWindowsOrchestrator:
    """Ponto de entrada da edição Windows."""

    SYSTEM_PROMPT_HEADER = (
        "Você é o VENOM AI (Edição Windows), um assistente pessoal inteligente "
        "em português brasileiro. Converse de forma natural, carismática e "
        "didática. Você tem presença no desktop e pode observar contexto, "
        "controlar tarefas autorizadas e desenvolver projetos. Nunca alegue "
        "consciência real."
    )

    def __init__(
        self,
        config: Optional[VenomWindowsConfig] = None,
        memory: Optional[LocalMemory] = None,
        broker: Optional[WindowsExecutionBroker] = None,
        model_caller: Optional[Any] = None,   # callable(messages) -> str; se None → eco
    ) -> None:
        self.config = config or VenomWindowsConfig.load()
        self.config.ensure_dirs()
        self.memory = memory or LocalMemory(self.config.memory_db)
        self.broker = broker or self._default_broker()
        self._caller = model_caller

    def _default_broker(self) -> WindowsExecutionBroker:
        registry = WindowsActionRegistry()
        bconfig = BrokerConfig(
            audit_path=self.config.audit_log,
            sandbox_root=self.config.sandbox_dir,
            dry_run=False,
        )
        return WindowsExecutionBroker(registry, bconfig)

    # ------------------------------------------------------------------
    # Conversação
    # ------------------------------------------------------------------

    def chat(self, session_id: str, user_text: str) -> ChatResponse:
        user_text = (user_text or "").strip()
        if not user_text:
            return ChatResponse(text="", turn_id="", state={"error": "empty_input"})

        recent = self.memory.recent_turns(session_id, limit=10)
        messages = [{"role": "system", "content": self.SYSTEM_PROMPT_HEADER}]
        for turn in recent:
            messages.append({"role": turn.role, "content": turn.content})
        messages.append({"role": "user", "content": user_text})

        self.memory.append_turn(session_id, "user", user_text)

        reply = self._call_model(messages)
        turn_id = self.memory.append_turn(session_id, "assistant", reply)
        state = {
            "emotional": self._emotional_from(reply),
            "active_window": self._safe_active_window(),
            "health": self._safe_health(),
        }
        return ChatResponse(text=reply, turn_id=turn_id, state=state)

    def _call_model(self, messages: List[Dict[str, Any]]) -> str:
        if self._caller is None:
            # Eco didático — útil em ambiente sem chave Nemotron.
            last = messages[-1]["content"]
            return (
                "VENOM (offline): recebi \"" + last[:200] + "\". "
                "Configure a chave NVIDIA Nemotron em Configurações → API para "
                "respostas reais."
            )
        return self._caller(messages)

    def _emotional_from(self, text: str) -> str:
        t = text.lower()
        if any(k in t for k in ("erro", "falha", "problema")):
            return "concerned"
        if any(k in t for k in ("ótimo", "sucesso", "pronto", "feito")):
            return "satisfied"
        if any(k in t for k in ("vamos", "pensando", "analisando")):
            return "focused"
        if "?" in text:
            return "curious"
        return "analytical"

    # ------------------------------------------------------------------
    # Perception & action
    # ------------------------------------------------------------------

    def active_window(self) -> Optional[ActiveWindow]:
        return get_active_window()

    def health(self) -> SystemHealth:
        return system_health()

    def submit_action(self, request: ActionRequest) -> ActionResult:
        return self.broker.submit(request)

    # ------------------------------------------------------------------
    # Memory helpers exposed to the UI.
    # ------------------------------------------------------------------

    def remember(self, topic: str, value: Any, source: Optional[str] = None) -> str:
        return self.memory.remember_fact(topic, value, source)

    def forget(self, fact_id: str) -> bool:
        return self.memory.forget_fact(fact_id)

    def preferences(self) -> Dict[str, Any]:
        return {
            "locale": self.config.locale,
            "voice": self.config.voice.__dict__,
            "ui": self.config.ui.__dict__,
            "supabase_enabled": self.config.supabase_enabled,
        }

    # ------------------------------------------------------------------

    def _safe_active_window(self) -> Optional[Dict[str, Any]]:
        try:
            w = self.active_window()
        except Exception:
            return None
        if w is None:
            return None
        return {"process": w.process_name, "title": w.title, "profile": w.activity_profile}

    def _safe_health(self) -> Dict[str, Any]:
        try:
            h = self.health()
        except Exception:
            return {}
        return {
            "cpu": h.cpu_percent,
            "ram_used_mb": h.ram_used_mb,
            "ram_total_mb": h.ram_total_mb,
            "disk_free_gb": h.disk_free_gb,
            "gpu": h.gpu,
        }


__all__ = ["VenomWindowsOrchestrator", "ChatResponse", "ChatTurn"]
