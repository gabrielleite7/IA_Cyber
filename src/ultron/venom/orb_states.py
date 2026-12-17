"""Orb visual state catalogue (Phase 7 bridge).

The 3D symbiote orb reacts to actual backend state, not random motion. The
VCOS cognitive layer derives an :class:`EmotionalState` per turn; this
module maps every state the system can report to a small, typed set of
animation parameters the Three.js layer understands.

Keeping the mapping in Python (not in a frontend JSON blob) buys us one
thing that matters: the same state the backend emits and the frontend
renders is defined in a single place and unit-tested. If a new agent
lands tomorrow and VCOS routes to a new :class:`EmotionalState`, we add
one row here and both sides are covered.

The animation parameters here are intentionally abstract (speed /
amplitude / hue shift / tentacle activity) — the Three.js layer owns the
actual shader math. This module never claims the orb *feels* anything;
"affect" labels are presentation shorthand.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .vcos import EmotionalState


@dataclass(frozen=True)
class OrbVisualState:
    """Animation knobs for one orb state."""

    state: str                          # the EmotionalState.value
    label_pt: str                       # pt-BR label the UI can show
    rotation_speed: float               # radians/sec baseline
    deformation_amp: float              # 0.0 (calm) \u2013 1.0 (chaotic)
    tentacle_activity: float            # 0.0 (dormant) \u2013 1.0 (active)
    hue_shift: float                    # degrees away from the base black
    pulse_hz: float = 0.0               # audio-synced pulse base; 0 = off
    tags: tuple[str, ...] = field(default_factory=tuple)


# Base state used when a new state shows up before this catalogue is updated.
# Idle is calm and black, with no tentacle activity.
_DEFAULT = OrbVisualState(
    state="idle",
    label_pt="Repouso",
    rotation_speed=0.05,
    deformation_amp=0.10,
    tentacle_activity=0.00,
    hue_shift=0.0,
    pulse_hz=0.25,
    tags=("ambient",),
)


# Ordered newest-first in the UI by default; map keys match EmotionalState.value.
ORB_STATES: dict[str, OrbVisualState] = {
    "idle": _DEFAULT,
    "curious": OrbVisualState(
        state="curious",
        label_pt="Curioso",
        rotation_speed=0.35,
        deformation_amp=0.45,
        tentacle_activity=0.55,
        hue_shift=12.0,
        pulse_hz=1.2,
        tags=("mentor", "coach"),
    ),
    "focused": OrbVisualState(
        state="focused",
        label_pt="Focado",
        rotation_speed=0.20,
        deformation_amp=0.30,
        tentacle_activity=0.25,
        hue_shift=4.0,
        pulse_hz=0.8,
        tags=("pentest",),
    ),
    "analytical": OrbVisualState(
        state="analytical",
        label_pt="Analitico",
        rotation_speed=0.18,
        deformation_amp=0.25,
        tentacle_activity=0.30,
        hue_shift=200.0,          # cool blue accent
        pulse_hz=0.9,
        tags=("linux", "network"),
    ),
    "concerned": OrbVisualState(
        state="concerned",
        label_pt="Em alerta",
        rotation_speed=0.45,
        deformation_amp=0.65,
        tentacle_activity=0.70,
        hue_shift=24.0,           # warm red accent
        pulse_hz=1.6,
        tags=("blue_team", "incident"),
    ),
    "satisfied": OrbVisualState(
        state="satisfied",
        label_pt="Satisfeito",
        rotation_speed=0.15,
        deformation_amp=0.20,
        tentacle_activity=0.15,
        hue_shift=140.0,          # cool green accent
        pulse_hz=0.6,
        tags=("report",),
    ),
    "serious": OrbVisualState(
        state="serious",
        label_pt="Serio",
        rotation_speed=0.25,
        deformation_amp=0.35,
        tentacle_activity=0.50,
        hue_shift=300.0,          # deep purple accent
        pulse_hz=1.0,
        tags=("red_team",),
    ),
}


def get_orb_state(state: str | EmotionalState) -> OrbVisualState:
    """Return the visual catalogue entry for a VCOS state. Always returns a value."""
    key = state.value if isinstance(state, EmotionalState) else str(state or "idle").lower()
    return ORB_STATES.get(key, _DEFAULT)


def orb_catalogue() -> list[dict[str, object]]:
    """Return every known state as a JSON-friendly list (for the frontend)."""
    return [
        {
            "state": st.state,
            "label_pt": st.label_pt,
            "rotation_speed": st.rotation_speed,
            "deformation_amp": st.deformation_amp,
            "tentacle_activity": st.tentacle_activity,
            "hue_shift": st.hue_shift,
            "pulse_hz": st.pulse_hz,
            "tags": list(st.tags),
        }
        for st in ORB_STATES.values()
    ]


__all__ = ["ORB_STATES", "OrbVisualState", "get_orb_state", "orb_catalogue"]
