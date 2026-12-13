"""Shared fixtures for the scaldys-project test suite."""

import logging
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from scaldys_project.common.base import BaseBuildEnvironment
from scaldys_project.common.build import reset_built_wheels
from tests.helpers import FakeUv, make_configured_project, make_member, write_file


@pytest.fixture(autouse=True)
def _windows_host(monkeypatch):
    """The CLI tests act as on a Windows host, whatever OS runs them; a test
    of another host patches ``cmd_build.host_platform`` itself."""
    from scaldys_project.cli.commands import cmd_build

    monkeypatch.setattr(cmd_build, "host_platform", lambda: "windows")


@pytest.fixture(autouse=True)
def _fresh_wheel_cache():
    """Each test starts with an empty per-process internal-wheel cache."""
    reset_built_wheels()
    yield
    reset_built_wheels()


@pytest.fixture
def tmp_workspace(tmp_path: Path) -> SimpleNamespace:
    """
    A virtual uv workspace with two members.

    - ``packages/wslib`` — library (``wheel_only``), no ``__main__``.
    - ``packages/wsapp`` — app (``pyinstaller``), depends on ``wslib>=0.1``
      through a ``{ workspace = true }`` source.

    The root holds ``.python-version`` and a ``scaldys-project.toml`` with
    workspace defaults.
    """
    root = tmp_path / "ws"
    write_file(
        root / "pyproject.toml",
        '[tool.uv.workspace]\nmembers = ["packages/*"]\n',
    )
    write_file(root / ".python-version", "3.13\n")
    write_file(
        root / "scaldys-project.toml",
        '[cython]\nsource_root = "src"\n\n'
        '[docs]\npublic_doc_dirs = ["manual"]\n\n'
        '[format]\nmarkdown_targets = ["README.md"]\n',
    )
    lib = make_member(root, "wslib", version="0.1.0", mode="wheel_only")
    app = make_member(
        root,
        "wsapp",
        version="0.2.0",
        mode="pyinstaller",
        dependencies=["wslib>=0.1"],
        workspace_sources=["wslib"],
        main=True,
    )
    return SimpleNamespace(root=root.resolve(), lib=lib.resolve(), app=app.resolve())


@pytest.fixture
def info_logs(caplog: pytest.LogCaptureFixture) -> None:
    """Capture log records from INFO up, for tests that check what a command logs."""
    caplog.set_level(logging.INFO)


@pytest.fixture
def fake_uv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeUv:
    """
    A fake ``uv`` that records the commands of every build environment.

    ``shutil.which`` is patched so that only ``uv`` is found, as the fake; every other
    tool (Inno Setup, PyInstaller, ...) is not found. ``run_command`` of every
    environment records its command instead of running it (see `FakeUv`).
    """
    uv = FakeUv(exe=str(write_file(tmp_path / "fake-bin" / "uv.exe")))
    monkeypatch.setattr(shutil, "which", lambda name: uv.exe if name == "uv" else None)

    def run_command(
        env: BaseBuildEnvironment, cmd: list[str], err_msg: str, cwd: Path | None = None
    ) -> tuple[str, str]:
        return uv.run_command(env, cmd, err_msg, cwd)

    monkeypatch.setattr(BaseBuildEnvironment, "run_command", run_command)
    return uv


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A standalone demo-app for x86_64 and aarch64, at the cwd."""
    path = make_configured_project(
        tmp_path / "demo-app", '[linux]\narchitectures = ["x86_64", "aarch64"]\n'
    )
    monkeypatch.chdir(path)
    return path
