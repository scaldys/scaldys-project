"""Unit tests of ``scaldys_project.common.base``: running and showing a command."""

import sys

import pytest

from scaldys_project.common.utils import format_command
from scaldys_project.platforms.windows import WindowsBuildEnvironment
from tests.helpers import logged_commands

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


def test_run_command_shows_the_command_before_running_it(tmp_workspace, caplog):
    env = WindowsBuildEnvironment(tmp_workspace.lib)
    cmd = [sys.executable, "-c", "print('ran')"]
    out, _ = env.run_command(cmd, "should not fail")
    assert out.strip() == "ran"
    assert logged_commands(caplog) == [f"Command: {format_command(cmd)}"]


def test_run_command_shows_the_command_that_failed(tmp_workspace, caplog):
    env = WindowsBuildEnvironment(tmp_workspace.lib)
    cmd = [sys.executable, "-c", "raise SystemExit(2)"]
    with pytest.raises(RuntimeError, match="expected failure"):
        env.run_command(cmd, "expected failure")
    assert logged_commands(caplog) == [f"Command: {format_command(cmd)}"]
