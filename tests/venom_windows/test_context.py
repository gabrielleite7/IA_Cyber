"""Tests for the context awareness module (platform-agnostic surface)."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
SRC = HERE.parents[2] / "src"
sys.path.insert(0, str(SRC))

from venom_windows.context import (  # noqa: E402
    DEFAULT_PRIVACY_DENYLIST,
    _activity_profile,
    _redact_title,
    get_active_window,
    system_health,
    top_processes,
)


def test_activity_profile_classification():
    assert _activity_profile("code.exe") == "development"
    assert _activity_profile("excel.exe") == "data_analysis"
    assert _activity_profile("steam.exe") == "gaming"
    assert _activity_profile("chrome.exe") == "browsing"
    assert _activity_profile("obscure.exe") == "unknown"


def test_redact_title_denylist_wipes_content():
    assert _redact_title("keepass.exe", "Meu cofre", DEFAULT_PRIVACY_DENYLIST) \
        == "[redigido por privacidade]"


def test_redact_title_masks_passwords_tokens():
    out = _redact_title("code.exe", "config password: abc123 end", DEFAULT_PRIVACY_DENYLIST)
    assert "abc123" not in out
    assert "***" in out


def test_redact_title_masks_api_key():
    out = _redact_title("code.exe", "set api_key=sk-SECRET here", DEFAULT_PRIVACY_DENYLIST)
    assert "sk-SECRET" not in out


def test_get_active_window_returns_none_outside_windows():
    import platform
    if platform.system() != "Windows":
        assert get_active_window() is None


def test_top_processes_returns_list():
    r = top_processes(3)
    # psutil ausente ⇒ lista vazia; presente ⇒ no máximo 3 processos.
    assert isinstance(r, list)
    assert len(r) <= 3


def test_system_health_returns_structure():
    h = system_health()
    assert h.disk_total_gb >= 0.0
    assert h.cpu_percent >= 0.0
    # gpu é opcional
    assert h.gpu is None or isinstance(h.gpu, dict)
