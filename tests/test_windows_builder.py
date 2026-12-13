"""Tests for the offline PythonRuntime build in ``scaldys_project.windows.builder``."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from scaldys_project.windows.builder import Compiler, Packager, WindowsBuildEnvironment
from tests.helpers import FAKE_UV_EXE, make_member


def _install_cmd(run_command: MagicMock) -> list[str]:
    """Return the command of the last ``run_command`` call (the package install step)."""
    return run_command.call_args_list[-1].args[0]


# ---------------------------------------------------------------------------
# Unit tests — Packager._build_pyruntime with a mocked environment
# ---------------------------------------------------------------------------


def _mock_env(tmp_path: Path) -> MagicMock:
    """Build a mocked WindowsBuildEnvironment rooted at *tmp_path*."""
    (tmp_path / ".python-version").write_text("3.13\n")
    env = MagicMock()
    env.project_name = "my-app"
    env.requirement = "my-app"  # with [app] bundle_extras: "my-app[a,b]"
    env.python_version_file_path = tmp_path / ".python-version"
    env.artifacts_dir_path = tmp_path / "artifacts"
    env.pyruntime_dir_path = tmp_path / "artifacts" / "windows-x86_64" / "pyruntime"
    env.dist_wheels_dir_path = tmp_path / "dist"
    return env


def test_build_pyruntime_installs_project_wheel(tmp_path):
    """The install step installs the project's own package and pyyaml from dist/."""
    env = _mock_env(tmp_path)
    with patch("scaldys_project.windows.builder.shutil.which", return_value=FAKE_UV_EXE):
        Packager(env)._build_pyruntime()

    cmd = _install_cmd(env.run_command)
    python_exe = tmp_path / "artifacts" / "windows-x86_64" / "pyruntime" / "Scripts" / "python.exe"
    assert cmd[:3] == [FAKE_UV_EXE, "pip", "install"]
    assert cmd[cmd.index("--python") + 1] == str(python_exe)
    assert cmd[cmd.index("--find-links") + 1] == str(tmp_path / "dist")
    assert cmd[-2:] == ["my-app", "pyyaml"]
    assert "softspin" not in cmd


def test_build_pyruntime_installs_the_bundled_extras(tmp_path):
    env = _mock_env(tmp_path)
    env.requirement = "my-app[report,demos]"
    with patch("scaldys_project.windows.builder.shutil.which", return_value=FAKE_UV_EXE):
        Packager(env)._build_pyruntime()
    assert _install_cmd(env.run_command)[-2:] == ["my-app[report,demos]", "pyyaml"]


def test_build_pyruntime_without_uv_raises(tmp_path):
    """A missing uv executable raises RuntimeError before any command runs."""
    env = _mock_env(tmp_path)
    with (
        patch("scaldys_project.windows.builder.shutil.which", return_value=None),
        pytest.raises(RuntimeError, match="uv not found"),
    ):
        Packager(env)._build_pyruntime()
    env.run_command.assert_not_called()


# ---------------------------------------------------------------------------
# Integration test — real WindowsBuildEnvironment from a project on disk
# ---------------------------------------------------------------------------


def test_build_pyruntime_uses_name_from_pyproject(tmp_path):
    """The package name flows from pyproject.toml through the environment to uv."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "my-app"\nversion = "1.2.3"\n', encoding="utf-8"
    )
    (tmp_path / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "pyruntime"\nbundle_pyruntime = true\n',
        encoding="utf-8",
    )
    (tmp_path / ".python-version").write_text("3.13\n")

    env = WindowsBuildEnvironment(tmp_path)
    assert env.config.windows.bundle_pyruntime is True

    with (
        patch.object(env, "run_command", return_value=("", "")) as run_command,
        patch("scaldys_project.windows.builder.shutil.which", return_value=FAKE_UV_EXE),
    ):
        Packager(env)._build_pyruntime()

    pyruntime_dir = env.project_path / "artifacts" / "windows-x86_64" / "pyruntime"
    commands = [c.args[0] for c in run_command.call_args_list]
    assert commands == [
        [FAKE_UV_EXE, "python", "install", "3.13"],
        [FAKE_UV_EXE, "venv", str(pyruntime_dir), "--python", "3.13"],
        [
            FAKE_UV_EXE,
            "pip",
            "install",
            "--python",
            str(pyruntime_dir / "Scripts" / "python.exe"),
            "--find-links",
            str(env.project_path / "dist"),
            "my-app",
            "pyyaml",
        ],
    ]
    assert pyruntime_dir.is_dir()


# ---------------------------------------------------------------------------
# Unit tests — clean_docs, clean_windows, clean_all
# ---------------------------------------------------------------------------


def _setup_mock_project(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "my-app"\nversion = "1.0.0"\n', encoding="utf-8"
    )
    (tmp_path / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "wheel_only"\n',
        encoding="utf-8",
    )
    # Docs
    (tmp_path / "docs" / "manual" / "source").mkdir(parents=True)
    (tmp_path / "docs" / "manual" / "source" / "conf.py").write_text("", encoding="utf-8")
    (tmp_path / "build" / "manual" / "html").mkdir(parents=True)
    (tmp_path / "build" / "manual" / "html" / "index.html").write_text("docs", encoding="utf-8")

    # Windows compilation & outputs
    (tmp_path / "build" / "compiled").mkdir(parents=True)
    (tmp_path / "build" / "compiled" / "mod.pyd").write_text("binary", encoding="utf-8")
    (tmp_path / "build" / "internal_wheels").mkdir(parents=True)
    (tmp_path / "build" / "internal_wheels" / "dep.whl").write_text("wheel", encoding="utf-8")
    (tmp_path / "build" / "pyinstaller").mkdir(parents=True)
    (tmp_path / "build" / "pyinstaller" / "out.txt").write_text("cache", encoding="utf-8")
    (tmp_path / "build" / "app.spec").write_text("spec", encoding="utf-8")
    (tmp_path / "dist").mkdir(parents=True)
    (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-win_amd64.whl").write_text(
        "whl", encoding="utf-8"
    )
    (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-manylinux_2_28_x86_64.whl").write_text(
        "whl", encoding="utf-8"
    )
    for name in (
        "windows-x86_64/installer/setup.exe",
        "linux-x86_64/my-app-1.0.0-linux-x86_64.tar.gz",
        "documentation/manual/index.html",
        "installer/setup.exe",
        "portable/bin/my-app.exe",
    ):
        (tmp_path / "artifacts" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "artifacts" / name).write_text("x", encoding="utf-8")
    (tmp_path / "src" / "my_app").mkdir(parents=True)
    (tmp_path / "src" / "my_app" / "mod.c").write_text("c source", encoding="utf-8")


def test_clean_docs(tmp_path):
    """clean_docs empties build/<doc_unit> but preserves windows and dist artifacts."""
    _setup_mock_project(tmp_path)
    from scaldys_project.windows.builder import WindowsBuilder

    builder = WindowsBuilder(tmp_path)
    builder.clean_docs()

    # Docs output cleaned
    assert not (tmp_path / "build" / "manual" / "html" / "index.html").exists()

    # Windows outputs preserved
    assert (tmp_path / "build" / "compiled" / "mod.pyd").exists()
    assert (tmp_path / "build" / "internal_wheels" / "dep.whl").exists()
    assert (tmp_path / "build" / "pyinstaller" / "out.txt").exists()
    assert (tmp_path / "build" / "app.spec").exists()
    assert (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-win_amd64.whl").exists()
    assert (tmp_path / "artifacts" / "windows-x86_64" / "installer" / "setup.exe").exists()
    assert (tmp_path / "src" / "my_app" / "mod.c").exists()


def test_clean_windows(tmp_path):
    """clean_windows empties compiled, dist, the Windows artifacts and .c files; Linux and docs stay."""
    _setup_mock_project(tmp_path)
    from scaldys_project.windows.builder import WindowsBuilder

    builder = WindowsBuilder(tmp_path)
    builder.clean_windows()

    # Docs preserved
    assert (tmp_path / "build" / "manual" / "html" / "index.html").exists()

    # Windows outputs removed
    assert not (tmp_path / "build" / "compiled" / "mod.pyd").exists()
    assert not (tmp_path / "build" / "internal_wheels" / "dep.whl").exists()
    assert not (tmp_path / "build" / "pyinstaller" / "out.txt").exists()
    assert not (tmp_path / "build" / "app.spec").exists()
    assert not (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-win_amd64.whl").exists()
    assert not (tmp_path / "artifacts" / "windows-x86_64" / "installer" / "setup.exe").exists()
    assert not (tmp_path / "src" / "my_app" / "mod.c").exists()
    # The layout before 0.40 is removed
    assert not (tmp_path / "artifacts" / "installer").exists()
    assert not (tmp_path / "artifacts" / "portable").exists()
    # Linux and the shared documentation stay
    assert (tmp_path / "artifacts" / "linux-x86_64" / "my-app-1.0.0-linux-x86_64.tar.gz").exists()
    assert (tmp_path / "artifacts" / "documentation" / "manual" / "index.html").exists()
    assert (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-manylinux_2_28_x86_64.whl").exists()


def test_clean_all(tmp_path):
    """clean_all removes all build, dist, artifacts and .c files."""
    _setup_mock_project(tmp_path)
    from scaldys_project.windows.builder import WindowsBuilder

    builder = WindowsBuilder(tmp_path)
    builder.clean_all()

    # Everything removed
    assert not (tmp_path / "build" / "manual" / "html" / "index.html").exists()
    assert not (tmp_path / "build" / "compiled" / "mod.pyd").exists()
    assert not (tmp_path / "build" / "internal_wheels" / "dep.whl").exists()
    assert not (tmp_path / "build" / "pyinstaller" / "out.txt").exists()
    assert not (tmp_path / "build" / "app.spec").exists()
    assert not (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-win_amd64.whl").exists()
    assert not (tmp_path / "artifacts" / "windows-x86_64").exists()
    assert not (tmp_path / "artifacts" / "linux-x86_64").exists()
    assert not (tmp_path / "src" / "my_app" / "mod.c").exists()


def test_windows_artifacts_have_a_folder_of_their_own(tmp_path):
    """Windows builds under artifacts/windows-x86_64/, as Linux under linux-<arch>/."""
    _setup_mock_project(tmp_path)
    from scaldys_project.windows.builder import WindowsBuildEnvironment

    env = WindowsBuildEnvironment(tmp_path)
    windows = tmp_path / "artifacts" / "windows-x86_64"
    assert env.windows_artifacts_dir_path == windows
    assert env.dist_exe_dir_path == windows / "portable"
    assert env.dist_setup_dir_path == windows / "installer"
    assert env.pyruntime_dir_path == windows / "pyruntime"


def test_a_windows_build_cleans_only_windows(tmp_path):
    """The first step of a Windows build (clean) leaves Linux and the guides alone."""
    _setup_mock_project(tmp_path)
    from scaldys_project.windows.builder import WindowsBuilder

    WindowsBuilder(tmp_path).clean()

    assert not (tmp_path / "artifacts" / "windows-x86_64" / "installer" / "setup.exe").exists()
    assert not (tmp_path / "build" / "compiled" / "mod.pyd").exists()
    assert (tmp_path / "artifacts" / "linux-x86_64" / "my-app-1.0.0-linux-x86_64.tar.gz").exists()
    assert (tmp_path / "build" / "manual" / "html" / "index.html").exists()
    assert (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-manylinux_2_28_x86_64.whl").exists()


# ---------------------------------------------------------------------------
# Integration (slow): a real PyInstaller build, console or windowed
# ---------------------------------------------------------------------------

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
