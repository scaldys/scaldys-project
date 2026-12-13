"""Unit tests of ``scaldys_project.windows.builder``, the former home of the Windows build."""

import pytest

from scaldys_project.common import build
from scaldys_project.platforms import windows as windows_platform
from scaldys_project.windows import builder as shim

pytestmark = pytest.mark.unit


def test_the_former_module_reexports_the_same_objects():
    assert shim.Compiler is build.Compiler
    assert shim.reset_built_wheels is build.reset_built_wheels
    assert shim.WindowsBuilder is windows_platform.WindowsBuilder
    assert shim.Packager is windows_platform.WindowsPackager
