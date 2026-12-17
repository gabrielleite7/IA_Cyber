import os
import textwrap

from ultron.venom.software_eng import (
    SoftwareEngineeringWorkflow,
    WorkflowStep,
    inspect_repo,
    navigate_module,
    summarise_stack_trace,
)


def _write(tmp_path, rel, body):
    full = tmp_path / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(body)
    return str(full)


def test_inspect_repo_counts_languages_and_modules(tmp_path):
    _write(tmp_path, "pyproject.toml", "")
    _write(tmp_path, "README.md", "readme")
    _write(tmp_path, "src/pkg/__init__.py", "")
    _write(tmp_path, "src/pkg/mod.py", textwrap.dedent("""
        import os
        def f():
            return 1
        class A:
            pass
    """).strip() + "\n")
    _write(tmp_path, "tests/test_mod.py", "def test_x(): pass\n")

    profile = inspect_repo(str(tmp_path))
    assert profile.pyproject is True
    assert profile.readme is True
    assert profile.has_tests is True
    assert profile.languages.get("python", 0) >= 3
    assert any(m.classes >= 1 for m in profile.top_modules)


def test_navigate_module_finds_by_name(tmp_path):
    _write(tmp_path, "src/alpha.py", "x = 1\n")
    _write(tmp_path, "src/beta.py", "# references alpha\n")
    hits = navigate_module(str(tmp_path), "alpha")
    paths = [os.path.basename(h) for h in hits]
    assert "alpha.py" in paths
    assert "beta.py" in paths


def test_summarise_stack_trace_picks_project_frame(tmp_path):
    _write(tmp_path, "src/mymod.py", "def f(): raise ValueError('x')\n")
    trace = textwrap.dedent(f'''
        Traceback (most recent call last):
          File "/usr/lib/python3.11/site-packages/pkg.py", line 10, in run
            x = 1
          File "{tmp_path}/src/mymod.py", line 1, in f
            raise ValueError("x")
        ValueError: x
    ''').strip()
    summary = summarise_stack_trace(trace, project_root=str(tmp_path))
    assert summary.exception_type == "ValueError"
    assert summary.hotspot is not None
    assert summary.hotspot.function == "f"
    assert summary.is_third_party_only is False


def test_summarise_stack_trace_third_party_only(tmp_path):
    trace = textwrap.dedent('''
        Traceback (most recent call last):
          File "/usr/lib/foo.py", line 10, in run
            pass
        RuntimeError: boom
    ''').strip()
    summary = summarise_stack_trace(trace, project_root=str(tmp_path))
    assert summary.is_third_party_only is True


def test_workflow_enforces_pending_until_complete():
    w = SoftwareEngineeringWorkflow()
    assert not w.is_complete()
    assert WorkflowStep.REPO_INSPECTION in w.pending()
    for step in WorkflowStep:
        w.record(step, "ok")
    assert w.is_complete()


def test_workflow_rejects_invalid_status():
    w = SoftwareEngineeringWorkflow()
    import pytest
    with pytest.raises(ValueError):
        w.record(WorkflowStep.REPO_INSPECTION, "weird")
