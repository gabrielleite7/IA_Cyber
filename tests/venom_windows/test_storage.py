"""Tests for the local SQLite memory (stdlib-only)."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
SRC = HERE.parents[2] / "src"
sys.path.insert(0, str(SRC))

from venom_windows.storage import LocalMemory  # noqa: E402


def test_schema_is_created(tmp_path):
    mem = LocalMemory(tmp_path / "venom.db")
    assert mem.path.exists()


def test_episodic_round_trip(tmp_path):
    mem = LocalMemory(tmp_path / "venom.db")
    s = "sess-1"
    tid = mem.append_turn(s, "user", "oi")
    mem.append_turn(s, "assistant", "olá")
    turns = mem.recent_turns(s, limit=10)
    assert [t.role for t in turns] == ["user", "assistant"]
    assert turns[0].id == tid
    assert turns[0].content == "oi"


def test_recent_turns_isolates_session(tmp_path):
    mem = LocalMemory(tmp_path / "venom.db")
    mem.append_turn("a", "user", "oi-a")
    mem.append_turn("b", "user", "oi-b")
    a = mem.recent_turns("a")
    b = mem.recent_turns("b")
    assert len(a) == 1 and a[0].content == "oi-a"
    assert len(b) == 1 and b[0].content == "oi-b"


def test_semantic_remember_recall_forget(tmp_path):
    mem = LocalMemory(tmp_path / "venom.db")
    fid = mem.remember_fact("prefs:ide", "vscode", source="user")
    assert mem.recall_facts("prefs:ide")[0]["value"] == "vscode"
    assert mem.forget_fact(fid) is True
    assert mem.recall_facts("prefs:ide") == []


def test_skill_upsert_increments_version(tmp_path):
    mem = LocalMemory(tmp_path / "venom.db")
    mem.save_skill("abrir_vscode", [{"cmd": "open_app", "args": ["Code"]}])
    mem.save_skill("abrir_vscode", [{"cmd": "open_app", "args": ["Code.exe"]}])
    s = mem.get_skill("abrir_vscode")
    assert s["version"] == 2
    assert s["steps"][0]["args"] == ["Code.exe"]


def test_profile_prefs(tmp_path):
    mem = LocalMemory(tmp_path / "venom.db")
    mem.set_pref("locale", "pt-BR")
    mem.set_pref("theme", {"dark": True, "accent": "#0ff"})
    assert mem.get_pref("locale") == "pt-BR"
    assert mem.get_pref("theme")["accent"] == "#0ff"
    assert mem.get_pref("missing", "def") == "def"


def test_working_state(tmp_path):
    mem = LocalMemory(tmp_path / "venom.db")
    mem.set_working("s", {"task": "writing", "step": 2})
    assert mem.get_working("s")["step"] == 2
    assert mem.clear_working("s") is True
    assert mem.get_working("s") == {}
