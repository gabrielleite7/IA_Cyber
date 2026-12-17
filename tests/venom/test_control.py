"""Tests for the VENOM Linux control layer (no display required).

Pure logic (grammar, risk) and the pilot loop (with a fake actuator) are fully
tested; the real backend is only probed for capabilities, never actuated.
"""

from __future__ import annotations

from ultron.venom.control.actions import ActionRisk, classify_action, parse_action
from ultron.venom.control.backend import capabilities
from ultron.venom.control.pilot import PilotSession


# --------------------------------------------------------------------------
# Grammar + risk
# --------------------------------------------------------------------------
def test_parse_basic_verbs():
    assert parse_action("click Entrar").verb == "click"
    assert parse_action("click Entrar").arg == "Entrar"
    assert parse_action("type gabriel@exemplo.com").arg == "gabriel@exemplo.com"
    assert parse_action("press ctrl+s").arg == "ctrl+s"
    assert parse_action("done tudo certo").verb == "done"
    assert parse_action("") is None
    assert parse_action("xyz banana") is None  # unknown verb


def test_parse_coordinates():
    mv = parse_action("move 120 340")
    assert (mv.x, mv.y) == (120, 340)
    pt = parse_action("point o botao verde @ 500,600")
    assert (pt.x, pt.y) == (500, 600)


def test_risk_classification():
    assert classify_action(parse_action("say ola")) is ActionRisk.SAFE
    assert classify_action(parse_action("scroll down")) is ActionRisk.SAFE
    assert classify_action(parse_action("click Nome")) is ActionRisk.STATE_CHANGING
    # sensitive keywords (pt-BR + en)
    assert classify_action(parse_action("click Enviar")) is ActionRisk.SENSITIVE
    assert classify_action(parse_action("click Pagar agora")) is ActionRisk.SENSITIVE
    assert classify_action(parse_action("click Delete account")) is ActionRisk.SENSITIVE
    assert classify_action(parse_action("type minha senha")) is ActionRisk.SENSITIVE


# --------------------------------------------------------------------------
# Capabilities (environment probe, never acts)
# --------------------------------------------------------------------------
def test_capabilities_probe_is_safe():
    cap = capabilities()
    assert cap.session in {"x11", "wayland", "none"}
    # Headless CI has no display → cannot act, and says why.
    if cap.session == "none":
        assert cap.can_act is False
        assert any("grafica" in n.lower() or "display" in n.lower() for n in cap.notes)


# --------------------------------------------------------------------------
# Pilot loop with a fake actuator
# --------------------------------------------------------------------------
class _FakeActuator:
    def __init__(self, locate_map=None):
        self.calls = []
        self._locate = locate_map or {}

    def screenshot(self):
        return (b"\x89PNG\r\n\x1a\n" + b"0" * 32, (1920, 1080))

    def screen_text(self, png):
        return "Qual seu nome? Enviar"

    def locate(self, png, target):
        return self._locate.get(target)

    def move(self, x, y):
        self.calls.append(("move", x, y))

    def click(self, x, y, *, button="left", clicks=1):
        self.calls.append(("click", x, y, button, clicks))

    def type_text(self, text):
        self.calls.append(("type", text))

    def press(self, keys):
        self.calls.append(("press", keys))

    def scroll(self, amount):
        self.calls.append(("scroll", amount))

    def open(self, target):
        self.calls.append(("open", target))


def _scripted(commands):
    seq = iter(commands)

    def decide(goal, text, history):
        try:
            return next(seq)
        except StopIteration:
            return "done"

    return decide


def test_pilot_runs_a_simple_plan():
    fake = _FakeActuator(locate_map={"Campo nome": (200, 300)})
    sess = PilotSession(
        decide=_scripted(["click Campo nome", "type Gabriel", "done"]),
        confirm=lambda a, r: True,
        actuator=fake,
        require_confirmation=True,
    )
    steps = sess.run("preencher o nome")
    statuses = [(s.verb, s.status) for s in steps]
    assert ("click", "done") in statuses
    assert ("type", "done") in statuses
    assert steps[-1].verb == "done"
    assert ("click", 200, 300, "left", 1) in fake.calls
    assert ("type", "Gabriel") in fake.calls


def test_pilot_blocks_sensitive_without_confirmation():
    fake = _FakeActuator(locate_map={"Enviar": (10, 20)})
    sess = PilotSession(
        decide=_scripted(["click Enviar", "done"]),
        confirm=lambda a, r: False,   # operator says no
        actuator=fake,
    )
    steps = sess.run("enviar o formulario")
    assert steps[0].status == "blocked"
    assert steps[0].risk is ActionRisk.SENSITIVE
    # A blocked sensitive action ends the run and never clicks.
    assert not any(c[0] == "click" for c in fake.calls)


def test_pilot_reports_target_not_found():
    fake = _FakeActuator(locate_map={})  # locate always None
    sess = PilotSession(
        decide=_scripted(["click Botao inexistente", "done"]),
        confirm=lambda a, r: True,
        actuator=fake,
    )
    steps = sess.run("clicar em algo que nao existe")
    assert steps[0].status == "not_found"
    assert not any(c[0] == "click" for c in fake.calls)


def test_pilot_aborts_on_operator_signal():
    fake = _FakeActuator()
    sess = PilotSession(
        decide=_scripted(["click X", "done"]),
        confirm=lambda a, r: True,
        actuator=fake,
        should_abort=lambda: True,   # operator moved the mouse
    )
    steps = sess.run("qualquer coisa")
    assert steps[0].status == "aborted"
    assert fake.calls == []
