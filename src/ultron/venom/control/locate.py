"""Find things on screen by their visible text, via OCR (Tesseract).

This is how the Linux pilot "reads" the screen without a Windows accessibility
API: OCR every word with its bounding box, then match the target phrase and
return the centre to click. Also extracts the full page text so the model can
read a questionnaire's questions.

All OCR deps are optional and imported lazily; without them the functions raise
a clear pt-BR error (callers should check ``capabilities().ocr`` first).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass

from .backend import ControlUnavailable


@dataclass
class TextMatch:
    text: str
    left: int
    top: int
    width: int
    height: int
    conf: float

    @property
    def center(self) -> tuple[int, int]:
        return (self.left + self.width // 2, self.top + self.height // 2)


def _words(png_bytes: bytes, lang: str = "por+eng") -> list[TextMatch]:
    try:
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore
    except Exception as exc:  # pragma: no cover - requires deps
        raise ControlUnavailable(
            "OCR indisponivel. Instale 'pytesseract' (pip) e 'tesseract-ocr' + "
            "'tesseract-ocr-por' (apt)."
        ) from exc

    img = Image.open(io.BytesIO(png_bytes))
    data = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
    out: list[TextMatch] = []
    n = len(data.get("text", []))
    for i in range(n):
        txt = (data["text"][i] or "").strip()
        if not txt:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        out.append(
            TextMatch(
                text=txt,
                left=int(data["left"][i]),
                top=int(data["top"][i]),
                width=int(data["width"][i]),
                height=int(data["height"][i]),
                conf=conf,
            )
        )
    return out


def read_screen_text(png_bytes: bytes, lang: str = "por+eng") -> str:
    """Return all readable text on screen (for the model to reason over)."""
    try:
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore
    except Exception as exc:  # pragma: no cover
        raise ControlUnavailable(
            "OCR indisponivel. Instale 'pytesseract' + 'tesseract-ocr'."
        ) from exc
    return pytesseract.image_to_string(Image.open(io.BytesIO(png_bytes)), lang=lang)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def locate_text(png_bytes: bytes, target: str, *, lang: str = "por+eng") -> list[TextMatch]:
    """Return matches for ``target`` ranked by score (best first).

    Supports multi-word targets: consecutive OCR words on the same line whose
    joined text contains the target are merged into one clickable box.
    """
    target_n = _norm(target)
    if not target_n:
        return []
    words = _words(png_bytes, lang=lang)

    # Single-word fast path.
    singles = [w for w in words if target_n in _norm(w.text)]

    # Multi-word: slide a window over words sorted by (row, left).
    merged: list[TextMatch] = []
    tgt_tokens = target_n.split()
    if len(tgt_tokens) > 1:
        rows: dict[int, list[TextMatch]] = {}
        for w in words:
            row = w.top // 12  # bucket by ~line height
            rows.setdefault(row, []).append(w)
        for row_words in rows.values():
            row_words.sort(key=lambda w: w.left)
            for i in range(len(row_words)):
                acc = row_words[i : i + len(tgt_tokens) + 2]
                joined = _norm(" ".join(w.text for w in acc))
                if target_n in joined:
                    span = acc[: len(tgt_tokens)] or acc
                    left = min(w.left for w in span)
                    top = min(w.top for w in span)
                    right = max(w.left + w.width for w in span)
                    bottom = max(w.top + w.height for w in span)
                    conf = sum(max(w.conf, 0) for w in span) / len(span)
                    merged.append(
                        TextMatch(" ".join(w.text for w in span), left, top, right - left, bottom - top, conf)
                    )
                    break

    candidates = merged + singles

    def score(m: TextMatch) -> float:
        exact = 1.0 if _norm(m.text) == target_n else 0.0
        return exact * 100 + m.conf

    candidates.sort(key=score, reverse=True)
    return candidates


def find_best(png_bytes: bytes, target: str, *, lang: str = "por+eng", min_conf: float = 40.0) -> TextMatch | None:
    """Best single match for ``target`` above ``min_conf``, or None."""
    for m in locate_text(png_bytes, target, lang=lang):
        if m.conf >= min_conf or _norm(m.text) == _norm(target):
            return m
    return None
