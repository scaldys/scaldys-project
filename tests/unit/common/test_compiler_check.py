"""Unit tests of ``scaldys_project.common.compiler_check``: MSVC on Windows, gcc on Linux."""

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
from tests.helpers import write_file

pytestmark = pytest.mark.unit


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
    vswhere = write_file(tmp_path / "vswhere.exe")
    run = MagicMock(return_value=SimpleNamespace(returncode=returncode, stdout=stdout))
    monkeypatch.setattr(compiler_check.shutil, "which", lambda name: None)
    monkeypatch.setattr(compiler_check, "vswhere_path", lambda: vswhere)
    monkeypatch.setattr(compiler_check.subprocess, "run", run)
    assert find_msvc() == expected
    cmd = run.call_args.args[0]
    assert cmd[0] == str(vswhere)
    assert cmd[cmd.index("-requires") + 1] == compiler_check.MSVC_COMPONENT


def test_find_msvc_when_vswhere_cannot_run(monkeypatch, tmp_path):
    vswhere = write_file(tmp_path / "vswhere.exe")
    monkeypatch.setattr(compiler_check.shutil, "which", lambda name: None)
    monkeypatch.setattr(compiler_check, "vswhere_path", lambda: vswhere)
    monkeypatch.setattr(
        compiler_check.subprocess, "run", MagicMock(side_effect=OSError("not a program"))
    )
    assert find_msvc() is None


def test_msvc_missing_says_what_to_install():
    assert "Desktop development with C++" in MSVC_MISSING
    assert compiler_check.MSVC_DOWNLOAD_URL in MSVC_MISSING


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
    write_file(tmp_path / "Python.h")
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
