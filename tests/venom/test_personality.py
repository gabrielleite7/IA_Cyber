from ultron.venom.personality import (
    EmotionTone,
    PersonalityEngine,
    PersonalityProfile,
)


def test_profile_system_preamble_includes_name():
    p = PersonalityProfile(name="Venom")
    assert "Venom" in p.system_preamble()
    assert "NÃO é humano" in p.system_preamble()


def test_transition_blends_arousal_toward_target():
    eng = PersonalityEngine(PersonalityProfile(), blend=0.5)
    s0 = eng.state()
    assert s0.tone is EmotionTone.NEUTRAL
    s1 = eng.transition(EmotionTone.ALERT)
    assert s1.tone is EmotionTone.ALERT
    assert s1.arousal > s0.arousal


def test_observe_user_frustrated_switches_to_empathetic():
    eng = PersonalityEngine(PersonalityProfile())
    s = eng.observe_user(frustrated=True)
    assert s.tone is EmotionTone.EMPATHETIC


def test_observe_event_alert_on_high_threat():
    eng = PersonalityEngine(PersonalityProfile())
    s = eng.observe_event(threat_level=0.9)
    assert s.tone is EmotionTone.ALERT


def test_trait_adjust_clamps_zero_to_one():
    p = PersonalityProfile()
    assert p.adjust("humor", -5.0) == 0.0
    assert p.adjust("humor", 10.0) == 1.0


def test_render_prompt_mentions_simulated_state():
    eng = PersonalityEngine(PersonalityProfile())
    eng.transition(EmotionTone.CURIOUS)
    prompt = eng.render_prompt()
    assert "simulado" in prompt
    assert "curious" in prompt
