"""Unit tests of ``scaldys_project.cli.commands.cmd_check``: what the check covers."""

from unittest.mock import MagicMock

import pytest

from scaldys_project.cli.commands import cmd_check
from tests.helpers import make_configured_project, write_file

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


def _check() -> None:
    cmd_check.check(verbose=False, packages=None, all_packages=False)


def _windows_builder(monkeypatch: pytest.MonkeyPatch, mode: str) -> MagicMock:
    """Replace the Windows builder by a mock of a project in *mode*; return the class."""
    builder = MagicMock()
    builder.return_value.env.config.windows.deployment_mode = mode
    monkeypatch.setattr(cmd_check, "WindowsBuilder", builder)
    return builder


def test_check_without_a_project_version_explains_what_is_missing(tmp_path, monkeypatch, caplog):
    write_file(tmp_path / "pyproject.toml", '[project]\nname = "x"\n')
    write_file(tmp_path / "scaldys-project.toml", '[app]\ndeployment_mode = "wheel_only"\n')
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit) as stopped:
        _check()

    assert stopped.value.code == 1
    assert "Cannot read project metadata" in caplog.text


@pytest.mark.parametrize(
    ("mode", "installer"), [("wheel_only", False), ("pyinstaller", True), ("pyruntime", True)]
)
def test_check_requires_an_installer_script_for_an_app(
    tmp_path, monkeypatch, caplog, mode, installer
):
    monkeypatch.chdir(make_configured_project(tmp_path / "demo-app"))
    builder = _windows_builder(monkeypatch, mode)

    _check()

    builder.return_value.env.check_compliance.assert_called_once_with(
        require_exe=True, require_installer=installer
    )
    assert "Project is compliant" in caplog.text


def _linux_environment(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Replace the Linux build environment by a mock; return the class."""
    linux_env = MagicMock()
    monkeypatch.setattr(cmd_check, "LinuxBuildEnvironment", linux_env)
    return linux_env


def test_check_covers_linux_when_the_project_packages_for_it(tmp_path, monkeypatch):
    """The Linux check runs for the first configured architecture."""
    path = make_configured_project(
        tmp_path / "demo-app",
        '[linux]\ndeployment_mode = "pyinstaller"\narchitectures = ["aarch64", "x86_64"]\n',
    )
    monkeypatch.chdir(path)
    _windows_builder(monkeypatch, "wheel_only")
    linux_env = _linux_environment(monkeypatch)

    _check()

    linux_env.assert_called_once_with(path, False, arch="aarch64")
    linux_env.return_value.check_compliance.assert_called_once_with(require_exe=True)


def test_check_skips_linux_for_a_wheel_only_linux_build(tmp_path, monkeypatch):
    path = make_configured_project(
        tmp_path / "demo-app", '[linux]\ndeployment_mode = "wheel_only"\n'
    )
    monkeypatch.chdir(path)
    _windows_builder(monkeypatch, "pyinstaller")
    linux_env = _linux_environment(monkeypatch)

    _check()

    linux_env.assert_not_called()
