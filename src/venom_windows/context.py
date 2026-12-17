"""Windows Desktop Intelligence — percepção contextual.

Lê, mediante permissões configuráveis, estado leve do SO:
  - janela / processo em primeiro plano (via ``ctypes.windll.user32`` no Windows)
  - lista de processos top-N por CPU/RAM (psutil quando disponível)
  - caminho de trabalho de um projeto conhecido (VS Code abriu? qual pasta?)
  - métricas de sistema básicas

Em plataformas não-Windows (testes, dev no Linux), as chamadas retornam
objetos "vazios" sem levantar — a mesma API roda em qualquer lugar.

Privacidade: existe uma denylist de executáveis cujo título de janela é
descartado (navegadores em modo privado, gerenciadores de senha, apps
bancários). O default já bloqueia uma lista conservadora.
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple


DEFAULT_PRIVACY_DENYLIST: Set[str] = {
    # Lower-case executable basenames cujos títulos são descartados.
    "keepass.exe", "keepassxc.exe", "1password.exe", "bitwarden.exe",
    "lastpass.exe", "banco", "nubank.exe", "itau.exe", "bb.exe",
    "privatebrowsing.exe",
}


ACTIVITY_PROFILES: List[Tuple[str, Set[str]]] = [
    ("development", {"code.exe", "idea64.exe", "pycharm64.exe", "devenv.exe", "windowsterminal.exe"}),
    ("data_analysis", {"excel.exe", "powerbidesktop.exe"}),
    ("writing", {"winword.exe", "notion.exe", "obsidian.exe"}),
    ("presentation", {"powerpnt.exe"}),
    ("gaming", {"steam.exe", "epicgameslauncher.exe", "battle.net.exe", "riotclientux.exe"}),
    ("browsing", {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"}),
    ("communication", {"slack.exe", "teams.exe", "discord.exe", "whatsapp.exe"}),
]


@dataclass
class ActiveWindow:
    pid: Optional[int]
    process_name: str
    title: str                 # já redigido conforme privacidade
    activity_profile: str      # ex: "development", "unknown"


@dataclass
class ProcessInfo:
    pid: int
    name: str
    cpu_percent: float
    rss_mb: float


@dataclass
class SystemHealth:
    cpu_percent: float
    ram_used_mb: float
    ram_total_mb: float
    disk_free_gb: float
    disk_total_gb: float
    gpu: Optional[Dict[str, float]] = None   # name, mem_used_mb, mem_total_mb
    at: float = field(default_factory=time.time)


# ---------------------------------------------------------------------------
# Active window detection.
# ---------------------------------------------------------------------------


def _activity_profile(process_name: str) -> str:
    n = process_name.lower()
    for name, apps in ACTIVITY_PROFILES:
        if n in apps:
            return name
    return "unknown"


def _redact_title(process_name: str, title: str, denylist: Set[str]) -> str:
    if process_name.lower() in denylist:
        return "[redigido por privacidade]"
    # redação de padrões comuns: ocultação de tokens, chaves, "senha:..."
    title = re.sub(r"(?i)(password|senha|token|api[_-]?key|chave)\s*[:=]\s*\S+",
                   r"\1: ***", title)
    return title


def get_active_window(denylist: Optional[Set[str]] = None) -> Optional[ActiveWindow]:
    """Janela em primeiro plano, com título redigido conforme política.

    Retorna ``None`` fora do Windows ou se não for possível ler.
    """
    denylist = denylist or DEFAULT_PRIVACY_DENYLIST
    if platform.system() != "Windows":
        return None
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return None
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value or ""
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = ""
        if pid.value:
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if h:
                try:
                    buf2 = ctypes.create_unicode_buffer(512)
                    psapi.GetModuleBaseNameW(h, None, buf2, 512)
                    proc_name = buf2.value or ""
                finally:
                    kernel32.CloseHandle(h)
        return ActiveWindow(
            pid=pid.value or None,
            process_name=proc_name,
            title=_redact_title(proc_name, title, denylist),
            activity_profile=_activity_profile(proc_name),
        )
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Top processes — psutil is optional.
# ---------------------------------------------------------------------------


def top_processes(n: int = 5) -> List[ProcessInfo]:
    try:
        import psutil  # type: ignore
    except ImportError:
        return []
    out: List[ProcessInfo] = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
        try:
            info = p.info
            mem = info["memory_info"]
            out.append(ProcessInfo(
                pid=info["pid"],
                name=info["name"] or "",
                cpu_percent=float(info["cpu_percent"] or 0.0),
                rss_mb=mem.rss / (1024 * 1024) if mem else 0.0,
            ))
        except Exception:
            continue
    out.sort(key=lambda p: p.cpu_percent, reverse=True)
    return out[:n]


# ---------------------------------------------------------------------------
# System health.
# ---------------------------------------------------------------------------


def system_health(disk_path: Optional[str] = None) -> SystemHealth:
    cpu = 0.0
    ram_used = 0.0
    ram_total = 0.0
    try:
        import psutil  # type: ignore
        cpu = float(psutil.cpu_percent(interval=None))
        vm = psutil.virtual_memory()
        ram_used = (vm.total - vm.available) / (1024 * 1024)
        ram_total = vm.total / (1024 * 1024)
    except ImportError:
        pass

    disk_path = disk_path or (os.environ.get("SystemDrive", "C:\\") if platform.system() == "Windows" else "/")
    disk_free_gb = 0.0
    disk_total_gb = 0.0
    try:
        usage = shutil.disk_usage(disk_path)
        disk_free_gb = usage.free / (1024 ** 3)
        disk_total_gb = usage.total / (1024 ** 3)
    except OSError:
        pass

    return SystemHealth(
        cpu_percent=cpu,
        ram_used_mb=ram_used,
        ram_total_mb=ram_total,
        disk_free_gb=disk_free_gb,
        disk_total_gb=disk_total_gb,
        gpu=_gpu_info(),
    )


def _gpu_info() -> Optional[Dict[str, float]]:
    """GPU info via ``nvidia-smi`` (opcional). Não lança — devolve None."""
    nvsmi = shutil.which("nvidia-smi")
    if not nvsmi:
        return None
    try:
        import subprocess
        out = subprocess.run(
            [nvsmi, "--query-gpu=name,memory.used,memory.total,utilization.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=2.0, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    line = (out.stdout or "").strip().splitlines()[:1]
    if not line:
        return None
    parts = [p.strip() for p in line[0].split(",")]
    if len(parts) < 4:
        return None
    try:
        return {
            "name": parts[0],
            "mem_used_mb": float(parts[1]),
            "mem_total_mb": float(parts[2]),
            "util_percent": float(parts[3]),
        }
    except ValueError:
        return None


__all__ = [
    "ActiveWindow",
    "ProcessInfo",
    "SystemHealth",
    "get_active_window",
    "top_processes",
    "system_health",
    "DEFAULT_PRIVACY_DENYLIST",
    "ACTIVITY_PROFILES",
]
