"""VENOM Linux desktop control — the "JARVIS" layer for Kali.

A native Linux port of screen vision + mouse/keyboard control, built so the
rest of the ``venom`` package stays importable without a graphical session:
every heavy dependency (mss, pyautogui, pytesseract, Xlib) is imported lazily
inside the function that needs it, and absence is reported, never crashed on.

Safety first, like the execution broker:
- Nothing actuates without going through :class:`~.pilot.PilotSession`'s
  confirmation gate; risky steps (submit/pay/delete) require explicit human OK.
- The operator can always abort: move the mouse or the session is told to stop.
- Every action is classified and logged.

Modules:
- ``actions``  — the JARVIS command grammar + risk classification (pure logic).
- ``backend``  — capability detection + low-level screen capture and input.
- ``locate``   — find a target on screen by its visible text (OCR).
- ``pilot``    — the perceive → decide → confirm → act loop.
"""

from __future__ import annotations

from .actions import Action, ActionRisk, classify_action, parse_action
from .backend import Capabilities, ControlUnavailable, capabilities

__all__ = [
    "Action",
    "ActionRisk",
    "Capabilities",
    "ControlUnavailable",
    "capabilities",
    "classify_action",
    "parse_action",
]
