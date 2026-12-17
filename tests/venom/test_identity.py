from datetime import datetime, timezone

import pytest

from ultron.venom.identity import (
    Identity,
    InteractionDigest,
    MemoryBlock,
)


def test_defaults_populate_eight_traits():
    ident = Identity()
    assert len(ident.traits) == 8
    for key in ("curiosity", "initiative", "assertiveness", "humor",
                "empathy_simulation", "confidence_calibration",
                "intellectual_independence", "adaptability"):
        assert 0.0 <= ident.traits[key] <= 1.0


def test_adjust_trait_is_clamped():
    ident = Identity()
    assert ident.adjust_trait("humor", 10.0) == 1.0
    assert ident.adjust_trait("humor", -10.0) == 0.0


def test_upsert_and_delete_block():
    ident = Identity()
    block = ident.upsert_block("Projetos", "- venom-ai\n- obsidian notes")
    assert block.title == "Projetos"
    assert "Projetos" in ident.system_preamble()
    assert ident.delete_block("Projetos") is True
    assert ident.delete_block("Projetos") is False


def test_locked_block_blocks_edits_without_force():
    ident = Identity()
    ident.upsert_block("Perfil", "Gabriel — pt-BR", locked=True)
    with pytest.raises(PermissionError):
        ident.upsert_block("Perfil", "outra coisa")
    with pytest.raises(PermissionError):
        ident.delete_block("Perfil")
    forced = ident.upsert_block("Perfil", "novo corpo", locked=True, force=True)
    assert forced.body == "novo corpo"


def test_block_body_clipped_by_budget():
    ident = Identity()
    block = ident.upsert_block("x", "a" * 5000, char_budget=100)
    assert len(block.body) <= 101  # 100 + ellipsis


def test_add_objective_dedupes():
    ident = Identity()
    ident.add_objective("virar pentester")
    ident.add_objective("virar pentester")
    ident.add_objective("concluir AD lab")
    assert ident.objectives == ["virar pentester", "concluir AD lab"]


def test_record_interaction_respects_cap():
    ident = Identity(history_cap=3)
    for i in range(10):
        ident.record_interaction(InteractionDigest(
            at=datetime.now(timezone.utc),
            kind="chat",
            summary=f"turn {i}",
            outcome="ok",
        ))
    assert len(ident.history) == 3


def test_system_preamble_mentions_name_and_objectives():
    ident = Identity()
    ident.add_objective("concluir AD lab")
    ident.add_principle("não executar ferramentas fora do escopo")
    preamble = ident.system_preamble()
    assert "Venom" in preamble
    assert "AD lab" in preamble
    assert "escopo" in preamble
    assert "NÃO é humano" in preamble


def test_to_from_json_roundtrips():
    ident = Identity()
    ident.add_objective("x")
    ident.upsert_block("Perfil", "corpo")
    blob = ident.to_json()
    restored = Identity.from_json(blob)
    assert restored.objectives == ["x"]
    assert "Perfil" in restored.blocks
