"""Shared fixtures for the scaldys-project test suite."""

import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from scaldys_project.windows.builder import reset_built_wheels
from tests.helpers import make_member, write_file


@pytest.fixture(autouse=True)
def _windows_host(monkeypatch):
    """The CLI tests act as on a Windows host, whatever OS runs them; a test
    of another host patches ``cmd_build._host`` itself."""
    from scaldys_project.cli.commands import cmd_build

    monkeypatch.setattr(cmd_build, "_host", lambda: "windows")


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
