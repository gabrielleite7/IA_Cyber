from ultron.venom.kali.observer import (
    CommandState,
    ShellObserver,
    run_in_pty,
)

BEL = "\x07"


def _marker(code: str) -> str:
    return f"\x1b]{code}{BEL}"


def test_lifecycle_success():
    obs = ShellObserver()
    states: list[CommandState] = []
    obs.on_event(lambda c: states.append(c.state))

    obs.feed(_marker("133;A"))          # prompt shown
    obs.feed(_marker("133;B"))          # input begins (typing)
    obs.feed(_marker("633;E;nmap -sV 10.0.0.5"))  # submitted
    obs.feed(_marker("133;C"))          # running
    obs.feed("Starting Nmap...\nPORT   STATE\n80/tcp open\n")
    obs.feed(_marker("133;D;0"))        # finished ok

    assert CommandState.TYPING in states
    assert CommandState.SUBMITTED in states
    assert CommandState.RUNNING in states
    assert states[-1] == CommandState.COMPLETED
    done = obs.history[-1]
    assert done.command == "nmap -sV 10.0.0.5"
    assert done.exit_code == 0
    assert "80/tcp open" in done.output
    assert done.tool is not None and done.tool.name == "nmap"


def test_lifecycle_failure():
    obs = ShellObserver()
    obs.feed(_marker("133;A") + _marker("133;B"))
    obs.feed(_marker("633;E;nmap -sS 10.0.0.5"))
    obs.feed(_marker("133;C"))
    obs.feed("you requested a scan type which requires root\n")
    obs.feed(_marker("133;D;1"))
    cmd = obs.history[-1]
    assert cmd.state == CommandState.FAILED
    assert cmd.exit_code == 1


def test_typed_not_executed_is_not_completed():
    obs = ShellObserver()
    obs.feed(_marker("133;A") + _marker("133;B"))
    obs.feed(_marker("633;E;rm -rf /"))  # submitted but never ran
    # No C / D markers: must NOT be treated as executed.
    assert obs.current.state == CommandState.SUBMITTED
    assert obs.current.exit_code is None
    assert obs.history == []


def test_run_in_pty_captures_output_and_exit():
    res = run_in_pty("echo venom-pty", timeout=10)
    assert res.exit_code == 0
    assert "venom-pty" in res.output


def test_run_in_pty_nonzero_exit():
    res = run_in_pty(["sh", "-c", "exit 3"], timeout=10)
    assert res.exit_code == 3
