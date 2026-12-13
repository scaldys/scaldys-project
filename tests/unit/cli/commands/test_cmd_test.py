"""Unit tests of ``scaldys_project.cli.commands.cmd_test``: the command it shows."""

from unittest.mock import MagicMock

import pytest

from scaldys_project.cli.commands import cmd_test
from tests.helpers import completed_ok, logged_commands

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


def test_test_shows_its_command_and_folder(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(cmd_test.subprocess, "run", MagicMock(side_effect=completed_ok))
    cmd_test._run(["uv", "run", "pytest"], tmp_path)
    assert logged_commands(caplog) == [f"Command: uv run pytest  (in {tmp_path})"]
