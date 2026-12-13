"""The ``check`` command, for a standalone project and a workspace."""

from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from scaldys_project.cli.cli import app
from tests.helpers import builder_paths, make_configured_project

pytestmark = pytest.mark.integration


runner = CliRunner()


def test_check_includes_linux_when_the_project_packages_for_it(tmp_path, monkeypatch):
    path = make_configured_project(
        tmp_path / "demo-app", '[linux]\ndeployment_mode = "pyinstaller"\n'
    )
    monkeypatch.chdir(path)
    win = MagicMock()
    win.env.config.windows.deployment_mode = "wheel_only"
    with (
        patch("scaldys_project.cli.commands.cmd_check.WindowsBuilder", return_value=win),
        patch("scaldys_project.cli.commands.cmd_check.LinuxBuildEnvironment") as linux,
    ):
        result = runner.invoke(app, ["check"])
    assert result.exit_code == 0, result.output
    linux.assert_called_once_with(path, False, arch="x86_64")
    linux.return_value.check_compliance.assert_called_once_with(require_exe=True)


def test_check_all_packages(tmp_workspace, monkeypatch):
    """check --all-packages checks each member in order."""
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_check.WindowsBuilder") as builder:
        builder.return_value.env.config.windows.deployment_mode = "wheel_only"
        result = runner.invoke(app, ["check", "--all-packages"])
    assert result.exit_code == 0, result.output
    assert builder_paths(builder) == [tmp_workspace.lib, tmp_workspace.app]
