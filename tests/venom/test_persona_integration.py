"""Persona loading + integration module import safety (no ML deps required)."""
import importlib

from ultron.venom.agents import Orchestrator
from ultron.venom.persona import load_persona


def test_persona_loads_from_repo_file():
    text = load_persona()
    assert "VENOM" in text
    assert "portugues" in text.lower() or "português" in text.lower()


def test_persona_fallback_on_missing_file(tmp_path):
    missing = tmp_path / "nope.md"
    text = load_persona(missing)
    assert "VENOM" in text  # built-in fallback


def test_integration_module_imports_without_ml_stack():
    # Importing must not require httpx/engine deps (lazy import inside factory).
    mod = importlib.import_module("ultron.venom.integration")
    assert hasattr(mod, "build_orchestrator")
    assert hasattr(mod, "build_nemotron_completion")


def test_orchestrator_uses_loaded_persona():
    captured = {}
    orch = Orchestrator(complete=lambda s, u: captured.setdefault("s", s) or "ok",
                        persona_prefix=load_persona())
    orch.handle("como uso nmap para enumerar servicos?")
    assert "VENOM" in captured["s"]
