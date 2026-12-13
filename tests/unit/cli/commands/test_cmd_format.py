"""Unit tests of ``scaldys_project.cli.commands.cmd_format``: the formatters and their output."""

import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import typer

from scaldys_project.cli.commands import cmd_format
from tests.helpers import completed_ok, logged_commands, write_config, write_file

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


@pytest.fixture
def solo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A standalone project with a README.md to format, at the working directory."""
    write_file(tmp_path / "pyproject.toml", '[project]\nname = "solo"\nversion = "1"\n')
    write_file(tmp_path / "README.md", "# solo\n")
    write_config(tmp_path, '[format]\nmarkdown_targets = ["README.md"]\n')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _formatters(monkeypatch: pytest.MonkeyPatch, **exit_codes: int) -> MagicMock:
    """
    Replace ``subprocess.run``: each formatter (``ruff``, ``mdformat``) exits with its
    code in *exit_codes*, 0 by default. Return the mock.
    """

    def run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, exit_codes.get(cmd[2], 0), "", "")

    mock = MagicMock(side_effect=run)
    monkeypatch.setattr(subprocess, "run", mock)
    return mock


def test_format_python_runs_ruff_format_at_the_root(solo, monkeypatch, caplog):
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(subprocess, "run", run)

    cmd_format.format_python()

    assert logged_commands(caplog) == ["Command: uv run ruff format ."]
    assert run.call_args.kwargs["cwd"] == solo


def test_format_python_exits_with_the_code_of_ruff(solo, monkeypatch):
    _formatters(monkeypatch, ruff=2)

    with pytest.raises(typer.Exit) as stopped:
        cmd_format.format_python()

    assert stopped.value.exit_code == 2


def test_the_formatter_output_is_shown_as_plain_text(solo, monkeypatch, caplog):
    """Colour codes and blank lines are dropped, and Rich markup is shown literally."""
    output = "\x1b[1m1 file reformatted\x1b[0m\n\n[bold]not markup[/bold]\n"
    monkeypatch.setattr(
        subprocess, "run", MagicMock(return_value=subprocess.CompletedProcess([], 0, output, ""))
    )

    cmd_format.format_python()

    shown = caplog.records[-1].getMessage()
    assert shown == "  1 file reformatted\n  \\[bold]not markup\\[/bold]"


def test_format_markdown_formats_the_configured_files(solo, monkeypatch, caplog):
    _formatters(monkeypatch)

    cmd_format.format_markdown()

    assert logged_commands(caplog) == ["Command: uv run mdformat README.md"]


def test_format_markdown_without_files_runs_nothing(solo, monkeypatch, caplog):
    write_config(solo, "[format]\nmarkdown_targets = []\n")
    run = _formatters(monkeypatch)

    cmd_format.format_markdown()

    run.assert_not_called()
    assert "No markdown files to format" in caplog.text


def test_format_all_formats_python_and_markdown(solo, monkeypatch, caplog):
    run = _formatters(monkeypatch)

    cmd_format.format_all()

    assert [c.args[0][2] for c in run.call_args_list] == ["ruff", "mdformat"]
    assert "All files formatted" in caplog.text


@pytest.mark.parametrize(
    ("failing", "named"),
    [
        ({"ruff": 1}, "Python"),
        ({"mdformat": 1}, "Markdown"),
        ({"ruff": 1, "mdformat": 1}, "Python, Markdown"),
    ],
    ids=["python", "markdown", "both"],
)
def test_format_all_goes_on_after_a_failure_and_names_it(solo, monkeypatch, caplog, failing, named):
    run = _formatters(monkeypatch, **failing)

    with pytest.raises(typer.Exit) as stopped:
        cmd_format.format_all()

    assert stopped.value.exit_code == 1
    assert run.call_count == 2
    assert f"Formatting failed in: {named}" in caplog.text


def test_format_all_reports_a_formatter_that_cannot_start(solo, monkeypatch, caplog):
    monkeypatch.setattr(subprocess, "run", MagicMock(side_effect=FileNotFoundError("uv")))

    with pytest.raises(typer.Exit):
        cmd_format.format_all()

    assert "unexpected error" in caplog.text
    assert "Formatting failed in: Python, Markdown" in caplog.text
