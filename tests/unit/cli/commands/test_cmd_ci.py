"""Unit tests of ``scaldys_project.cli.commands.cmd_ci``: the commands its steps show."""

import subprocess
from unittest.mock import MagicMock

import pytest

from scaldys_project.cli.commands import cmd_ci, cmd_format
from tests.helpers import completed_ok, logged_commands

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


@pytest.mark.parametrize("run_step", [cmd_ci._run, cmd_ci._run_format_diff, cmd_format._run])
def test_ci_and_format_show_their_commands(tmp_path, monkeypatch, caplog, run_step):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(subprocess, "run", MagicMock(side_effect=completed_ok))
    run_step(["uv", "run", "ruff", "check", "."])
    assert logged_commands(caplog) == ["Command: uv run ruff check ."]
