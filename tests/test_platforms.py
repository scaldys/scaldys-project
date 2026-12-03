"""The platforms and the shared pipeline: the structure of the builders."""

import sys

import pytest

from scaldys_project.common import build
from scaldys_project.platforms import host_platform
from scaldys_project.platforms import windows as windows_platform
from scaldys_project.windows import builder as shim


def test_host_platform():
    expected = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    if not sys.platform.startswith("linux") and sys.platform not in ("win32", "darwin"):
        pytest.skip("an unusual platform")
    assert host_platform() == expected


def test_the_former_module_reexports_the_same_objects():
    assert shim.Compiler is build.Compiler
    assert shim.reset_built_wheels is build.reset_built_wheels
    assert shim.WindowsBuilder is windows_platform.WindowsBuilder
    assert shim.Packager is windows_platform.WindowsPackager


def test_the_windows_environment_is_a_build_environment():
    assert issubclass(windows_platform.WindowsBuildEnvironment, build.BuildEnvironment)
