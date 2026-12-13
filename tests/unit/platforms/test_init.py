"""Unit tests of ``scaldys_project.platforms``: the host platform."""

import sys

import pytest

from scaldys_project.platforms import host_platform

pytestmark = pytest.mark.unit


def test_host_platform():
    expected = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    if not sys.platform.startswith("linux") and sys.platform not in ("win32", "darwin"):
        pytest.skip("an unusual platform")
    assert host_platform() == expected
