"""Fixtures of the unit tests."""

import shutil
from pathlib import Path

import pytest

from scaldys_project.common.base import BaseBuildEnvironment
from tests.helpers import FakeUv, write_file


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
