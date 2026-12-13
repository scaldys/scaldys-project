"""The C toolchain checks against the compilers of the host that runs the tests."""

import subprocess
import sys
from pathlib import Path

import pytest

from scaldys_project.common import compiler_check
from scaldys_project.common.compiler_check import find_msvc, linux_toolchain_issues

pytestmark = pytest.mark.integration


@pytest.mark.skipif(sys.platform != "win32", reason="MSVC is looked for on Windows")
def test_find_msvc_on_this_host_agrees_with_vswhere():
    """What find_msvc reports exists; GitHub's Windows runners have MSVC."""
    found = find_msvc()
    if found is None:
        vswhere = compiler_check.vswhere_path()
        if vswhere.is_file():
            out = subprocess.run(
                [str(vswhere), "-products", "*", "-requires", compiler_check.MSVC_COMPONENT],
                capture_output=True,
                text=True,
                check=False,
            ).stdout
            assert "installationPath" not in out
    else:
        assert Path(found).exists()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="a native Linux toolchain")
def test_linux_toolchain_on_this_host():
    """The interpreter running the tests: its headers and compiler are found as they are."""
    issues = linux_toolchain_issues()
    has_headers = (compiler_check.python_headers_dir() / "Python.h").is_file()
    assert any("Python.h" in issue for issue in issues) is not has_headers
