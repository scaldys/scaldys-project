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


def test_compiled_sources_finds_the_extensions_of_the_platform(tmp_path):
    import importlib.machinery

    suffix = importlib.machinery.EXTENSION_SUFFIXES[0]  # e.g. .cp313-win_amd64.pyd
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / f"fast{suffix}").write_bytes(b"")
    (tmp_path / "pkg" / "slow.py").write_text("")
    assert build.compiled_sources(tmp_path) == {
        str(tmp_path.joinpath("pkg", "fast.py").relative_to(tmp_path))
    }


def test_the_cython_command_uses_msvc_on_windows_only(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from typing import cast

    env = SimpleNamespace(python_exe_path="python", src_compiled_dir_path=tmp_path)
    compiler = build.Compiler(cast(build.BuildEnvironment, env))
    monkeypatch.setattr(build.sys, "platform", "win32")
    assert compiler.cython_command()[-1] == "--compiler=msvc"
    monkeypatch.setattr(build.sys, "platform", "linux")
    assert "--compiler=msvc" not in compiler.cython_command()
