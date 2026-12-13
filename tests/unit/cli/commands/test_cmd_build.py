"""Unit tests of ``scaldys_project.cli.commands.cmd_build``: the builds each command runs."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import DEFAULT, MagicMock, call

import pytest
import typer

from scaldys_project.cli.commands import cmd_build
from tests.helpers import make_configured_project

pytestmark = pytest.mark.unit

#: The options every build command takes, at their defaults.
DEFAULTS = {"verbose": False, "packages": None, "all_packages": False}


@pytest.fixture
def builders(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """
    The Windows, native Linux and container builds, replaced by mocks.

    ``linux_builds`` records ``(arch, in a container)`` of every Linux build, in the
    order they run.
    """
    mocks = SimpleNamespace(
        windows=MagicMock(), linux=MagicMock(), container=MagicMock(), linux_builds=[]
    )

    def native(path: Path, **kwargs: object) -> object:
        mocks.linux_builds.append((kwargs.get("arch"), False))  # build all: the host's
        return DEFAULT

    mocks.linux.side_effect = native
    mocks.container.side_effect = lambda path, arch, **kwargs: mocks.linux_builds.append(
        (arch, True)
    )
    monkeypatch.setattr(cmd_build, "WindowsBuilder", mocks.windows)
    monkeypatch.setattr(cmd_build, "LinuxBuilder", mocks.linux)
    monkeypatch.setattr(cmd_build, "build_in_container", mocks.container)
    return mocks


def _host(monkeypatch: pytest.MonkeyPatch, system: str, machine: str = "x86_64") -> None:
    monkeypatch.setattr(cmd_build, "host_platform", lambda: system)
    monkeypatch.setattr(cmd_build.platform, "machine", lambda: machine)


@pytest.mark.parametrize(
    ("host", "used", "unused"),
    [("windows", "windows", "linux"), ("linux", "linux", "windows")],
    ids=["windows", "linux"],
)
def test_build_all_runs_the_full_build_of_the_host(
    project, monkeypatch, builders, host, used, unused
):
    _host(monkeypatch, host)

    cmd_build.build_all(**DEFAULTS)

    getattr(builders, used).return_value.main.assert_called_once()
    getattr(builders, unused).assert_not_called()


def test_build_all_rejects_a_host_without_a_build(project, monkeypatch, builders):
    _host(monkeypatch, "darwin")

    with pytest.raises(typer.BadParameter, match="darwin"):
        cmd_build.build_all(**DEFAULTS)


def test_build_docs_checks_for_sphinx_before_it_builds(project, builders):
    cmd_build.build_docs(**DEFAULTS)

    assert builders.windows.return_value.mock_calls == [
        call.env.pre_flight_checks(require_sphinx=True),
        call.build_docs(),
    ]


def test_build_windows_builds_the_distribution(project, builders):
    cmd_build.build_windows(**{**DEFAULTS, "verbose": True})

    builders.windows.assert_called_once_with(project, verbose=True)
    builders.windows.return_value.build_distribution.assert_called_once()


def test_build_windows_refuses_another_host(project, monkeypatch, capsys, builders):
    _host(monkeypatch, "linux")

    with pytest.raises(typer.Exit) as stopped:
        cmd_build.build_windows(**DEFAULTS)

    assert stopped.value.exit_code == 1
    assert "runs on Windows only; this host is linux" in capsys.readouterr().out
    builders.windows.assert_not_called()


def test_build_linux_rejects_an_unknown_architecture(project, builders):
    with pytest.raises(typer.BadParameter, match="riscv64"):
        cmd_build.build_linux(arch="riscv64", container=None, **DEFAULTS)


@pytest.mark.parametrize(("machine", "arch"), [("AMD64", "x86_64"), ("arm64", "aarch64")])
def test_build_linux_builds_the_host_architecture_by_default(
    project, monkeypatch, builders, machine, arch
):
    _host(monkeypatch, "linux", machine)

    cmd_build.build_linux(arch=None, container=None, **DEFAULTS)

    assert builders.linux_builds == [(arch, False)]


@pytest.mark.parametrize(
    ("host", "container", "in_container"),
    [
        ("windows", None, True),
        ("linux", None, False),
        ("windows", False, False),
        ("linux", True, True),
    ],
    ids=["windows default", "linux default", "--native", "--container"],
)
def test_build_linux_builds_natively_or_in_a_container(
    project, monkeypatch, builders, host, container, in_container
):
    _host(monkeypatch, host)

    cmd_build.build_linux(arch="aarch64", container=container, **DEFAULTS)

    assert builders.linux_builds == [("aarch64", in_container)]


def test_build_linux_in_a_container_uses_the_configured_manylinux(tmp_path, monkeypatch, builders):
    path = make_configured_project(tmp_path / "demo-app", '[linux]\nmanylinux = "2_34"\n')
    monkeypatch.chdir(path)

    cmd_build.build_linux(arch="x86_64", container=True, **DEFAULTS)

    builders.container.assert_called_once_with(path, "x86_64", manylinux="2_34", verbose=False)


@pytest.mark.parametrize(
    ("host", "machine", "windows", "linux"),
    [
        ("windows", "AMD64", True, [("x86_64", True), ("aarch64", True)]),
        ("linux", "x86_64", False, [("x86_64", False), ("aarch64", True)]),
        ("linux", "aarch64", False, [("x86_64", True), ("aarch64", False)]),
    ],
    ids=["windows", "linux x86_64", "linux aarch64"],
)
def test_build_platforms_builds_what_the_host_can(
    project: Path, monkeypatch, builders, host, machine, windows, linux
):
    """
    Windows natively on Windows; the host's architecture natively, the others in
    containers, in the order of ``[linux] architectures``.
    """
    _host(monkeypatch, host, machine)

    cmd_build.build_platforms(**DEFAULTS)

    assert builders.windows.return_value.build_distribution.called is windows
    assert builders.linux_builds == linux
