"""Tests for the organic intelligence modules (round added on
``claude/venom-organic``). stdlib-only pytest."""
from __future__ import annotations

from datetime import datetime, time, timezone

import pytest

from ultron.venom import (
    context_awareness as ca,
    curiosity as cu,
    digital_twin as dt,
    experience as ex,
    healing,
    learning as ln,
    missions,
    organic,
    prompt_opt,
    skills,
    temporal_graph as tg,
)
from ultron.venom.tasks import CognitiveOrchestrator


# ----------------------------------------------------------- experience


def _exp(**kw):
    base = dict(
        task_id="t1",
        objective="scan host",
        context={"tool": "nmap", "phase": "recon"},
        strategy="aggressive syn scan with os fingerprint",
        actions=("nmap -sS -O 10.0.0.1",),
        results=("found 22/tcp open",),
        errors=(),
        outcome="ok",
    )
    base.update(kw)
    return ex.Experience(**base)


def test_experience_ingest_emits_lesson():
    eng = ex.ExperienceEngine()
    lesson = eng.ingest(_exp())
    assert lesson is not None
    assert lesson.kind == ex.LessonKind.WORKED


def test_experience_short_strategy_is_dropped():
    eng = ex.ExperienceEngine()
    assert eng.ingest(_exp(strategy="nmap")) is None


def test_experience_no_evidence_is_dropped():
    eng = ex.ExperienceEngine()
    assert eng.ingest(_exp(results=(), errors=())) is None


def test_experience_recall_requires_context_match():
    eng = ex.ExperienceEngine()
    eng.ingest(_exp())
    hits = eng.recall({"tool": "nmap", "phase": "recon"})
    assert len(hits) == 1
    assert eng.recall({"tool": "burp"}) == []


# ----------------------------------------------------------- curiosity


def test_curiosity_low_score_skipped():
    eng = cu.CuriosityEngine()
    gap = eng.detect(cu.GapKind.UNFAMILIAR_TECH, "ebpf", "user asked")
    score = cu.CuriosityScore(relevance=0.1, usefulness=0.1, gap_size=0.1,
                              urgency=0.1, confidence=0.1, resource_cost=0.9)
    assert eng.consider(gap, score) == cu.Verdict.SKIP_LOW_SCORE


def test_curiosity_high_score_pursued_and_cooldown_enforced():
    eng = cu.CuriosityEngine()
    gap = eng.detect(cu.GapKind.UNFAMILIAR_TECH, "ebpf", "user asked")
    score = cu.CuriosityScore(relevance=0.9, usefulness=0.9, gap_size=0.9,
                              urgency=0.8, confidence=0.9, resource_cost=0.1)
    assert eng.consider(gap, score) == cu.Verdict.PURSUE
    eng.spawn(gap, score)
    # same topic again → cooldown
    gap2 = eng.detect(cu.GapKind.UNFAMILIAR_TECH, "ebpf", "again")
    assert eng.consider(gap2, score) == cu.Verdict.SKIP_COOLDOWN


# ----------------------------------------------------------- temporal graph


def test_temporal_graph_records_and_supersedes():
    g = tg.TemporalKnowledgeGraph()
    prov = tg.Provenance(source="nmap", observed_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
    host = g.upsert_entity(tg.EntityKind.HOST, "10.0.0.1", prov)
    up = g.upsert_entity(tg.EntityKind.CONCEPT, "up", prov)
    down = g.upsert_entity(tg.EntityKind.CONCEPT, "down", prov)
    t1 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 1, 13, 0, 0, tzinfo=timezone.utc)
    f1 = g.record_fact(host, "status", up, provenance=prov, valid_from=t1)
    f2 = g.record_fact(host, "status", down, provenance=prov, valid_from=t2)
    # at t2+30min the newer fact is active
    active = g.facts_about(host.entity_id, active_at=t2.replace(minute=30))
    assert any(f.object_id == down.entity_id for f in active)
    # at t1+30min the earlier fact is still active
    earlier = g.facts_about(host.entity_id, active_at=t1.replace(minute=30))
    assert any(f.object_id == up.entity_id for f in earlier)


# ----------------------------------------------------------- prompt opt


def test_prompt_optimizer_returns_best_scored_program():
    sig = prompt_opt.Signature(name="qa", inputs=("question",), outputs=("answer",))
    dataset = [prompt_opt.Demo(inputs={"question": "q"}, outputs={"answer": "brief"})]

    def runner(prompt, *, temperature, max_tokens):
        return "brief" if "be brief" in prompt else "verbose"

    def metric(expected, actual):
        return 1.0 if expected.get("answer") == actual else 0.0

    opt = prompt_opt.Optimizer(runner=runner, metric=metric, rng_seed=1)
    best_prog, result = opt.optimize(
        sig,
        instructions=("be brief", "be verbose"),
        pool=[],
        dataset=dataset,
        temperatures=(0.0, 0.3),
        max_tokens=(64, 128),
    )
    assert "brief" in best_prog.instruction
    assert result.mean_score == 1.0


# ----------------------------------------------------------- missions


def test_mission_lifecycle_runs_and_completes():
    orch = CognitiveOrchestrator()
    mc = missions.MissionControl(orch)
    m = mc.plan(objective="nmap sweep")
    mc.schedule(m.mid, run_in_s=0.0)
    assert mc.mission(m.mid).state == missions.MissionState.SCHEDULED
    mc.start(m.mid)
    assert mc.mission(m.mid).state == missions.MissionState.RUNNING
    mc.cancel(m.mid)
    assert mc.mission(m.mid).state == missions.MissionState.CANCELLED


def test_mission_cannot_start_after_terminal():
    orch = CognitiveOrchestrator()
    mc = missions.MissionControl(orch)
    m = mc.plan(objective="x")
    mc.cancel(m.mid)
    with pytest.raises(ValueError):
        mc.start(m.mid)


# ----------------------------------------------------------- skills


def test_skills_lifecycle_requires_sandbox_before_approval():
    reg = skills.SkillRegistry()
    s = skills.Skill(
        skill_id="s1",
        name="dir brute",
        description="",
        procedure=["run gobuster"],
        risks=[skills.RiskLevel.NETWORK],
        tests=[skills.SkillTest(name="t", assertion="returns list", expected=True)],
    )
    reg.register(s)
    with pytest.raises(ValueError):
        reg.approve("s1", approver="gabriel")
    ok, failures = reg.sandbox("s1", runner=lambda sk, t: True)
    assert ok and failures == []
    reg.approve("s1", approver="gabriel")
    reg.publish("s1")
    assert reg.get("s1").state == skills.SkillState.PUBLISHED


def test_skills_destructive_needs_approver():
    reg = skills.SkillRegistry()
    s = skills.Skill(skill_id="d", name="wipe", risks=[skills.RiskLevel.DESTRUCTIVE],
                     tests=[skills.SkillTest(name="t", assertion="ok", expected=True)])
    reg.register(s)
    reg.sandbox("d", runner=lambda sk, t: True)
    with pytest.raises(ValueError):
        reg.approve("d", approver="")


# ----------------------------------------------------------- healing


def test_circuit_breaker_opens_and_half_opens_after_cooldown():
    t = {"now": 0.0}
    cb = healing.CircuitBreaker("x", failure_threshold=2, cooldown_s=5.0, clock=lambda: t["now"])
    assert cb.allow()
    cb.on_failure(); cb.on_failure()
    assert cb.state == healing.BreakerState.OPEN
    assert cb.allow() is False
    t["now"] = 6.0
    assert cb.allow()  # transitions to HALF_OPEN
    cb.on_success()
    assert cb.state == healing.BreakerState.CLOSED


def test_exponential_backoff_caps():
    assert healing.exponential_backoff(1, base_s=1.0) == 1.0
    assert healing.exponential_backoff(5, base_s=1.0, cap_s=8.0) == 8.0


def test_healing_engine_records_incident():
    t = {"now": 0.0}
    eng = healing.HealingEngine(clock=lambda: t["now"])
    eng.register("db")
    eng.record_failure("db", "high", "connection refused")
    assert eng.health("db").status != healing.HealthStatus.HEALTHY
    assert len(eng.incidents) == 1


# ----------------------------------------------------------- digital twin


def test_digital_twin_grades_destructive_file_edit_high():
    twin = dt.DigitalTwin()
    twin.declare_dependency("sshd", ["/etc/ssh/sshd_config"])
    change = dt.ProposedChange(
        change_id="c1",
        kind="file_edit",
        targets=["/etc/ssh/sshd_config"],
        reversible=True,
    )
    report = twin.simulate(change, mode=dt.SimulationMode.DEPENDENCY)
    assert report.risk in (dt.RiskGrade.HIGH, dt.RiskGrade.CRITICAL)
    assert "sshd" in report.affected
    assert "human" in report.approvals_required


def test_digital_twin_rollback_for_irreversible():
    twin = dt.DigitalTwin()
    change = dt.ProposedChange(change_id="c2", kind="command", targets=["t"],
                               reversible=False)
    report = twin.simulate(change)
    assert any("snapshot" in line for line in report.rollback_plan)
    assert report.risk in (dt.RiskGrade.HIGH, dt.RiskGrade.CRITICAL)


# ----------------------------------------------------------- learning


def test_competence_map_promotes_on_evidence():
    cm = ln.CompetenceMap()
    cm.declare_domain("pentest")
    for i in range(1, 10):
        cm.record(ln.Evidence(ts=float(i), domain="pentest",
                              signal="solved lab", weight=1.0, polarity=+1))
    c = cm.get("pentest")
    assert c.level in (ln.Level.BEGINNER, ln.Level.INTERMEDIATE)


def test_adaptive_mentor_picks_stretch_exercise():
    cm = ln.CompetenceMap()
    cm.declare_domain("linux")
    beg = ln.Exercise("e1", "linux", ln.Level.BEGINNER, "ls", "lists files")
    inter = ln.Exercise("e2", "linux", ln.Level.INTERMEDIATE, "systemd unit",
                        "writes unit file")
    mentor = ln.AdaptiveMentor([beg, inter])
    c = cm.get("linux")
    picked = mentor.next_for(c, stretch=1)
    assert picked is not None
    assert picked.level == ln.Level.BEGINNER


# ----------------------------------------------------------- context awareness


def test_context_awareness_confidence_ordering():
    aw = ca.ContextAwareness()
    hypo = ca.ContextFact(key="port_22_open", value=True,
                          confidence=ca.Confidence.HYPOTHESIS, source="guess", ts=1.0)
    fact = ca.ContextFact(key="port_22_open", value=True,
                          confidence=ca.Confidence.OBSERVED_FACT, source="nmap", ts=2.0)
    aw.set(hypo); aw.set(fact)
    assert aw.get("port_22_open").confidence == ca.Confidence.OBSERVED_FACT


def test_context_awareness_promote():
    aw = ca.ContextAwareness()
    aw.set(ca.ContextFact(key="k", value=1, confidence=ca.Confidence.HYPOTHESIS,
                          source="guess", ts=1.0))
    updated = aw.promote("k", ca.Confidence.OBSERVED_FACT, "poller", ts=2.0)
    assert updated.confidence == ca.Confidence.OBSERVED_FACT


def test_weighted_confidence_average():
    aw = ca.ContextAwareness()
    aw.set(ca.ContextFact(key="a", value=1, confidence=ca.Confidence.OBSERVED_FACT,
                          source="x", ts=0.0))
    aw.set(ca.ContextFact(key="b", value=1, confidence=ca.Confidence.HYPOTHESIS,
                          source="x", ts=0.0))
    w = aw.weighted_confidence(["a", "b"])
    assert 0.6 <= w <= 0.7


# ----------------------------------------------------------- organic loop


def test_organic_loop_emits_recall_for_weak_context():
    aw = ca.ContextAwareness()
    aw.set(ca.ContextFact(key="k", value=1, confidence=ca.Confidence.HYPOTHESIS,
                          source="x", ts=0.0))
    loop = organic.OrganicLoop(aw, cu.CuriosityEngine(), ex.ExperienceEngine())
    props = loop.tick(now=1.0)
    assert any(p.kind == "recall" for p in props)
