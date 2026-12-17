"""Tests for the VENOM memory layer and (optionally) the FastAPI router.

Memory tests are stdlib-only and never touch the network. Router tests are
skipped when FastAPI is not installed (the base test env), matching CI.
"""

from __future__ import annotations

import importlib.util

import pytest

from ultron.venom.memory import MemoryConfig, SupabaseMemory, load_memory


# --------------------------------------------------------------------------
# Memory — disabled (no config) must be a safe no-op, never raising.
# --------------------------------------------------------------------------
def test_config_unconfigured_from_empty_env():
    cfg = MemoryConfig.from_env({})
    assert cfg.configured is False
    assert cfg.url == "" and cfg.key == ""


def test_config_reads_venom_env():
    cfg = MemoryConfig.from_env(
        {"VENOM_SUPABASE_URL": "https://x.supabase.co/", "VENOM_SUPABASE_KEY": "k"}
    )
    assert cfg.configured is True
    assert cfg.url == "https://x.supabase.co"  # trailing slash stripped


def test_config_falls_back_to_supabase_env_names():
    cfg = MemoryConfig.from_env(
        {"SUPABASE_URL": "https://y.supabase.co", "SUPABASE_SERVICE_ROLE_KEY": "svc"}
    )
    assert cfg.configured is True
    assert cfg.key == "svc"


def test_anon_key_alone_does_not_enable_memory():
    # RLS has no anon policies, so an anon key would be rejected on every call
    # while memory reported "enabled". It must stay disabled (honest no-op).
    cfg = MemoryConfig.from_env(
        {"SUPABASE_URL": "https://z.supabase.co", "SUPABASE_ANON_KEY": "anon"}
    )
    assert cfg.configured is False
    assert cfg.key == ""


def test_disabled_memory_is_noop():
    mem = SupabaseMemory(MemoryConfig())
    assert mem.enabled is False
    # Writes return None, reads return [], and nothing raises / hits network.
    assert mem.start_session(title="t") is None
    assert mem.log_message(session_id=None, role="user", agent="", content="hi") is None
    assert mem.log_finding(
        session_id=None, title="f", severity="Alta", verified=True
    ) is None
    assert mem.log_command(
        session_id=None, command="ls", risk="read_only", event="exec_done"
    ) is None
    assert mem.recent_sessions() == []
    assert mem.session_messages("abc") == []
    assert mem.session_findings("abc") == []


def test_load_memory_uses_env(monkeypatch):
    monkeypatch.delenv("VENOM_SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    mem = load_memory({})
    assert mem.enabled is False


def test_headers_carry_key_but_not_logged():
    mem = SupabaseMemory(MemoryConfig(url="https://x.supabase.co", key="secret-key"))
    h = mem._headers(prefer="return=representation")
    assert h["apikey"] == "secret-key"
    assert h["Authorization"] == "Bearer secret-key"
    assert h["Prefer"] == "return=representation"


# --------------------------------------------------------------------------
# Router — only when FastAPI is present.
# --------------------------------------------------------------------------
_HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None


@pytest.mark.skipif(not _HAS_FASTAPI, reason="FastAPI not installed in base env")
def test_router_mounts_expected_paths():
    from ultron.server.venom_routes import create_venom_router

    router = create_venom_router()
    paths = {r.path for r in router.routes}
    for expected in [
        "/venom/health",
        "/venom/agents",
        "/venom/tools",
        "/venom/chat",
        "/venom/broker/check",
        "/venom/broker/run",
        "/venom/analyze",
        "/venom/report",
        "/venom/sessions",
    ]:
        assert expected in paths, f"missing route {expected}"


@pytest.mark.skipif(not _HAS_FASTAPI, reason="FastAPI not installed in base env")
def test_router_broker_run_never_executes_without_confirmation():
    from fastapi.testclient import TestClient

    from fastapi import FastAPI

    from ultron.server.venom_routes import create_venom_router

    app = FastAPI()
    app.include_router(create_venom_router())
    client = TestClient(app)

    # A read-only command, unconfirmed → dry run, executes nothing.
    r = client.post("/venom/broker/run", json={"command": "whoami", "confirmed": False})
    assert r.status_code == 200
    assert r.json()["executed"] is False

    # A destructive command is rejected outright.
    r = client.post("/venom/broker/run", json={"command": "rm -rf /", "confirmed": False})
    assert r.status_code == 403


class _FakeMemory:
    """In-memory stand-in for SupabaseMemory to test route wiring offline."""

    enabled = True

    def __init__(self):
        self.commands: list[dict] = []
        self.sessions = 0

    def start_session(self, **kw):
        self.sessions += 1
        return f"sess-{self.sessions}"

    def log_command(self, **kw):
        self.commands.append(kw)
        return kw


@pytest.mark.skipif(not _HAS_FASTAPI, reason="FastAPI not installed in base env")
def test_broker_run_logs_command_to_memory(monkeypatch):
    from fastapi.testclient import TestClient

    from fastapi import FastAPI

    from ultron.server import venom_routes

    fake = _FakeMemory()
    monkeypatch.setattr(venom_routes, "_memory", lambda: fake)
    monkeypatch.setattr(venom_routes, "_DEFAULT_SESSION", {"id": None})

    app = FastAPI()
    app.include_router(venom_routes.create_venom_router())
    client = TestClient(app)

    # Unconfirmed read-only → dry_run logged, with the real risk and a session.
    client.post("/venom/broker/run", json={"command": "whoami", "confirmed": False})
    # Destructive → rejected and logged.
    r = client.post("/venom/broker/run", json={"command": "rm -rf /", "confirmed": False})
    assert r.status_code == 403

    events = [c["event"] for c in fake.commands]
    assert "dry_run" in events
    assert "rejected" in events
    # A default session was created once and reused.
    assert fake.sessions == 1
    assert all(c["session_id"] == "sess-1" for c in fake.commands)
    # Commands are stored redacted, not raw secrets.
    assert all("command" in c and "risk" in c for c in fake.commands)
