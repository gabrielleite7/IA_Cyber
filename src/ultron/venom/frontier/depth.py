"""Adaptive reasoning depth selector.

Four depths:
  SHALLOW   — direct answer, no planning, no review (classification, format)
  STANDARD  — plan + answer (most tasks)
  DEEP      — plan + answer + self-reflection (complex/novel tasks)
  CRITICAL  — plan + answer + reflection + independent review (security,
              irreversible changes, production code)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Tuple


class ReasoningDepth(str, Enum):
    SHALLOW = "shallow"
    STANDARD = "standard"
    DEEP = "deep"
    CRITICAL = "critical"


_CRITICAL_MARKERS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(production|produção|merge to main|destructive|destrutivo)\b"),
    re.compile(r"(?i)\b(exploit|cve-\d{4}-\d{4,7}|rce|privilege escalation)\b"),
    re.compile(r"(?i)\b(delete|drop\s+table|drop\s+database|format|wipe|erase)\b"),
)
_DEEP_MARKERS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(investigate|investigar|refactor|refatorar|architecture|arquitetura)\b"),
    re.compile(r"(?i)\b(multi-step|várias etapas|complex|complexo)\b"),
    re.compile(r"```"),
)
_SHALLOW_MARKERS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)^(what|qual|quem|quando|where|onde|list|liste)\b"),
    re.compile(r"(?i)\b(classify|classifique|yes/no|sim/não|format|formato)\b"),
)


@dataclass
class DepthSelector:
    long_prompt_chars: int = 1200
    deep_min_messages: int = 4

    def classify(self, system: str, user_text: str, *, messages_count: int = 1) -> ReasoningDepth:
        text = user_text
        for pat in _CRITICAL_MARKERS:
            if pat.search(text) or pat.search(system):
                return ReasoningDepth.CRITICAL
        deep_hits = sum(1 for p in _DEEP_MARKERS if p.search(text))
        if deep_hits >= 1 or len(text) >= self.long_prompt_chars or messages_count >= self.deep_min_messages:
            return ReasoningDepth.DEEP
        for pat in _SHALLOW_MARKERS:
            if pat.search(text.lstrip()):
                return ReasoningDepth.SHALLOW
        return ReasoningDepth.STANDARD
