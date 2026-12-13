"""Unit tests of ``scaldys_project.cli.commands.cmd_test``: the command it shows."""

from unittest.mock import MagicMock

import pytest

from scaldys_project.cli.commands import cmd_test
from scaldys_project.common.utils import format_command
from tests.helpers import completed_ok, logged_commands, write_config, write_file

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


def test_test_shows_its_command_and_folder(tmp_path, monkeypatch, caplog):
    write_file(tmp_path / "pyproject.toml", '[project]\nname = "solo"\nversion = "1"\n')
    write_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(cmd_test.subprocess, "run", run)
    cmd_test.test(packages=None, all_packages=False)
    cmd = run.call_args.args[0]
    assert cmd[:3] == ["uv", "run", "pytest"]
    assert logged_commands(caplog) == [f"Command: {format_command(cmd)}  (in {tmp_path})"]
