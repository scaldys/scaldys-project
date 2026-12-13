"""The ``build`` command: platforms per host and --package / --all-packages."""

from pathlib import Path
from unittest.mock import MagicMock, patch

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


def test_build_linux_on_linux_is_native(project, monkeypatch):
    monkeypatch.setattr(cmd_build, "host_platform", lambda: "linux")
    with patch.object(cmd_build, "LinuxBuilder") as builder:
        result = runner.invoke(app, ["build", "linux", "--arch", "x86_64"])
    assert result.exit_code == 0, result.output
    builder.assert_called_once_with(project, verbose=False, arch="x86_64")
    builder.return_value.build_distribution.assert_called_once()


def test_build_linux_native_forced(project):
    with patch.object(cmd_build, "LinuxBuilder") as builder:
        result = runner.invoke(app, ["build", "linux", "--native", "--arch", "x86_64"])
    assert result.exit_code == 0, result.output
    builder.return_value.build_distribution.assert_called_once()


def test_build_linux_rejects_an_unknown_architecture(project):
    result = runner.invoke(app, ["build", "linux", "--arch", "riscv64"])
    assert result.exit_code != 0


def test_build_windows_needs_windows(project, monkeypatch):
    monkeypatch.setattr(cmd_build, "host_platform", lambda: "linux")
    result = runner.invoke(app, ["build", "windows"])
    assert result.exit_code == 1
    assert "Windows only" in result.output


def test_build_all_builds_the_host_platform(project, monkeypatch):
    monkeypatch.setattr(cmd_build, "host_platform", lambda: "linux")
    with (
        patch.object(cmd_build, "LinuxBuilder") as linux,
        patch.object(cmd_build, "WindowsBuilder") as windows,
    ):
        result = runner.invoke(app, ["build", "all"])
    assert result.exit_code == 0, result.output
    linux.return_value.main.assert_called_once()
    windows.assert_not_called()


def _record_linux_builds(container: MagicMock, native: MagicMock) -> list[tuple[str, bool]]:
    """Make the mocked builds record ``(arch, in a container)``, in the order they run."""
    builds: list[tuple[str, bool]] = []
    container.side_effect = lambda path, arch, **kwargs: builds.append((arch, True))

    def native_build(path: Path, **kwargs: object) -> MagicMock:
        builds.append((str(kwargs["arch"]), False))
        return MagicMock()

    native.side_effect = native_build
    return builds


def test_build_platforms_on_windows(project, monkeypatch):
    with (
        patch.object(cmd_build, "WindowsBuilder") as windows,
        patch.object(cmd_build, "build_in_container") as container,
        patch.object(cmd_build, "LinuxBuilder") as native,
    ):
        builds = _record_linux_builds(container, native)
        result = runner.invoke(app, ["build", "platforms"])
    assert result.exit_code == 0, result.output
    windows.return_value.build_distribution.assert_called_once()
    assert builds == [("x86_64", True), ("aarch64", True)]


def test_build_platforms_on_linux_x86_64(project, monkeypatch):
    monkeypatch.setattr(cmd_build, "host_platform", lambda: "linux")
    monkeypatch.setattr(cmd_build.platform, "machine", lambda: "x86_64")
    with (
        patch.object(cmd_build, "WindowsBuilder") as windows,
        patch.object(cmd_build, "build_in_container") as container,
        patch.object(cmd_build, "LinuxBuilder") as native,
    ):
        builds = _record_linux_builds(container, native)
        result = runner.invoke(app, ["build", "platforms"])
    assert result.exit_code == 0, result.output
    windows.assert_not_called()
    assert builds == [("x86_64", False), ("aarch64", True)]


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
