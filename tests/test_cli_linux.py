"""The Linux commands: build linux, build platforms, build all per host, clean linux, check."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from scaldys_project.cli.cli import app
from scaldys_project.cli.commands import cmd_build

runner = CliRunner()


def _project(root: Path, toml: str = "") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo-app"\nversion = "1.0.0"\n', encoding="utf-8"
    )
    (root / "scaldys-project.toml").write_text(toml, encoding="utf-8")
    return root


@pytest.fixture
def project(tmp_path, monkeypatch):
    path = _project(tmp_path / "demo-app", '[linux]\narchitectures = ["x86_64", "aarch64"]\n')
    monkeypatch.chdir(path)
    return path


def test_build_linux_on_windows_uses_a_container(project):
    with patch.object(cmd_build, "build_in_container") as container:
        result = runner.invoke(app, ["build", "linux", "--arch", "aarch64"])
    assert result.exit_code == 0, result.output
    container.assert_called_once_with(project, "aarch64", manylinux="2_28", verbose=False)


def test_build_linux_on_linux_is_native(project, monkeypatch):
    monkeypatch.setattr(cmd_build, "_host", lambda: "linux")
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
    monkeypatch.setattr(cmd_build, "_host", lambda: "linux")
    result = runner.invoke(app, ["build", "windows"])
    assert result.exit_code == 1
    assert "Windows only" in result.output


def test_build_all_builds_the_host_platform(project, monkeypatch):
    monkeypatch.setattr(cmd_build, "_host", lambda: "linux")
    with (
        patch.object(cmd_build, "LinuxBuilder") as linux,
        patch.object(cmd_build, "WindowsBuilder") as windows,
    ):
        result = runner.invoke(app, ["build", "all"])
    assert result.exit_code == 0, result.output
    linux.return_value.main.assert_called_once()
    windows.assert_not_called()


def test_build_platforms_on_windows(project, monkeypatch):
    calls: list[tuple] = []
    monkeypatch.setattr(
        cmd_build,
        "_build_linux_one",
        lambda path, arch, container, verbose: calls.append((arch, container)),
    )
    with patch.object(cmd_build, "WindowsBuilder") as windows:
        result = runner.invoke(app, ["build", "platforms"])
    assert result.exit_code == 0, result.output
    windows.return_value.build_distribution.assert_called_once()
    assert calls == [("x86_64", True), ("aarch64", True)]


def test_build_platforms_on_linux_x86_64(project, monkeypatch):
    monkeypatch.setattr(cmd_build, "_host", lambda: "linux")
    monkeypatch.setattr(cmd_build.platform, "machine", lambda: "x86_64")
    calls: list[tuple] = []
    monkeypatch.setattr(
        cmd_build,
        "_build_linux_one",
        lambda path, arch, container, verbose: calls.append((arch, container)),
    )
    with patch.object(cmd_build, "WindowsBuilder") as windows:
        result = runner.invoke(app, ["build", "platforms"])
    assert result.exit_code == 0, result.output
    windows.assert_not_called()
    assert calls == [("x86_64", False), ("aarch64", True)]


def test_clean_linux_cleans_every_architecture(project):
    with patch("scaldys_project.cli.commands.cmd_clean.LinuxBuilder") as builder:
        result = runner.invoke(app, ["clean", "linux"])
    assert result.exit_code == 0, result.output
    assert [c.kwargs["arch"] for c in builder.call_args_list] == ["x86_64", "aarch64"]
    with patch("scaldys_project.cli.commands.cmd_clean.LinuxBuilder") as builder:
        runner.invoke(app, ["clean", "linux", "--arch", "aarch64"])
    assert [c.kwargs["arch"] for c in builder.call_args_list] == ["aarch64"]


def test_check_includes_linux_when_the_project_packages_for_it(tmp_path, monkeypatch):
    path = _project(tmp_path / "demo-app", '[linux]\ndeployment_mode = "pyinstaller"\n')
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
