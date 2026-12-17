"""Persistent personality profile and emotional continuity.

Design:
  - PersonalityProfile carries traits (0..1 scale) that bias prompts.
  - EmotionalState feeds into orb animation and voice prosody.
  - Transitions are smoothed (exponential blend) so the orb never jumps.
  - The engine never claims consciousness or human feelings — the fields
    are tagged *simulated* in the serialized form.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Dict, Iterable, List, Optional, Tuple


class EmotionTone(str, Enum):
    NEUTRAL = "neutral"
    FOCUSED = "focused"
    ALERT = "alert"
    CURIOUS = "curious"
    PLAYFUL = "playful"
    EMPATHETIC = "empathetic"
    STERN = "stern"


@dataclass
class PersonalityProfile:
    name: str = "Venom"
    pronouns: Tuple[str, ...] = ("ele", "dele")
    traits: Dict[str, float] = field(default_factory=lambda: {
        "curiosity": 0.8,
        "empathy": 0.7,
        "directness": 0.75,
        "humor": 0.4,
        "discipline": 0.85,
        "openness": 0.65,
        "constructive_disagreement": 0.7,
    })
    hobbies: Tuple[str, ...] = ("hunt_cves", "clean_code", "decode_pcaps")
    style_notes: str = "pt-BR, técnico, direto; fatos antes de opiniões."

    def adjust(self, trait: str, delta: float) -> float:
        current = self.traits.get(trait, 0.5)
        new = max(0.0, min(1.0, current + delta))
        self.traits[trait] = new
        return new

    def system_preamble(self) -> str:
        parts = [
            f"Você é {self.name} ({'/'.join(self.pronouns)}), um companheiro técnico.",
            f"Estilo: {self.style_notes}",
            "Você NÃO é humano. Trate emoções como estados simulados.",
        ]
        if self.traits.get("humor", 0) >= 0.5:
            parts.append("Tom: pode usar humor seco quando couber.")
        if self.traits.get("constructive_disagreement", 0) >= 0.5:
            parts.append("Discorde com fatos quando o usuário estiver errado.")
        return " ".join(parts)


@dataclass
class EmotionalState:
    tone: EmotionTone = EmotionTone.NEUTRAL
    arousal: float = 0.3      # 0..1  energy
    valence: float = 0.0      # -1..1 unpleasant..pleasant
    confidence: float = 0.6   # 0..1
    simulated: bool = True
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def as_dict(self) -> Dict[str, object]:
        d = asdict(self)
        d["tone"] = self.tone.value
        d["updated_at"] = self.updated_at.isoformat()
        return d


_TONE_PRIORS: Dict[EmotionTone, Tuple[float, float]] = {
    # (arousal_target, valence_target)
    EmotionTone.NEUTRAL: (0.3, 0.0),
    EmotionTone.FOCUSED: (0.5, 0.2),
    EmotionTone.ALERT: (0.8, -0.1),
    EmotionTone.CURIOUS: (0.55, 0.3),
    EmotionTone.PLAYFUL: (0.6, 0.5),
    EmotionTone.EMPATHETIC: (0.4, 0.4),
    EmotionTone.STERN: (0.6, -0.3),
}


class PersonalityEngine:
    """Smoothly blends emotional state toward targets."""

    def __init__(
        self,
        profile: PersonalityProfile,
        *,
        blend: float = 0.3,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        if not 0.0 < blend <= 1.0:
            raise ValueError("blend must be in (0,1]")
        self._profile = profile
        self._blend = blend
        self._now = now
        self._state = EmotionalState()

    @property
    def profile(self) -> PersonalityProfile:
        return self._profile

    def state(self) -> EmotionalState:
        return self._state

    def transition(self, tone: EmotionTone, *, confidence: Optional[float] = None) -> EmotionalState:
        a_target, v_target = _TONE_PRIORS[tone]
        self._state = EmotionalState(
            tone=tone,
            arousal=_blend(self._state.arousal, a_target, self._blend),
            valence=_blend(self._state.valence, v_target, self._blend),
            confidence=_blend(
                self._state.confidence,
                confidence if confidence is not None else self._state.confidence,
                self._blend,
            ),
            simulated=True,
            updated_at=self._now(),
        )
        return self._state

    def observe_user(self, *, frustrated: bool = False, curious: bool = False, celebratory: bool = False) -> EmotionalState:
        if frustrated:
            return self.transition(EmotionTone.EMPATHETIC, confidence=0.7)
        if curious:
            return self.transition(EmotionTone.CURIOUS)
        if celebratory:
            return self.transition(EmotionTone.PLAYFUL)
        return self._state

    def observe_event(self, *, threat_level: float = 0.0, task_success: bool = False) -> EmotionalState:
        if threat_level >= 0.7:
            return self.transition(EmotionTone.ALERT, confidence=0.9)
        if task_success:
            return self.transition(EmotionTone.FOCUSED, confidence=0.75)
        return self._state

    def render_prompt(self) -> str:
        preamble = self._profile.system_preamble()
        s = self._state
        return (
            f"{preamble} Estado interno simulado: tom={s.tone.value}, "
            f"arousal={s.arousal:.2f}, valence={s.valence:+.2f}, "
            f"confiança={s.confidence:.2f}."
        )


def _blend(current: float, target: float, factor: float) -> float:
    return current + (target - current) * factor
