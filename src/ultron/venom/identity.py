"""Persistent Identity Engine.

Pattern inspired by Letta's agent-state architecture but implemented as
stdlib dataclasses so VENOM owns the data (no external service, no new
dependency, no new API cost).

Identity is a stable, serialisable record composed of:

  * personality traits (8 dimensions on [0,1])
  * memory blocks (editable key/value chunks fed into the system prompt)
  * objectives (long-term goals the user configured)
  * interaction preferences (tone, verbosity, pronouns)
  * principles (stable behavioural rules; immutable without explicit
    user call)
  * history digest (the last N interaction summaries, bounded)

The identity survives restart via ``to_dict``/``from_dict`` and can be
persisted in Supabase by an adapter not included here.
"""
from __future__ import annotations

import hashlib
import json
from collections import deque
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Callable, Deque, Dict, Iterable, List, Optional, Sequence, Tuple


# ------------------------------- traits


class Trait(str):
    """Just an alias for readability."""


DEFAULT_TRAITS: Dict[str, float] = {
    "curiosity": 0.80,
    "initiative": 0.70,
    "assertiveness": 0.75,
    "humor": 0.40,
    "empathy_simulation": 0.65,
    "confidence_calibration": 0.85,
    "intellectual_independence": 0.75,
    "adaptability": 0.70,
}


# ------------------------------- memory blocks


@dataclass
class MemoryBlock:
    """A single editable block in the system prompt.

    ``title`` labels the block in the prompt. ``body`` is the content.
    ``locked`` blocks require explicit ``edit(force=True)`` to change.
    """
    title: str
    body: str
    locked: bool = False
    char_budget: int = 2_000
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def render(self) -> str:
        if not self.body:
            return ""
        return f"### {self.title}\n{self.body.strip()}"


# ------------------------------- interaction history


@dataclass(frozen=True)
class InteractionDigest:
    at: datetime
    kind: str            # "chat" | "task" | "mission"
    summary: str
    outcome: str         # "ok" | "failed" | "cancelled" | "info"


# ------------------------------- principles


@dataclass(frozen=True)
class Principle:
    text: str
    added_at: datetime
    source: str = "user"   # who declared it; identity engine never invents


# ------------------------------- identity


@dataclass
class Identity:
    name: str = "Venom"
    pronouns: Tuple[str, ...] = ("ele", "dele")
    language: str = "pt-BR"
    traits: Dict[str, float] = field(default_factory=lambda: dict(DEFAULT_TRAITS))
    blocks: Dict[str, MemoryBlock] = field(default_factory=dict)
    objectives: List[str] = field(default_factory=list)
    principles: List[Principle] = field(default_factory=list)
    history: List[InteractionDigest] = field(default_factory=list)
    history_cap: int = 64
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # ---- trait ops --------------------------------------------------

    def adjust_trait(self, key: str, delta: float) -> float:
        current = self.traits.get(key, 0.5)
        new = max(0.0, min(1.0, current + delta))
        self.traits[key] = new
        self.updated_at = datetime.now(timezone.utc)
        return new

    # ---- block ops --------------------------------------------------

    def upsert_block(self, title: str, body: str, *, locked: bool = False,
                     char_budget: int = 2_000, force: bool = False) -> MemoryBlock:
        existing = self.blocks.get(title)
        if existing is not None and existing.locked and not force:
            raise PermissionError(f"block {title!r} is locked")
        if len(body) > char_budget:
            body = body[:char_budget].rstrip() + "…"
        block = MemoryBlock(title=title, body=body, locked=locked,
                            char_budget=char_budget)
        self.blocks[title] = block
        self.updated_at = datetime.now(timezone.utc)
        return block

    def delete_block(self, title: str, *, force: bool = False) -> bool:
        existing = self.blocks.get(title)
        if existing is None:
            return False
        if existing.locked and not force:
            raise PermissionError(f"block {title!r} is locked")
        del self.blocks[title]
        self.updated_at = datetime.now(timezone.utc)
        return True

    # ---- objective / principle --------------------------------------

    def add_objective(self, text: str) -> None:
        text = text.strip()
        if text and text not in self.objectives:
            self.objectives.append(text)
            self.updated_at = datetime.now(timezone.utc)

    def drop_objective(self, text: str) -> bool:
        if text in self.objectives:
            self.objectives.remove(text)
            self.updated_at = datetime.now(timezone.utc)
            return True
        return False

    def add_principle(self, text: str, *, source: str = "user") -> Principle:
        p = Principle(text=text.strip(), added_at=datetime.now(timezone.utc), source=source)
        self.principles.append(p)
        self.updated_at = datetime.now(timezone.utc)
        return p

    # ---- history ----------------------------------------------------

    def record_interaction(self, digest: InteractionDigest) -> None:
        self.history.append(digest)
        if len(self.history) > self.history_cap:
            del self.history[: len(self.history) - self.history_cap]
        self.updated_at = datetime.now(timezone.utc)

    # ---- prompt render ---------------------------------------------

    def system_preamble(self) -> str:
        trait_line = ", ".join(f"{k}:{v:.2f}" for k, v in self.traits.items())
        parts: List[str] = [
            f"Você é {self.name} ({'/'.join(self.pronouns)}), em {self.language}.",
            "Você NÃO é humano. Emoções são estados simulados.",
            f"Traços (0..1): {trait_line}.",
        ]
        if self.objectives:
            parts.append("Objetivos de longo prazo:")
            for obj in self.objectives[:8]:
                parts.append(f"- {obj}")
        if self.principles:
            parts.append("Princípios estáveis:")
            for p in self.principles[-6:]:
                parts.append(f"- {p.text}")
        for block in self.blocks.values():
            text = block.render()
            if text:
                parts.append(text)
        if self.history:
            parts.append("Últimos encontros:")
            for digest in self.history[-5:]:
                parts.append(f"- [{digest.outcome}] {digest.kind}: {digest.summary}")
        return "\n".join(parts)

    # ---- serialisation ---------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "pronouns": list(self.pronouns),
            "language": self.language,
            "traits": dict(self.traits),
            "blocks": {
                title: {
                    "title": b.title,
                    "body": b.body,
                    "locked": b.locked,
                    "char_budget": b.char_budget,
                    "updated_at": b.updated_at.isoformat(),
                }
                for title, b in self.blocks.items()
            },
            "objectives": list(self.objectives),
            "principles": [
                {"text": p.text, "added_at": p.added_at.isoformat(), "source": p.source}
                for p in self.principles
            ],
            "history": [
                {"at": h.at.isoformat(), "kind": h.kind,
                 "summary": h.summary, "outcome": h.outcome}
                for h in self.history
            ],
            "history_cap": self.history_cap,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Identity":
        ident = cls(
            name=str(data.get("name", "Venom")),
            pronouns=tuple(data.get("pronouns") or ("ele", "dele")),
            language=str(data.get("language", "pt-BR")),
            traits=dict(data.get("traits") or {}),
            objectives=list(data.get("objectives") or []),
            history_cap=int(data.get("history_cap", 64)),
            created_at=datetime.fromisoformat(data["created_at"])
                if data.get("created_at") else datetime.now(timezone.utc),
            updated_at=datetime.fromisoformat(data["updated_at"])
                if data.get("updated_at") else datetime.now(timezone.utc),
        )
        for title, raw in (data.get("blocks") or {}).items():
            ident.blocks[title] = MemoryBlock(
                title=raw["title"],
                body=raw["body"],
                locked=bool(raw.get("locked", False)),
                char_budget=int(raw.get("char_budget", 2_000)),
                updated_at=datetime.fromisoformat(raw["updated_at"])
                    if raw.get("updated_at") else datetime.now(timezone.utc),
            )
        for raw in data.get("principles") or []:
            ident.principles.append(Principle(
                text=raw["text"],
                added_at=datetime.fromisoformat(raw["added_at"])
                    if raw.get("added_at") else datetime.now(timezone.utc),
                source=str(raw.get("source", "user")),
            ))
        for raw in data.get("history") or []:
            ident.history.append(InteractionDigest(
                at=datetime.fromisoformat(raw["at"]) if raw.get("at")
                    else datetime.now(timezone.utc),
                kind=str(raw.get("kind", "chat")),
                summary=str(raw.get("summary", "")),
                outcome=str(raw.get("outcome", "info")),
            ))
        return ident

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def from_json(cls, blob: str) -> "Identity":
        return cls.from_dict(json.loads(blob))
