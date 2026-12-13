"""Fixtures of the command unit tests."""

from pathlib import Path

import pytest

from tests.helpers import make_configured_project


@pytest.fixture
def demo_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A standalone demo-app for x86_64 and aarch64, at the working directory."""
    path = make_configured_project(
        tmp_path / "demo-app", '[linux]\narchitectures = ["x86_64", "aarch64"]\n'
    )
    monkeypatch.chdir(path)
    return path
