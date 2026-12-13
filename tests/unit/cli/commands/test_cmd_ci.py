"""Unit tests of ``scaldys_project.cli.commands.cmd_ci``: the commands its steps show."""

import subprocess
from unittest.mock import MagicMock

import pytest

from scaldys_project.cli.commands import cmd_ci, cmd_format
from tests.helpers import completed_ok, logged_commands, write_config, write_file

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


@pytest.mark.parametrize(
    ("command", "shown"),
    [
        (cmd_ci.ci_lint, "uv run ruff check ."),
        (cmd_ci.ci_format, "uv run ruff format --diff ."),
        (cmd_format.format_python, "uv run ruff format ."),
    ],
    ids=["ci lint", "ci format", "format python"],
)
def test_ci_and_format_show_their_commands(tmp_path, monkeypatch, caplog, command, shown):
    write_file(tmp_path / "pyproject.toml", '[project]\nname = "solo"\nversion = "1"\n')
    write_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(subprocess, "run", MagicMock(side_effect=completed_ok))
    command()
    assert logged_commands(caplog) == [f"Command: {shown}"]
