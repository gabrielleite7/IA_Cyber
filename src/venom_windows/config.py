"""Configuração runtime da edição Windows.

Diretórios padrão:
  %LOCALAPPDATA%\\VENOM-AI\\
      config.json       — preferências e opções (não-segredo)
      secrets.json      — backup do secret store (file-based, dev-only)
      memory\\venom.db   — SQLite da memória local
      logs\\audit.jsonl  — log do broker
      skills\\            — skills procedimentais exportadas
      cache\\             — caches opcionais (modelos de voz, etc.)

Em plataformas que não são Windows (testes, dev no Linux), usa
``~/.venom-ai/``.
"""
from __future__ import annotations

import json
import os
import platform
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional


def default_root() -> Path:
    if platform.system() == "Windows":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "VENOM-AI"
    return Path.home() / ".venom-ai"


@dataclass
class VoiceConfig:
    enabled: bool = True
    wake_word: str = "venom"
    stt_model: str = "small"          # faster-whisper tag
    tts_voice: str = "pt_BR-faber"    # Piper voice tag
    microphone: Optional[str] = None  # None = default device
    output: Optional[str] = None
    noise_suppression: bool = True
    barge_in: bool = True


@dataclass
class NemotronConfig:
    base_url: str = "https://integrate.api.nvidia.com/v1"
    ultra_model: str = "nvidia/nemotron-3-super-120b"
    super_model: str = "nvidia/nemotron-3-super-49b-fast"
    timeout_s: float = 60.0
    # A chave NUNCA aparece aqui — é lida do SecretStore.


@dataclass
class UIConfig:
    orb_always_on_top: bool = True
    orb_click_through: bool = False
    orb_position: str = "bottom_right"  # bottom_right|bottom_left|center|free
    autostart: bool = False
    takeover_enabled: bool = True


@dataclass
class VenomWindowsConfig:
    root: Path = field(default_factory=default_root)
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    nemotron: NemotronConfig = field(default_factory=NemotronConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    supabase_enabled: bool = False    # offline-first
    telemetry_enabled: bool = False
    locale: str = "pt-BR"

    # Caminhos derivados -------------------------------------------------

    @property
    def config_file(self) -> Path:
        return self.root / "config.json"

    @property
    def memory_db(self) -> Path:
        return self.root / "memory" / "venom.db"

    @property
    def audit_log(self) -> Path:
        return self.root / "logs" / "audit.jsonl"

    @property
    def sandbox_dir(self) -> Path:
        return self.root / "projects"

    @property
    def skills_dir(self) -> Path:
        return self.root / "skills"

    def ensure_dirs(self) -> None:
        for p in (self.root, self.memory_db.parent, self.audit_log.parent,
                  self.sandbox_dir, self.skills_dir, self.root / "cache"):
            p.mkdir(parents=True, exist_ok=True)

    # Persistência -------------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        return {
            "voice": asdict(self.voice),
            "nemotron": asdict(self.nemotron),
            "ui": asdict(self.ui),
            "supabase_enabled": self.supabase_enabled,
            "telemetry_enabled": self.telemetry_enabled,
            "locale": self.locale,
        }

    def save(self) -> None:
        self.ensure_dirs()
        self.config_file.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, root: Optional[Path] = None) -> "VenomWindowsConfig":
        cfg = cls(root=root or default_root())
        cfg.ensure_dirs()
        if cfg.config_file.exists():
            try:
                data = json.loads(cfg.config_file.read_text("utf-8"))
            except (OSError, json.JSONDecodeError):
                data = {}
            if isinstance(data, dict):
                if isinstance(data.get("voice"), dict):
                    cfg.voice = VoiceConfig(**{**asdict(cfg.voice), **data["voice"]})
                if isinstance(data.get("nemotron"), dict):
                    cfg.nemotron = NemotronConfig(**{**asdict(cfg.nemotron), **data["nemotron"]})
                if isinstance(data.get("ui"), dict):
                    cfg.ui = UIConfig(**{**asdict(cfg.ui), **data["ui"]})
                cfg.supabase_enabled = bool(data.get("supabase_enabled", cfg.supabase_enabled))
                cfg.telemetry_enabled = bool(data.get("telemetry_enabled", cfg.telemetry_enabled))
                cfg.locale = str(data.get("locale", cfg.locale))
        return cfg


__all__ = [
    "VenomWindowsConfig",
    "VoiceConfig",
    "NemotronConfig",
    "UIConfig",
    "default_root",
]
