"""A real PyInstaller build on Windows, console or windowed."""

import sys
from pathlib import Path

import pytest

from scaldys_project.common.build import Compiler
from scaldys_project.platforms.windows import WindowsBuildEnvironment
from tests.helpers import make_member

pytestmark = [pytest.mark.integration, pytest.mark.slow]


_PE_SUBSYSTEM_GUI = 2


_PE_SUBSYSTEM_CONSOLE = 3


def _pe_subsystem(exe: Path) -> int:
    """The Subsystem field of a PE executable's optional header."""
    data = exe.read_bytes()
    pe = int.from_bytes(data[0x3C:0x40], "little")
    assert data[pe : pe + 4] == b"PE\0\0"
    # Signature (4) + COFF header (20), then Subsystem at offset 68 of the optional header.
    return int.from_bytes(data[pe + 24 + 68 : pe + 24 + 70], "little")


@pytest.mark.slow
@pytest.mark.skipif(sys.platform != "win32", reason="a Windows PyInstaller build")
@pytest.mark.parametrize(
    ("setting", "subsystem"),
    [("", _PE_SUBSYSTEM_CONSOLE), ("console = false\n", _PE_SUBSYSTEM_GUI)],
)
def test_real_pyinstaller_build_console_or_windowed(tmp_path, setting, subsystem):
    """console = false really produces a GUI executable (no console window)."""
    project = make_member(tmp_path, "guiapp", version="1.0.0", mode="pyinstaller", main=True)
    (project / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "pyinstaller"\n' + setting
    )
    env = WindowsBuildEnvironment(project)
    if not env.pyinstaller_exe_path.is_file():
        pytest.skip("PyInstaller is not installed")
    compiler = Compiler(env)
    compiler.run_cython()
    compiler.run_pyinstaller()

    exe = env.dist_exe_dir_path / "bin" / "guiapp.exe"
    assert exe.is_file()
    assert _pe_subsystem(exe) == subsystem
