"""Bridge: OrganicLoop → Voice Spine.

Takes the ``Proposal`` list emitted by ``venom.organic.OrganicLoop.tick``
and converts each into a short, speakable utterance that respects:

  * quiet windows (never speak when the user is heads-down)
  * cooldown per proposal kind (no repeating the same ask)
  * priority (only the top K proposals are voiced per tick)

A ``Speaker`` protocol is injected so real TTS stays out of this
module. Production wires it to ``voice.TextToSpeech``; tests use a
spy.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Protocol, Sequence

from .organic import Proposal


class Speaker(Protocol):
    def speak(self, text: str) -> None: ...


@dataclass
class VoicePolicy:
    quiet: bool = False
    max_per_tick: int = 2
    cooldown_s: float = 90.0
    max_length_chars: int = 180


_KIND_TEMPLATE: Dict[str, str] = {
    "learn": "Notei uma lacuna em {topic}. Posso investigar quando quiser.",
    "recall": "Tenho {n} suposições pendentes de confirmação. Quer revisá-las?",
    "ask": "{summary}",
    "act": "Posso agir em: {summary}.",
}


def _render(proposal: Proposal, limit: int) -> str:
    template = _KIND_TEMPLATE.get(proposal.kind, "{summary}")
    payload = proposal.payload or {}
    topic = str(payload.get("topic") or proposal.summary)
    n = len(payload.get("keys") or ())
    text = template.format(topic=topic, n=n, summary=proposal.summary)
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


class OrganicVoiceBridge:
    def __init__(
        self,
        speaker: Speaker,
        *,
        policy: Optional[VoicePolicy] = None,
        clock: Callable[[], float] = __import__("time").time,
    ) -> None:
        self._speaker = speaker
        self._policy = policy or VoicePolicy()
        self._clock = clock
        self._last_spoken: Dict[str, float] = {}   # kind -> ts

    # ---- control --------------------------------------------------

    def set_quiet(self, quiet: bool) -> None:
        self._policy.quiet = quiet

    # ---- main entry -----------------------------------------------

    def announce(self, proposals: Sequence[Proposal]) -> List[str]:
        """Speak the top-K eligible proposals; return what was said."""
        if self._policy.quiet:
            return []

        now = self._clock()
        ranked = sorted(proposals, key=lambda p: -p.confidence)
        spoken: List[str] = []

        for proposal in ranked:
            if len(spoken) >= self._policy.max_per_tick:
                break
            last = self._last_spoken.get(proposal.kind)
            if last is not None and now - last < self._policy.cooldown_s:
                continue
            text = _render(proposal, self._policy.max_length_chars)
            try:
                self._speaker.speak(text)
            except Exception:
                # if speaking fails, don't update cooldown so a retry can happen
                continue
            self._last_spoken[proposal.kind] = now
            spoken.append(text)

        return spoken
