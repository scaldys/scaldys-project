"""The ``build`` command: the --arch and --native options, and --package / --all-packages."""

from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from scaldys_project.cli.cli import app
from scaldys_project.cli.commands import cmd_build
from tests.helpers import builder_paths

pytestmark = pytest.mark.integration


runner = CliRunner()


def test_build_linux_on_windows_uses_a_container(project):
    with patch.object(cmd_build, "build_in_container") as container:
        result = runner.invoke(app, ["build", "linux", "--arch", "aarch64"])
    assert result.exit_code == 0, result.output
    container.assert_called_once_with(project, "aarch64", manylinux="2_28", verbose=False)


def test_build_linux_native_forced(project):
    with patch.object(cmd_build, "LinuxBuilder") as builder:
        result = runner.invoke(app, ["build", "linux", "--native", "--arch", "x86_64"])
    assert result.exit_code == 0, result.output
    builder.return_value.build_distribution.assert_called_once()


def test_build_all_package_selection_order(tmp_workspace, monkeypatch):
    """-p is repeatable and is reordered topologically."""
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_build.WindowsBuilder") as builder:
        result = runner.invoke(app, ["build", "all", "-p", "wsapp", "-p", "wslib"])
    assert result.exit_code == 0, result.output
    assert builder_paths(builder) == [tmp_workspace.lib, tmp_workspace.app]
    assert builder.return_value.main.call_count == 2


def test_build_stops_on_first_failure(tmp_workspace, monkeypatch):
    """A failing member stops the loop; later members are not built."""
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_build.WindowsBuilder") as builder:
        builder.return_value.build_distribution.side_effect = RuntimeError("boom")
        result = runner.invoke(app, ["build", "windows", "--all-packages"])
    assert result.exit_code != 0
    assert builder_paths(builder) == [tmp_workspace.lib]


def test_build_at_virtual_root_without_selection_fails(tmp_workspace, monkeypatch):
    """At a virtual root, no selection exits with code 2 before building anything."""
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_build.WindowsBuilder") as builder:
        result = runner.invoke(app, ["build", "all"])
    assert result.exit_code == 2
    builder.assert_not_called()


def test_build_in_member_uses_that_member(tmp_workspace, monkeypatch):
    """Without a selection, the member at the cwd is built."""
    monkeypatch.chdir(tmp_workspace.lib)
    with patch("scaldys_project.cli.commands.cmd_build.WindowsBuilder") as builder:
        result = runner.invoke(app, ["build", "docs"])
    assert result.exit_code == 0, result.output
    assert builder_paths(builder) == [tmp_workspace.lib]
