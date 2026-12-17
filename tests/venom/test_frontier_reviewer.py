from ultron.venom.frontier import IndependentReviewer, ReviewVerdict
from ultron.venom.frontier.reviewer import ReviewSeverity, ReviewCategory, ReviewFinding


def test_eval_in_solution_is_blocker():
    r = IndependentReviewer().review("executar", "x = eval(user_input)\n# test")
    assert r.verdict is ReviewVerdict.REJECTED
    assert any(f.severity is ReviewSeverity.BLOCKER and f.category is ReviewCategory.SECURITY
               for f in r.findings)


def test_shell_true_is_major():
    r = IndependentReviewer().review("executar", "subprocess.run(cmd, shell=True)\ntest it")
    assert r.verdict is ReviewVerdict.CHANGES_REQUESTED


def test_empty_solution_is_rejected():
    r = IndependentReviewer().review("x", "")
    assert r.verdict is ReviewVerdict.REJECTED


def test_clean_solution_approved_or_approved_with_nits():
    r = IndependentReviewer().review(
        "x",
        "def soma(a, b): return a + b\nassert soma(1,2)==3\n",
    )
    assert r.verdict in (ReviewVerdict.APPROVED, ReviewVerdict.APPROVED_WITH_NITS)


def test_custom_challenge_fn_replaces_defaults():
    def harsh(obj, sol):
        return [ReviewFinding(ReviewSeverity.BLOCKER, ReviewCategory.DESIGN, "não gostei")]
    r = IndependentReviewer(challenge_fn=harsh).review("x", "solução")
    assert r.verdict is ReviewVerdict.REJECTED
