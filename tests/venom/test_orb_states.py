"""Tests for the orb visual state catalogue (Phase 7 bridge)."""

from __future__ import annotations

from ultron.venom.orb_states import (
    ORB_STATES,
    OrbVisualState,
    get_orb_state,
    orb_catalogue,
)
from ultron.venom.vcos import EmotionalState


def test_every_vcos_state_has_a_visual_entry() -> None:
    for state in EmotionalState:
        entry = get_orb_state(state)
        assert isinstance(entry, OrbVisualState)
        assert entry.state == state.value


def test_get_orb_state_accepts_strings_and_falls_back_on_unknown() -> None:
    assert get_orb_state("curious").label_pt == "Curioso"
    # Unknown state degrades to idle instead of raising.
    assert get_orb_state("totally-made-up").state == "idle"


def test_catalogue_is_json_serializable_and_covers_every_state() -> None:
    import json
    catalogue = orb_catalogue()
    payload = json.dumps(catalogue)
    assert payload  # round-trips through json without an exception
    assert {entry["state"] for entry in catalogue} == set(ORB_STATES)


def test_concerned_is_more_energetic_than_idle() -> None:
    # Sanity check the relative shapes rather than exact numbers so artistic
    # tuning does not break the test every time.
    idle = ORB_STATES["idle"]
    alert = ORB_STATES["concerned"]
    assert alert.rotation_speed > idle.rotation_speed
    assert alert.deformation_amp > idle.deformation_amp
    assert alert.tentacle_activity > idle.tentacle_activity
    assert alert.pulse_hz > idle.pulse_hz
