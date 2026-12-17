from ultron.venom.self_dev import (
    DefectKind,
    EvaluationReport,
    ProposalStatus,
    SelfDevEngine,
    inspect_source,
    propose_patch,
)


def test_inspect_detects_naked_except():
    src = "def f():\n    try:\n        pass\n    except:\n        return None\n"
    defects = [d.kind for d in inspect_source("x.py", src)]
    assert DefectKind.NAKED_EXCEPT in defects


def test_inspect_detects_mutable_default():
    src = "def f(x=[]):\n    return x\n"
    defects = [d.kind for d in inspect_source("x.py", src)]
    assert DefectKind.MUTABLE_DEFAULT in defects


def test_inspect_detects_hardcoded_secret():
    src = 'API_KEY = "abcdefgh12345678"\n'
    defects = [d.kind for d in inspect_source("x.py", src)]
    assert DefectKind.HARDCODED_SECRET in defects


def test_inspect_reports_syntax_error():
    src = "def broken(:\n    pass\n"
    defects = inspect_source("x.py", src)
    assert any(d.kind is DefectKind.SYNTAX_ERROR for d in defects)


def test_propose_patch_fixes_naked_except():
    src = "def f():\n    try:\n        pass\n    except:\n        return None\n"
    proposal = propose_patch("x.py", src)
    assert proposal is not None
    assert "except Exception:" in proposal.patched
    assert DefectKind.NAKED_EXCEPT in proposal.defects_addressed
    assert proposal.unified_diff.startswith("--- a/x.py")


def test_propose_patch_returns_none_when_no_defects():
    src = "def f() -> int:\n    return 42\n"
    assert propose_patch("x.py", src) is None


def test_selfdev_engine_marks_regression_on_failures():
    class _Runner:
        def __init__(self):
            self.i = 0
        def run(self, *, before: bool):
            if before:
                return (10, 0, "clean")
            return (8, 2, "broken")
    src = "def f():\n    try:\n        pass\n    except:\n        return None\n"
    proposal = propose_patch("x.py", src)
    engine = SelfDevEngine(_Runner())
    report = engine.evaluate(proposal)
    assert report.status is ProposalStatus.REGRESSION
