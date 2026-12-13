import io

import pytest
from rich.console import Console

from llm_spend.cli import ExitCode, main


def run(argv, clock, env=None):
    out = io.StringIO()
    console = Console(file=out, width=120, force_terminal=False, color_system=None)
    code = main(argv, console=console, clock=clock, env=env or {})
    return code, out.getvalue()


def test_demo_renders_dashboard(clock):
    code, out = run(["demo"], clock)
    assert code == ExitCode.OK
    assert "LLM Spend" in out
    assert "claude-opus-5-5" in out
    assert "Spike on" in out


def test_fail_over_budget_exit_code(clock):
    code, _ = run(["demo", "--budget", "100", "--fail-over-budget"], clock)
    assert code == ExitCode.OVER_BUDGET


def test_report_without_keys_explains_and_fails(clock):
    code, out = run(["report"], clock)
    assert code == ExitCode.ERROR
    assert "OPENAI_ADMIN_KEY" in out and "ANTHROPIC_ADMIN_KEY" in out


def test_export(tmp_path, clock):
    target = tmp_path / "rows.json"
    code, out = run(["demo", "--days", "7", "--export", str(target)], clock)
    assert code == ExitCode.OK
    assert target.exists() and "Exported" in out


@pytest.mark.parametrize("argv", [["demo", "--days", "0"], ["demo", "--budget", "-5"], ["demo", "--export", "x.xlsx"]])
def test_invalid_arguments_are_rejected(argv, clock):
    with pytest.raises(SystemExit) as exc:
        run(argv, clock)
    assert exc.value.code == 2
