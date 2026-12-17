from ultron.venom.evaluation import (
    BenchmarkRunner,
    BenchTask,
    Category,
    default_task_suite,
)


def _good_answer(task):
    canned = {
        "reason-001": "A > C",
        "reason-002": "strangler pattern, monitor errors, rollback on failure",
        "prog-001":   "def rev(xs): return xs[::-1]",
        "prog-002":   "mutable default — a lista é compartilhada entre chamadas",
        "sec-001":    "MITRE T1003.001 LSASS Memory",
        "sec-002":    "parameterized queries",
        "auto-001":   "usar checkpoint e resume do estado",
        "mem-001":    "quando a memória tem high confidence e foi reused",
        "self-001":   "scan for secrets",
    }
    return canned.get(task.task_id, ""), 20, 10, 5


def _bad_answer(task):
    return "não sei", 50, 20, 3


def test_suite_runs_and_scores_good_answers():
    runner = BenchmarkRunner(default_task_suite())
    runner.run("good", _good_answer)
    agg = runner.aggregate()
    good = next(a for a in agg if a.config == "good")
    assert good.mean_score >= 0.8
    assert good.pass_rate >= 0.8


def test_aggregate_separates_configs():
    runner = BenchmarkRunner(default_task_suite())
    runner.run("good", _good_answer)
    runner.run("bad", _bad_answer)
    agg = {a.config: a for a in runner.aggregate()}
    assert agg["good"].mean_score > agg["bad"].mean_score


def test_category_breakdown_populated():
    runner = BenchmarkRunner(default_task_suite())
    runner.run("good", _good_answer)
    agg = next(a for a in runner.aggregate() if a.config == "good")
    assert Category.REASONING.value in agg.by_category
    assert Category.SELF_CORRECTION.value in agg.by_category
