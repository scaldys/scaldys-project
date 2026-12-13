"""The ``check`` command, for a standalone project and a workspace."""

from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from scaldys_project.cli.cli import app
from tests.helpers import builder_paths

pytestmark = pytest.mark.integration


runner = CliRunner()


def test_check_all_packages(tmp_workspace, monkeypatch):
    """check --all-packages checks each member in order."""
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_check.WindowsBuilder") as builder:
        builder.return_value.env.config.windows.deployment_mode = "wheel_only"
        result = runner.invoke(app, ["check", "--all-packages"])
    assert result.exit_code == 0, result.output
    assert builder_paths(builder) == [tmp_workspace.lib, tmp_workspace.app]
