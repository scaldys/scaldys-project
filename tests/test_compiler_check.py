"""The C toolchain checks of the pre-flight checks (MSVC on Windows, gcc on Linux)."""

import logging
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from scaldys_project.common import compiler_check
from scaldys_project.common.compiler_check import (
    MSVC_MISSING,
    c_compiler_name,
    find_msvc,
    linux_toolchain_issues,
)
from scaldys_project.platforms import linux as linux_platform
from scaldys_project.platforms import windows as windows_platform
from scaldys_project.platforms.linux import LinuxBuildEnvironment, LinuxBuilder
from scaldys_project.platforms.windows import WindowsBuildEnvironment, WindowsBuilder


def _write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _compile(member: Path, mode: str, modules: str = '"pkg"') -> None:
    """Make *member* declare compiled_modules (an empty list for none)."""
    _write(
        member / "scaldys-project.toml",
        f'[app]\ndeployment_mode = "{mode}"\n\n[cython]\ncompiled_modules = [{modules}]\n',
    )


def _pre_flight_step(builder) -> Callable[[], object]:
    """The callable of the builder's 'Pre-flight checks' step."""
    return dict(builder._distribution_steps())["Pre-flight checks"]


# --- find_msvc ---------------------------------------------------------------------


def test_vswhere_is_where_the_visual_studio_installer_puts_it(monkeypatch, tmp_path):
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path))
    expected = tmp_path / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    assert compiler_check.vswhere_path() == expected


def test_find_msvc_accepts_cl_on_path(monkeypatch):
    monkeypatch.setattr(compiler_check.shutil, "which", lambda name: r"C:\VC\cl.exe")
    assert find_msvc() == r"C:\VC\cl.exe"


def test_find_msvc_without_vswhere(monkeypatch, tmp_path):
    monkeypatch.setattr(compiler_check.shutil, "which", lambda name: None)
    monkeypatch.setattr(compiler_check, "vswhere_path", lambda: tmp_path / "vswhere.exe")
    assert find_msvc() is None


@pytest.mark.parametrize(
    ("returncode", "stdout", "expected"),
    [
        (0, "C:\\VS\\BuildTools\r\n", "C:\\VS\\BuildTools"),
        (0, "", None),  # Visual Studio installed, but without the C++ tools
        (1, "", None),
    ],
)
def test_find_msvc_asks_vswhere_for_the_cpp_tools(
    monkeypatch, tmp_path, returncode, stdout, expected
):
    vswhere = _write(tmp_path / "vswhere.exe")
    run = MagicMock(return_value=SimpleNamespace(returncode=returncode, stdout=stdout))
    monkeypatch.setattr(compiler_check.shutil, "which", lambda name: None)
    monkeypatch.setattr(compiler_check, "vswhere_path", lambda: vswhere)
    monkeypatch.setattr(compiler_check.subprocess, "run", run)
    assert find_msvc() == expected
    cmd = run.call_args.args[0]
    assert cmd[0] == str(vswhere)
    assert cmd[cmd.index("-requires") + 1] == compiler_check.MSVC_COMPONENT


def test_find_msvc_when_vswhere_cannot_run(monkeypatch, tmp_path):
    vswhere = _write(tmp_path / "vswhere.exe")
    monkeypatch.setattr(compiler_check.shutil, "which", lambda name: None)
    monkeypatch.setattr(compiler_check, "vswhere_path", lambda: vswhere)
    monkeypatch.setattr(
        compiler_check.subprocess, "run", MagicMock(side_effect=OSError("not a program"))
    )
    assert find_msvc() is None


def test_msvc_missing_says_what_to_install():
    assert "Desktop development with C++" in MSVC_MISSING
    assert compiler_check.MSVC_DOWNLOAD_URL in MSVC_MISSING


# --- the Linux toolchain -----------------------------------------------------------


def test_c_compiler_name_prefers_cc(monkeypatch):
    monkeypatch.setenv("CC", "clang -fPIC")
    assert c_compiler_name() == "clang"


def test_c_compiler_name_falls_back_to_sysconfig_then_cc(monkeypatch):
    monkeypatch.delenv("CC", raising=False)
    monkeypatch.setattr(compiler_check.sysconfig, "get_config_var", lambda name: "gcc -pthread")
    assert c_compiler_name() == "gcc"
    monkeypatch.setattr(compiler_check.sysconfig, "get_config_var", lambda name: None)
    assert c_compiler_name() == "cc"


def test_linux_toolchain_complete(monkeypatch, tmp_path):
    _write(tmp_path / "Python.h")
    monkeypatch.setattr(compiler_check, "c_compiler_name", lambda: "gcc")
    monkeypatch.setattr(compiler_check.shutil, "which", lambda name: "/usr/bin/gcc")
    monkeypatch.setattr(compiler_check, "python_headers_dir", lambda: tmp_path)
    assert linux_toolchain_issues() == []


def test_linux_toolchain_reports_compiler_and_headers(monkeypatch, tmp_path):
    monkeypatch.setattr(compiler_check, "c_compiler_name", lambda: "gcc")
    monkeypatch.setattr(compiler_check.shutil, "which", lambda name: None)
    monkeypatch.setattr(compiler_check, "python_headers_dir", lambda: tmp_path)
    compiler, headers = linux_toolchain_issues()
    assert "'gcc'" in compiler
    assert "build-essential" in compiler
    assert "Python.h" in headers
    assert "python3-dev" in headers
    assert str(tmp_path) in headers


# --- which builds need a compiler -------------------------------------------------


def test_no_compiled_modules_needs_no_compiler(tmp_workspace):
    assert not WindowsBuildEnvironment(tmp_workspace.app).needs_c_compiler
    assert not WindowsBuildEnvironment(tmp_workspace.lib).needs_c_compiler


def test_own_compiled_modules_need_a_compiler(tmp_workspace):
    _compile(tmp_workspace.lib, "wheel_only")
    assert WindowsBuildEnvironment(tmp_workspace.lib).needs_c_compiler
    assert LinuxBuildEnvironment(tmp_workspace.lib, arch="x86_64").needs_c_compiler


def test_a_compiled_internal_dependency_needs_a_compiler(tmp_workspace):
    """The app compiles nothing itself, but builds the wheel of wslib, which does."""
    _compile(tmp_workspace.lib, "wheel_only")
    _compile(tmp_workspace.app, "pyinstaller", modules="")
    assert WindowsBuildEnvironment(tmp_workspace.app).needs_c_compiler


def test_wheel_only_does_not_build_its_dependencies(tmp_workspace):
    _compile(tmp_workspace.lib, "wheel_only")
    _compile(tmp_workspace.app, "wheel_only", modules="")
    assert not WindowsBuildEnvironment(tmp_workspace.app).needs_c_compiler


# --- Windows pre-flight checks -----------------------------------------------------


def test_windows_pre_flight_fails_without_msvc(tmp_workspace, monkeypatch, caplog):
    monkeypatch.setattr(windows_platform, "find_msvc", lambda: None)
    env = WindowsBuildEnvironment(tmp_workspace.lib)
    with pytest.raises(RuntimeError, match="Pre-flight"):
        env.pre_flight_checks(require_c_compiler=True)
    assert "Desktop development with C++" in caplog.text


def test_windows_pre_flight_with_msvc(tmp_workspace, monkeypatch, caplog):
    monkeypatch.setattr(windows_platform, "find_msvc", lambda: r"C:\VS\BuildTools")
    with caplog.at_level(logging.INFO):
        WindowsBuildEnvironment(tmp_workspace.lib).pre_flight_checks(require_c_compiler=True)
    assert "MSVC found" in caplog.text


def test_windows_pre_flight_does_not_look_for_msvc_unless_asked(tmp_workspace, monkeypatch):
    find = MagicMock(return_value=None)
    monkeypatch.setattr(windows_platform, "find_msvc", find)
    WindowsBuildEnvironment(tmp_workspace.lib).pre_flight_checks()
    find.assert_not_called()


@pytest.mark.parametrize("compiled", [True, False])
def test_windows_build_asks_for_msvc_when_it_compiles(tmp_workspace, monkeypatch, compiled):
    if compiled:
        _compile(tmp_workspace.lib, "wheel_only")
    builder = WindowsBuilder(tmp_workspace.lib)
    checks = MagicMock()
    monkeypatch.setattr(builder.env, "pre_flight_checks", checks)
    _pre_flight_step(builder)()
    assert checks.call_args.kwargs["require_c_compiler"] is compiled


# --- Linux pre-flight checks -------------------------------------------------------


@pytest.fixture
def linux_host(monkeypatch):
    """Act as a native x86_64 Linux host (wheel_only: no PyInstaller needed)."""
    monkeypatch.setattr(linux_platform.sys, "platform", "linux")
    monkeypatch.setattr(linux_platform.platform, "machine", lambda: "x86_64")


def test_linux_pre_flight_fails_without_toolchain(tmp_workspace, monkeypatch, linux_host, caplog):
    _compile(tmp_workspace.lib, "wheel_only")
    monkeypatch.setattr(linux_platform, "linux_toolchain_issues", lambda: ["the C compiler 'gcc'"])
    env = LinuxBuildEnvironment(tmp_workspace.lib, arch="x86_64")
    with pytest.raises(RuntimeError, match="Pre-flight"):
        env.pre_flight_checks(require_c_compiler=True)
    assert "the C compiler 'gcc'" in caplog.text


def test_linux_pre_flight_with_toolchain(tmp_workspace, monkeypatch, linux_host):
    _compile(tmp_workspace.lib, "wheel_only")
    monkeypatch.setattr(linux_platform, "linux_toolchain_issues", list)
    LinuxBuildEnvironment(tmp_workspace.lib, arch="x86_64").pre_flight_checks(
        require_c_compiler=True
    )


def test_linux_container_build_needs_no_local_compiler(tmp_workspace, monkeypatch):
    """Not native: the manylinux image has the compiler and the headers."""
    issues = MagicMock(return_value=["the C compiler 'gcc'"])
    monkeypatch.setattr(linux_platform, "linux_toolchain_issues", issues)
    LinuxBuildEnvironment(tmp_workspace.lib, arch="x86_64").pre_flight_checks(
        native=False, require_c_compiler=True
    )
    issues.assert_not_called()


@pytest.mark.parametrize("compiled", [True, False])
def test_linux_build_asks_for_a_compiler_when_it_compiles(tmp_workspace, monkeypatch, compiled):
    if compiled:
        _compile(tmp_workspace.lib, "wheel_only")
    builder = LinuxBuilder(tmp_workspace.lib, arch="x86_64")
    checks = MagicMock()
    monkeypatch.setattr(builder.env, "pre_flight_checks", checks)
    _pre_flight_step(builder)()
    assert checks.call_args.kwargs["require_c_compiler"] is compiled


# --- a build without a compiler stops before anything is built ---------------------


def _stub_build_work(builder, monkeypatch) -> MagicMock:
    """Replace what a build does after its checks; return the mock that records it."""
    work = MagicMock()
    monkeypatch.setattr(builder.env, "check_compliance", lambda **kwargs: None)
    monkeypatch.setattr(builder, "clean", work.clean)
    monkeypatch.setattr(builder.compiler, "build", work.build)
    monkeypatch.setattr(builder.compiler, "run_cython", work.run_cython)
    return work


def test_windows_build_without_msvc_builds_nothing(tmp_workspace, monkeypatch):
    _compile(tmp_workspace.lib, "wheel_only")
    monkeypatch.setattr(windows_platform, "find_msvc", lambda: None)
    builder = WindowsBuilder(tmp_workspace.lib)
    work = _stub_build_work(builder, monkeypatch)
    with pytest.raises(RuntimeError, match="Pre-flight"):
        builder.build_distribution()
    assert work.mock_calls == []


def test_linux_build_without_compiler_builds_nothing(tmp_workspace, monkeypatch, linux_host):
    _compile(tmp_workspace.lib, "wheel_only")
    monkeypatch.setattr(linux_platform, "linux_toolchain_issues", lambda: ["the C compiler 'gcc'"])
    builder = LinuxBuilder(tmp_workspace.lib, arch="x86_64")
    work = _stub_build_work(builder, monkeypatch)
    with pytest.raises(RuntimeError, match="Pre-flight"):
        builder.build_distribution()
    assert work.mock_calls == []


# --- on the real host --------------------------------------------------------------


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
