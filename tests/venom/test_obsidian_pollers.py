"""Tests for Obsidian vault writer and the knowledge pollers."""

from __future__ import annotations

import json
from pathlib import Path

from ultron.venom.kali.knowledge import KnowledgeStore
from ultron.venom.kali.obsidian import (
    VAULT_FOLDERS,
    ObsidianVault,
    init_vault,
    note_path,
    slugify,
    write_note,
)
from ultron.venom.kali.pollers import (
    CisaKevPoller,
    GhsaPoller,
    NvdCvePoller,
)


# ---------------------------------------------------------------------------
# Obsidian vault
# ---------------------------------------------------------------------------
def test_init_vault_is_idempotent(tmp_path: Path) -> None:
    root = init_vault(tmp_path / "vault")
    for folder in VAULT_FOLDERS:
        assert (root / folder).is_dir()
    # Second call does not raise and does not wipe anything.
    marker = root / "00-PERFIL" / "keep.md"
    marker.write_text("hi", encoding="utf-8")
    init_vault(root)
    assert marker.read_text(encoding="utf-8") == "hi"


def test_slugify_handles_accents_and_whitespace() -> None:
    assert slugify("Meu Primeiro Lab: HTB — Jarvis") == "meu-primeiro-lab-htb-jarvis"
    assert slugify("") == "nota"
    assert slugify("!!!") == "nota"


def test_write_note_emits_frontmatter_and_h1(tmp_path: Path) -> None:
    root = init_vault(tmp_path / "v")
    path = write_note(
        root,
        folder="05-TOOLS",
        title="Nmap",
        body="Mapa rapido de hosts e portas.",
        frontmatter={"tipo": "ferramenta", "tags": ["recon", "nmap"], "autorizado": True},
    )
    assert path == note_path(root, "05-TOOLS", "Nmap")
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---")
    assert 'tipo: "ferramenta"' in text
    assert '"recon", "nmap"' in text
    assert "autorizado: true" in text
    assert "# Nmap" in text
    assert "Mapa rapido" in text


def test_write_note_scrubs_credentials(tmp_path: Path) -> None:
    root = init_vault(tmp_path / "v")
    path = write_note(
        root,
        folder="09-INTELLIGENCE",
        title="Bearer vazamento",
        body=(
            "Observei 'Authorization: Bearer abcd1234efgh5678ijkl9012mnop3456' "
            "em um log; PASSWORD=supersecretx no payload."
        ),
        frontmatter={"origem": "Authorization: Bearer abcd1234efgh5678ijkl9012mnop3456"},
    )
    text = path.read_text(encoding="utf-8")
    assert "abcd1234efgh5678ijkl9012mnop3456" not in text
    assert "supersecretx" not in text
    # The scrubber is intentionally aggressive: it swallows the whole
    # "Bearer <token>" shape (not just the token) so a reader never sees a
    # leaked value even if the pattern evolves.
    assert "Bearer " not in text.replace("Bearer vazamento", "")
    assert "Authorization: ***" in text


def test_write_note_is_atomic_and_overwrites(tmp_path: Path) -> None:
    root = init_vault(tmp_path / "v")
    vault = ObsidianVault.ensure(root)
    first = vault.write(folder="01-CYBERSECURITY", title="Nota A", body="v1")
    second = vault.write(folder="01-CYBERSECURITY", title="Nota A", body="v2")
    assert first == second
    assert "v2" in first.read_text(encoding="utf-8")
    assert "v1" not in first.read_text(encoding="utf-8")


def test_note_path_rejects_unknown_folder(tmp_path: Path) -> None:
    root = init_vault(tmp_path / "v")
    try:
        note_path(root, "99-OUTRA", "x")
    except ValueError:
        pass
    else:
        raise AssertionError("esperava ValueError para pasta desconhecida")


def test_note_path_scrubs_credentials_before_slug(tmp_path: Path) -> None:
    """Regression: a secret in the title must not leak into the filename."""
    root = init_vault(tmp_path / "v")
    path = note_path(root, "09-INTELLIGENCE", "API_KEY=supersecretkey123 vazou")
    # The sha-ish long value is scrubbed before slugify, so no fragment of
    # the key ends up in the filename.
    assert "supersecretkey123" not in path.name
    assert path.name.endswith(".md")


# ---------------------------------------------------------------------------
# Pollers
# ---------------------------------------------------------------------------
def _fake_fetch(payload: bytes):
    def _f(_url: str) -> bytes:
        return payload
    return _f


def test_nvd_poller_parses_and_dedups() -> None:
    payload = json.dumps(
        {
            "vulnerabilities": [
                {
                    "cve": {
                        "id": "CVE-2024-1111",
                        "published": "2024-05-01T00:00:00Z",
                        "descriptions": [
                            {"lang": "en", "value": "Apache mod_proxy SSRF."},
                            {"lang": "es", "value": "ignorar"},
                        ],
                    }
                },
                {"cve": {"id": "CVE-2024-2222", "descriptions": [{"lang": "en", "value": "nginx ndr"}]}},
            ]
        }
    ).encode("utf-8")
    store = KnowledgeStore()
    poller = NvdCvePoller(_fake_fetch(payload))

    r = poller.poll("ignored", store)
    assert r.fetched == 2 and r.ingested == 2 and r.errors == []
    # A second poll with the same payload refreshes nothing new.
    r2 = poller.poll("ignored", store)
    assert r2.ingested == 0 and r2.refreshed == 2
    assert len(store.by_source("NVD")) == 2
    assert store.by_cve("CVE-2024-1111")[0].reliability.value == "official"


def test_ghsa_poller_handles_dict_and_list_shapes() -> None:
    advisory = {
        "ghsa_id": "GHSA-abcd-ef12-gh34",
        "html_url": "https://github.com/advisories/GHSA-abcd-ef12-gh34",
        "summary": "Prototype pollution in foo-lib",
        "description": "Details.",
        "published_at": "2024-06-01T00:00:00Z",
        "identifiers": [{"type": "CVE", "value": "CVE-2024-3333"}],
    }
    store = KnowledgeStore()
    r = GhsaPoller(_fake_fetch(json.dumps(advisory).encode("utf-8"))).poll("u", store)
    assert r.ingested == 1
    assert store.by_cve("CVE-2024-3333")[0].source == "GHSA"


def test_cisa_kev_poller_parses_known_exploited_feed() -> None:
    payload = json.dumps(
        {
            "vulnerabilities": [
                {
                    "cveID": "CVE-2023-9999",
                    "vulnerabilityName": "Vendor X RCE",
                    "shortDescription": "Explorada ativamente.",
                    "dateAdded": "2023-12-01",
                }
            ]
        }
    ).encode("utf-8")
    store = KnowledgeStore()
    r = CisaKevPoller(_fake_fetch(payload)).poll("u", store)
    assert r.ingested == 1
    item = store.by_cve("CVE-2023-9999")[0]
    assert item.reliability.value == "official"
    assert item.source == "CISA"


def test_poller_records_errors_instead_of_crashing() -> None:
    def _boom(_url: str) -> bytes:
        raise ConnectionError("no network")

    store = KnowledgeStore()
    r = NvdCvePoller(_boom).poll("u", store)
    assert r.ingested == 0
    assert any("fetch_failed" in e for e in r.errors)
    # Malformed payload: parse_failed, store untouched.
    r2 = NvdCvePoller(_fake_fetch(b"not json")).poll("u", store)
    assert r2.ingested == 0
    assert any("parse_failed" in e for e in r2.errors)
    assert len(store) == 0
