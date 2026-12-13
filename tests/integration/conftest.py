"""Fixtures of the integration tests."""

from pathlib import Path

import pytest

from tests.helpers import make_configured_project


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A standalone demo-app for x86_64 and aarch64, at the cwd."""
    path = make_configured_project(
        tmp_path / "demo-app", '[linux]\narchitectures = ["x86_64", "aarch64"]\n'
    )
    monkeypatch.chdir(path)
    return path
